"""G6.3 classifier adapters: Haiku (worker instructions) and Jev (System One choice/noul).

Both adapters consume the same minimized payload (``contract.build_payload``) and are
normalized into the same ``contract.ClassifierOutput``. Nothing here sends data anywhere:
``render_haiku_task`` returns text for an external worker and ``jev_request`` returns the
bytes of a request body. Transmission needs the researcher's Gate A approval.

Interface differences (Haiku vs Jev), recorded so that comparisons stay honest:

1. Evidence positions. Haiku names direct and relational positions itself. Jev answers one
   choice question per subject over ``pos_<i>`` (incorrect positions) plus ``none``, so it
   yields at most ONE direct error position and never relational positions.
2. Correctness evidence. Jev has no question for correct-token positions; CORRECT_SUPPORTED
   evidence is taken from the payload's ``detector_positions`` (restricted to tokens marked
   correct). Without detector positions a Jev CORRECT_SUPPORTED is downgraded to AMBIGUOUS.
3. Free text. Jev returns no text: justification and correspondence are synthesized as
   ``jev-choice p=<prob>`` strings; there are never competing interpretations and the
   annotation-defect note is a fixed synthetic sentence.
4. Ambiguity. Haiku chooses AMBIGUOUS explicitly; for Jev a winning state probability below
   ``ambiguity_floor`` is also mapped to AMBIGUOUS.
5. Event flags. Haiku sets booleans; Jev answers noul questions thresholded at 0.7. The
   error-only flags (outside taxonomy, unattributable) are only asked when the event has
   incorrect tokens.
6. Consistency. Haiku output violating the contract is rejected (ContractViolation). Jev
   output is assembled from independent answers, so contract-inconsistent combinations are
   downgraded deterministically (AMBIGUOUS if assessable, else UNOBSERVED) and the downgrade
   is written into the justification; an unattributed error event gets
   ``insufficient_evidence=True``.
7. Model identity. Haiku: requested alias plus worker self-declaration (no harness-verified
   version). Jev: the reply carries a model string that must equal the requested model.
8. Billing. Haiku runs through the Claude Code Agent tool (subscription, cost recorded as 0,
   harness-reported tokens); Jev is metered per input token.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from buildarticle.data.c064.g6.contract import (
    ASSESSABLE_FOR_SUPPORT,
    INPUT_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
    Assessability,
    ClassifierOutput,
    ContractViolation,
    EventDiagnostics,
    EvidenceKind,
    SubjectJudgement,
    assert_minimized,
    parse_output,
    payload_fingerprint,
    validate_output,
)
from buildarticle.data.c064.g6.evidence import AttributionInput
from buildarticle.data.c064.g6.policies import State

HAIKU_PROMPT_VERSION = "g6.3-haiku-attribution-prompt-v1"
JEV_PROMPT_VERSION = "g6.3-jev-attribution-choice-noul-v1"
JEV_MODEL = "jev-1.14.0"  # must be re-verified against the live API at Gate A
JEV_POSITIVE = 0.7
JEV_DEFAULT_AMBIGUITY_FLOOR = 0.5
CHOICE_SUM_TOLERANCE = 0.05
NO_POSITION = "none"

RETRY_POLICY = (
    "one primary attempt plus at most one retry, only after a technical failure or an "
    "invalid (schema/contract) output; never to obtain a preferred answer; quarantine after "
    "two failed attempts with both failures preserved"
)


@dataclass(frozen=True)
class ClassifierSpec:
    """Identity of one candidate classifier as recorded in cache keys and the ledger."""

    provider: str
    model: str
    prompt_version: str
    billing: Literal["subscription", "metered"]
    verification_limitation: str
    input_schema_version: str = INPUT_SCHEMA_VERSION
    output_schema_version: str = OUTPUT_SCHEMA_VERSION
    max_attempts: int = 2
    retry_policy: str = RETRY_POLICY


HAIKU_SPEC = ClassifierSpec(
    provider="anthropic-via-claude-code-agent-tool",
    model="haiku",
    prompt_version=HAIKU_PROMPT_VERSION,
    billing="subscription",
    verification_limitation="alias + worker self-declaration; no harness-verified version",
)


def jev_spec(model: str = JEV_MODEL) -> ClassifierSpec:
    return ClassifierSpec(
        provider="typesafe",
        model=model,
        prompt_version=JEV_PROMPT_VERSION,
        billing="metered",
        verification_limitation=(
            f"model string {model!r} must be re-verified against the live System One API at "
            "Gate A; the reply's model field is checked against the request"
        ),
    )


JEV_SPEC = jev_spec()


class AdapterFailure(Exception):
    """Provider reply that cannot be decoded; a technical failure, never an observation."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


# =============================================================================== Haiku

_ASSESSABILITY_TEXT = {
    Assessability.ASSESSABLE: (
        "the construction corresponding to the source subject is verifiably present in the "
        "English reference"
    ),
    Assessability.PARTIAL: (
        "the construction is present in the reference but the correspondence is lossy or "
        "ambiguous"
    ),
    Assessability.NOT_PRESERVED: (
        "the source-language property is absent from the English reference (lost in "
        "translation)"
    ),
    Assessability.INSUFFICIENT_EVIDENCE: (
        "the correspondence between the source subject and the reference cannot be established"
    ),
}

_STATE_TEXT = {
    State.ERROR_SUPPORTED: (
        "an incorrect reference token (direct) or the dependency neighbourhood of an incorrect "
        "token (relational) realises this subject's construction; requires ASSESSABLE or "
        "PARTIAL and at least one evidence position; every direct position must have mask 1"
    ),
    State.CORRECT_SUPPORTED: (
        "the reference tokens realising the construction are marked correct; requires "
        "ASSESSABLE or PARTIAL and at least one evidence position; every direct position must "
        "have mask 0"
    ),
    State.AMBIGUOUS: (
        "the construction is present but the error mask does not decide between error and "
        "correctness"
    ),
    State.UNOBSERVED: "the subject is not realised or not assessable in the reference",
}

_CONSTRAINTS = (
    "The student's actual answer is NOT available. You only see the observed binary error "
    "mask over the reference tokens.",
    "The reference is the closest correct answer chosen AFTER the submission; it is not what "
    "the student wrote.",
    "An incorrect reference token does not identify the actual error: it only marks where the "
    "submission diverged from the reference.",
    "Dependency relations (governor, dependents, siblings) do not establish causality; they "
    "only make relational evidence available.",
    "A correct token does not prove mastery of the subject.",
    "Never invent, reconstruct or quote a hypothetical student submission; never claim to "
    "know what was produced.",
    "Source-language properties lost in translation (e.g. tú/usted -> you, ser/estar -> be) "
    "must be marked NOT_PRESERVED, not projected onto English tokens.",
    "Zero, one or several subjects may receive ERROR_SUPPORTED.",
    "If an error cannot be attributed, set unattributable_error, error_outside_taxonomy or "
    "insufficient_evidence instead of forcing a subject.",
    "Never modify, rename or add subject IDs. Report a suspected missing subject only via "
    "possible_annotation_defect=true plus annotation_defect_note.",
)


def output_schema_text() -> str:
    """Exact JSON schema of ``ClassifierOutput`` (deterministic rendering)."""
    return json.dumps(
        ClassifierOutput.model_json_schema(), indent=2, sort_keys=True, ensure_ascii=False
    )


def render_haiku_task(payload: Mapping[str, Any]) -> str:
    """Full worker instruction text for one minimized payload (fails closed on extra keys)."""
    assert_minimized(payload)
    if payload.get("schema") != INPUT_SCHEMA_VERSION:
        raise ValueError("payload schema is not " + INPUT_SCHEMA_VERSION)
    assessability = "\n".join(f"- {k.value}: {v}" for k, v in _ASSESSABILITY_TEXT.items())
    states = "\n".join(f"- {k.value}: {v}" for k, v in _STATE_TEXT.items())
    constraints = "\n".join(f"{i}. {c}" for i, c in enumerate(_CONSTRAINTS, start=1))
    payload_text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    return f"""# G6.3 token-level subject attribution ({HAIKU_PROMPT_VERSION})

## Task
A learner translated the Spanish `source_prompt` into English. You receive the English
reference as `reference_tokens` (fields `i`, `form`, `pos`, `morph`, `rel`, `head`), the
observed binary error mask `error_mask` (1 = token marked incorrect, 0 = marked correct),
`incorrect_positions`, the dependency `neighbourhoods` of each incorrect token, and the
`candidate_subjects` derived from the source prompt only (each with its frozen definition,
criteria, `correspondence_prior` and `detector_positions`).
For EVERY candidate subject, attribute the observed error mask at token level: decide the
subject's assessability in the reference and its raw state, citing token positions.

## Assessability (one value per subject)
{assessability}

## Raw states (one value per subject)
{states}

## Evidence kind
- DIRECT: `direct_positions` are the tokens realising the construction (for an error: the
  incorrect tokens themselves).
- RELATIONAL: evidence only through the extracted dependency neighbourhood
  (`relational_positions`); for an error it must include an incorrect token.
- NONE: no evidence (only with AMBIGUOUS or UNOBSERVED).

## Scientific constraints (mandatory)
{constraints}

## Event-level diagnostics
- error_outside_taxonomy: an incorrect token reflects a phenomenon outside every candidate.
- unattributable_error: an incorrect token cannot be attributed to any subject.
- insufficient_evidence: the evidence does not allow a decision.
- possible_annotation_defect: a candidate subject seems missing or wrong; explain only in
  annotation_defect_note (null when false).
If the event has incorrect tokens and no subject is ERROR_SUPPORTED, at least one of
error_outside_taxonomy, unattributable_error or insufficient_evidence must be true. When the
event has no incorrect token, error_outside_taxonomy and unattributable_error must be false.

## Input payload
```json
{payload_text}
```

## Output
Reply with a single JSON object and nothing else. `schema_version` must be
"{OUTPUT_SCHEMA_VERSION}". Include every candidate subject exactly once, using its exact
subject_id. Positions are the `i` values of `reference_tokens`. `correspondence` states how
the source construction maps onto the reference; `justification` cites the positions and
mask values used. JSON Schema:
```json
{output_schema_text()}
```
"""


_FENCE = re.compile(r"```(?:json|JSON)?\s*\n(.*?)```", re.DOTALL)


def _json_objects(text: str) -> list[dict[str, Any]]:
    """Every top-level JSON object found in ``text`` (raw_decode scan, non-overlapping)."""
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return found
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            index = start + 1
            continue
        if isinstance(value, dict):
            found.append(value)
        index = end


def parse_haiku_reply(text: str) -> ClassifierOutput:
    """Extract the single JSON object of a worker reply and validate the output schema.

    Accepts a bare object or one inside a fenced block. Raises ContractViolation
    ``no_json`` when no object is present and ``invalid_schema`` when the object (or the
    choice between several distinct objects) is not acceptable.
    """
    stripped = text.strip()
    candidates: list[dict[str, Any]] = []
    try:
        whole = json.loads(stripped)
    except json.JSONDecodeError:
        whole = None
    if isinstance(whole, dict):
        candidates = [whole]
    else:
        for block in _FENCE.findall(text):
            candidates.extend(_json_objects(block))
        if not candidates:
            candidates = _json_objects(text)
    if not candidates:
        raise ContractViolation("no_json")
    distinct = {json.dumps(c, sort_keys=True) for c in candidates}
    if len(distinct) != 1:
        raise ContractViolation("invalid_schema", "reply contains several distinct JSON objects")
    return parse_output(json.dumps(candidates[0], ensure_ascii=False))


def accept_haiku_reply(text: str, request: AttributionInput) -> ClassifierOutput:
    """Parse and apply every contract rule; any failure is an invalid output, not a result."""
    output = parse_haiku_reply(text)
    validate_output(request, output)
    return output


# ================================================================================= Jev


def _order(options: list[str], salt: str, item_hash: str, question_id: str) -> list[str]:
    """Salted deterministic option permutation (identical construction to C0.5.2)."""

    def key(option: str) -> str:
        raw = f"{salt}|{item_hash}|{question_id}|{option}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    return sorted(options, key=key)


def _qid(kind: str, subject_id: str) -> str:
    return f"{kind}__{subject_id}"


EVENT_FLAGS = (
    "error_outside_taxonomy",
    "unattributable_error",
    "insufficient_evidence",
    "possible_annotation_defect",
)
ERROR_ONLY_FLAGS = frozenset({"error_outside_taxonomy", "unattributable_error"})

_FLAG_QUESTIONS = {
    "error_outside_taxonomy": (
        "Does at least one incorrect reference token (`incorrect_positions`) reflect a "
        "linguistic phenomenon that none of the `candidate_subjects` covers?",
        "An incorrect token realises a phenomenon outside every candidate subject.",
        "Every incorrect token can be related to some candidate subject, or none can be judged.",
    ),
    "unattributable_error": (
        "Is there an incorrect reference token that cannot be attributed to any candidate "
        "subject from the reference, the mask and the dependency neighbourhoods alone?",
        "At least one incorrect token has no defensible attribution.",
        "Every incorrect token has a defensible attribution or none is needed.",
    ),
    "insufficient_evidence": (
        "Is the available evidence (reference tokens, error mask, neighbourhoods) insufficient "
        "to decide the subjects' states?",
        "The evidence does not allow a decision for the subjects.",
        "The evidence is sufficient to decide the subjects' states.",
    ),
    "possible_annotation_defect": (
        "Does a candidate subject seem wrong for the `source_prompt`, or does a subject seem "
        "missing from `candidate_subjects`?",
        "The candidate list seems defective for this source prompt.",
        "The candidate list is plausible for this source prompt.",
    ),
}

_JEV_PREAMBLE = (
    "The learner translated `source_prompt` into English. `reference_tokens` is the closest "
    "correct English reference, chosen after the submission; `error_mask` marks reference "
    "tokens judged incorrect (1) or correct (0). The learner's actual answer is NOT "
    "available; an incorrect reference token does not identify the actual error and "
    "dependency relations do not establish causality. "
)


def _subject_questions(
    subject: Mapping[str, Any],
    incorrect: list[int],
    forms: Mapping[int, str],
    salt: str,
    item_hash: str,
) -> dict[str, Any]:
    sid = str(subject["subject_id"])
    label = f"«{subject['name']}» (`{sid}` in `candidate_subjects`)"
    questions: dict[str, Any] = {}
    qid = _qid("assess", sid)
    assess_text = {a.value: _ASSESSABILITY_TEXT[a] for a in Assessability}
    questions[qid] = {
        "type": "choice",
        "instructions": _JEV_PREAMBLE
        + f"Is the construction of the source subject {label} preserved in the English "
        "reference? Source-language properties lost in translation (tú/usted -> you, "
        "ser/estar -> be) are NOT_PRESERVED.",
        "criteria": {o: assess_text[o] for o in _order(list(assess_text), salt, item_hash, qid)},
    }
    qid = _qid("state", sid)
    state_text = {s.value: _STATE_TEXT[s] for s in State}
    questions[qid] = {
        "type": "choice",
        "instructions": _JEV_PREAMBLE
        + f"What does the observed error mask support for the subject {label}? A correct "
        "token does not prove mastery.",
        "criteria": {o: state_text[o] for o in _order(list(state_text), salt, item_hash, qid)},
    }
    if incorrect:
        qid = _qid("errpos", sid)
        pos_text = {
            f"pos_{i}": f"the incorrect reference token at position {i} («{forms[i]}») is "
            "itself the construction of this subject"
            for i in incorrect
        }
        pos_text[NO_POSITION] = "no incorrect token directly realises this subject"
        questions[qid] = {
            "type": "choice",
            "instructions": _JEV_PREAMBLE
            + f"Which incorrect reference token, if any, directly realises the subject {label}?",
            "criteria": {o: pos_text[o] for o in _order(list(pos_text), salt, item_hash, qid)},
        }
    return questions


def jev_request(payload: Mapping[str, Any], *, salt: str, model: str = JEV_MODEL) -> bytes:
    """System One body for one payload. Serialised in insertion order (no sorted keys)."""
    if not salt:
        raise ValueError("an option-order salt is required")
    assert_minimized(payload)
    if payload.get("schema") != INPUT_SCHEMA_VERSION:
        raise ValueError("payload schema is not " + INPUT_SCHEMA_VERSION)
    state = json.loads(json.dumps(dict(payload), ensure_ascii=False))
    assert_minimized(state)
    item_hash = payload_fingerprint(payload)
    incorrect = [int(i) for i in payload["incorrect_positions"]]
    forms = {int(t["i"]): str(t["form"]) for t in payload["reference_tokens"]}
    questions: dict[str, Any] = {}
    for subject in payload["candidate_subjects"]:
        questions.update(_subject_questions(subject, incorrect, forms, salt, item_hash))
    for flag in EVENT_FLAGS:
        if flag in ERROR_ONLY_FLAGS and not incorrect:
            continue
        instructions, yes, no = _FLAG_QUESTIONS[flag]
        questions[_qid("event", flag)] = {
            "type": "noul",
            "instructions": _JEV_PREAMBLE + instructions,
            "criteria": {"true": yes, "false": no},
        }
    return json.dumps(
        {"model": model, "state": state, "questions": questions},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


class _Noul(BaseModel):
    model_config = ConfigDict(strict=True)
    type: Literal["noul"]
    noul: float = Field(ge=0, le=1, allow_inf_nan=False)


class _Choice(BaseModel):
    model_config = ConfigDict(strict=True)
    type: Literal["choice"]
    choice: str
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    probabilities: dict[str, float]


class _Usage(BaseModel):
    model_config = ConfigDict(strict=True)
    input_tokens: int = Field(gt=0)
    output_tokens: int = Field(ge=0)


class _Reply(BaseModel):
    model_config = ConfigDict(strict=True)
    model: str
    answers: dict[str, Annotated[_Noul | _Choice, Field(discriminator="type")]]
    usage: _Usage


_REPLY = TypeAdapter(_Reply)


def _parse_reply(
    reply_body: bytes,
    questions: Mapping[str, Any],
    model: str,
    accepted_models: frozenset[str] | None = None,
) -> _Reply:
    try:
        reply = _REPLY.validate_json(reply_body)
    except ValidationError:
        raise AdapterFailure("invalid_response") from None
    if reply.model not in (accepted_models or frozenset({model})):
        raise AdapterFailure("model_mismatch", reply.model)
    if set(reply.answers) != set(questions):
        raise AdapterFailure("unexpected_question_ids")
    for qid, answer in reply.answers.items():
        spec = questions[qid]
        if spec["type"] != answer.type:
            raise AdapterFailure("answer_type_mismatch", qid)
        if isinstance(answer, _Choice):
            options = set(spec["criteria"])
            probabilities = answer.probabilities.values()
            if (
                set(answer.probabilities) != options
                or answer.choice not in options
                or any(math.isnan(p) or not 0 <= p <= 1 for p in probabilities)
                or abs(sum(probabilities) - 1) > CHOICE_SUM_TOLERANCE
            ):
                raise AdapterFailure("invalid_choice_distribution", qid)
    return reply


def jev_usage(reply_body: bytes) -> tuple[int, int]:
    """(input_tokens, output_tokens) of a schema-valid reply, for the ledger."""
    try:
        reply = _REPLY.validate_json(reply_body)
    except ValidationError:
        raise AdapterFailure("invalid_response") from None
    return reply.usage.input_tokens, reply.usage.output_tokens


def _argmax(probabilities: Mapping[str, float]) -> tuple[str, float]:
    best = min(probabilities, key=lambda k: (-probabilities[k], k))
    return best, probabilities[best]


def _choice(reply: _Reply, qid: str) -> tuple[str, float]:
    answer = reply.answers[qid]
    if not isinstance(answer, _Choice):
        raise AdapterFailure("answer_type_mismatch", qid)
    return _argmax(answer.probabilities)


def _noul(reply: _Reply, qid: str) -> float:
    answer = reply.answers[qid]
    if not isinstance(answer, _Noul):
        raise AdapterFailure("answer_type_mismatch", qid)
    return answer.noul


def _subject_violation(request: AttributionInput, judgement: SubjectJudgement) -> str | None:
    """Apply the contract's own per-subject rules to one judgement in isolation."""
    single = dataclasses.replace(request, candidate_subjects=(judgement.subject_id,))
    probe = ClassifierOutput(
        schema_version="g6-attribution-output-v1",
        subjects=(judgement,),
        event=EventDiagnostics(
            error_outside_taxonomy=False,
            unattributable_error=False,
            insufficient_evidence=True,
            possible_annotation_defect=False,
        ),
    )
    try:
        validate_output(single, probe)
    except ContractViolation as violation:
        return violation.code
    return None


def _downgrade(judgement: SubjectJudgement, reason: str) -> SubjectJudgement:
    target = (
        State.AMBIGUOUS
        if judgement.assessability in ASSESSABLE_FOR_SUPPORT
        else State.UNOBSERVED
    )
    note = f"; downgraded {judgement.state.value}->{target.value} ({reason})"
    return judgement.model_copy(
        update={
            "state": target,
            "evidence_kind": EvidenceKind.NONE,
            "direct_positions": (),
            "relational_positions": (),
            "justification": (judgement.justification + note)[:1200],
        }
    )


def _decode_subject(
    reply: _Reply, request: AttributionInput, sid: str, detector: tuple[int, ...], floor: float
) -> SubjectJudgement:
    mask = request.error_mask
    assessability, p_assess = _choice(reply, _qid("assess", sid))
    state_name, p_state = _choice(reply, _qid("state", sid))
    state = State(state_name)
    notes = [f"jev-choice p={p_state:.3f} state={state.value}"]
    if p_state < floor:
        notes.append(f"below ambiguity floor {floor:.3f}")
        state = State.AMBIGUOUS
    direct: tuple[int, ...] = ()
    pending_reason: str | None = None
    if state is State.ERROR_SUPPORTED:
        position, p_pos = _choice(reply, _qid("errpos", sid))
        notes.append(f"jev-choice p={p_pos:.3f} errpos={position}")
        if position == NO_POSITION:
            pending_reason = "no_error_position_selected"
        else:
            direct = (int(position.removeprefix("pos_")),)
    elif state is State.CORRECT_SUPPORTED:
        direct = tuple(p for p in detector if 0 <= p < len(mask) and mask[p] == 0)
        if direct:
            notes.append("correct evidence from payload detector_positions")
        else:
            pending_reason = "no_correct_detector_position"
    judgement = SubjectJudgement(
        subject_id=sid,
        assessability=Assessability(assessability),
        state=state,
        evidence_kind=EvidenceKind.DIRECT if direct else EvidenceKind.NONE,
        direct_positions=direct,
        relational_positions=(),
        correspondence=f"jev-choice p={p_assess:.3f} assessability={assessability}",
        competing_interpretations=(),
        justification="; ".join(notes),
    )
    if pending_reason is not None:
        return _downgrade(judgement, pending_reason)
    violation = _subject_violation(request, judgement)
    return judgement if violation is None else _downgrade(judgement, violation)


def decode_jev(
    reply_body: bytes,
    request_body: bytes,
    *,
    request: AttributionInput,
    ambiguity_floor: float = JEV_DEFAULT_AMBIGUITY_FLOOR,
    accepted_reply_models: frozenset[str] | None = None,
) -> ClassifierOutput:
    """Normalize a System One reply into the common contract (validated before return).

    ``accepted_reply_models`` (protocol V3.2) lists the model strings a reply may echo when the
    request names an alias; by default the reply must echo the requested model exactly.
    """
    if not 0 <= ambiguity_floor <= 1:
        raise ValueError("ambiguity floor must be a probability")
    try:
        sent = json.loads(request_body)
        questions: dict[str, Any] = sent["questions"]
        state: dict[str, Any] = sent["state"]
        model = str(sent["model"])
    except (ValueError, KeyError, TypeError):
        raise AdapterFailure("invalid_request_body") from None
    has_errors = any(request.error_mask)
    expected: set[str] = set()
    for sid in request.candidate_subjects:
        expected |= {_qid("assess", sid), _qid("state", sid)}
        if has_errors:
            expected.add(_qid("errpos", sid))
    expected |= {
        _qid("event", f) for f in EVENT_FLAGS if has_errors or f not in ERROR_ONLY_FLAGS
    }
    if set(questions) != expected:
        raise AdapterFailure("request_mismatch", "request body does not match the request")
    reply = _parse_reply(reply_body, questions, model, accepted_reply_models)
    detectors = {
        str(s["subject_id"]): tuple(int(p) for p in s.get("detector_positions", ()))
        for s in state.get("candidate_subjects", ())
    }
    subjects = [
        _decode_subject(reply, request, sid, detectors.get(sid, ()), ambiguity_floor)
        for sid in request.candidate_subjects
    ]
    flags = {
        f: _noul(reply, _qid("event", f)) >= JEV_POSITIVE
        for f in EVENT_FLAGS
        if has_errors or f not in ERROR_ONLY_FLAGS
    }
    any_error = any(s.state is State.ERROR_SUPPORTED for s in subjects)
    insufficient = flags.get("insufficient_evidence", False)
    if has_errors and not any_error and not (
        insufficient
        or flags.get("error_outside_taxonomy", False)
        or flags.get("unattributable_error", False)
    ):
        insufficient = True
        note = "; event: insufficient_evidence set (errors present, none attributed by jev)"
        subjects = [
            s.model_copy(update={"justification": (s.justification + note)[:1200]})
            for s in subjects
        ]
    defect = flags.get("possible_annotation_defect", False)
    output = ClassifierOutput(
        schema_version="g6-attribution-output-v1",
        subjects=tuple(subjects),
        event=EventDiagnostics(
            error_outside_taxonomy=flags.get("error_outside_taxonomy", False),
            unattributable_error=flags.get("unattributable_error", False),
            insufficient_evidence=insufficient,
            possible_annotation_defect=defect,
            annotation_defect_note=(
                "jev-noul flagged a possible candidate-list defect; jev returns no free text"
                if defect
                else None
            ),
        ),
    )
    try:
        validate_output(request, output)
    except ContractViolation as violation:
        raise AdapterFailure("decoded_contract_violation", violation.code) from None
    return output

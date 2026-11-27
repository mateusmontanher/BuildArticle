"""G6.6 specialized Jev error-attribution contract (micropilot, Experiment B).

Differences from the G6.3 contract ``g6.3-jev-attribution-choice-noul-v1`` (adapters.py), so
the micropilot is not the same experiment under another name:

1. Unit of decision. G6.3 asked one abstract 4-way ``state`` choice per subject plus a 4-way
   ``assessability`` choice and a single ``errpos`` choice. Here every decision is a binary
   question about explicit token evidence: one ``noul`` per (subject, incorrect token) pair -
   "is THIS incorrect token itself part of the subject's construction?" - plus one ``noul`` for
   realisation in the reference and one for "realised only by correct tokens".
2. Several error positions per subject (G6.3: at most one) and several erroneous subjects per
   event; nothing is forced to exactly one subject.
3. Cross-language applicability is resolved deterministically from the frozen correspondence
   prior: a ``NOT_PRESERVED`` prior yields ``NOT_PRESERVED/UNOBSERVED`` and no question is sent
   (G6.3 asked Jev, which mis-projected 21/120 such decisions).
4. Correctness needs a positive, explicit answer (realised only by error=0 tokens) and an
   evidence position; it is never inferred from the absence of an error attribution.
5. Conflicting answers are resolved by a predefined conservative rule (AMBIGUOUS), never by
   argmax; uncertain answers (between the thresholds) also yield AMBIGUOUS.
6. Compact state: tokens carry an inline ``error`` label and cleaned morphology; English
   criteria only; no Spanish criteria, neighbourhood lists or event flags questions.

The output is normalized into the common ``ClassifierOutput`` and validated by the same
``validate_output`` rules, so the ABSTAIN projection is unchanged. Nothing here sends data.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from buildarticle.data.c064.g6.adapters import (
    AdapterFailure,
    _order,
    _parse_reply,
)
from buildarticle.data.c064.g6.contract import (
    FORBIDDEN_KEY_WORDS,
    Assessability,
    ClassifierOutput,
    ContractViolation,
    EventDiagnostics,
    EvidenceKind,
    SubjectJudgement,
    validate_output,
)
from buildarticle.data.c064.g6.evidence import AttributionInput
from buildarticle.data.c064.g6.policies import State

CONTRACT_VERSION = "g6.6-jev-specialized-evidence-v1"
INPUT_VERSION = "g6.6-jev-specialized-input-v1"
POSITIVE = 0.7
NEGATIVE = 0.3
NO_POSITION = "none"

STATE_KEYS = frozenset(
    {
        "schema",
        "source_language",
        "reference_language",
        "source_prompt",
        "reference_tokens",
        "incorrect_positions",
        "candidate_subjects",
        "i",
        "form",
        "pos",
        "morph",
        "rel",
        "head",
        "error",
        "subject_id",
        "name",
        "definition",
        "english_criteria",
        "limitations",
        "detector_positions",
    }
)

PREAMBLE = (
    "A learner translated the Spanish `source_prompt` into English. `reference_tokens` is the "
    "closest correct English reference, chosen after the submission; each token has `error` = 1 "
    "if it was judged incorrect in the learner's answer and 0 if judged correct. The learner's "
    "own answer is NOT available: never guess it. Judge only from the listed token evidence "
    "(form, pos, morph, rel, head) and the subject definitions in `candidate_subjects`. "
)


def _prior_kind(prior: str) -> str:
    return prior.split(":", 1)[0].strip()


def _morph(raw: str) -> str:
    text = raw.removeprefix("provider_raw=")
    return "|".join(p for p in text.split("|") if not p.startswith("fPOS=")) or "-"


def _check_state(node: Any, path: str = "") -> None:
    if isinstance(node, Mapping):
        for key, value in node.items():
            if key not in STATE_KEYS:
                raise ValueError(f"specialized state key not allowed: {path}{key}")
            if set(str(key).lower().split("_")) & FORBIDDEN_KEY_WORDS:
                raise ValueError(f"forbidden specialized state key: {path}{key}")
            _check_state(value, f"{path}{key}.")
    elif isinstance(node, list):
        for item in node:
            _check_state(item, path)


def build_state(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Compact specialized state from a frozen G6.3 minimized payload (no new information)."""
    mask = [int(m) for m in payload["error_mask"]]
    state = {
        "schema": INPUT_VERSION,
        "source_language": payload["source_language"],
        "reference_language": payload["reference_language"],
        "source_prompt": payload["source_prompt"],
        "reference_tokens": [
            {
                "i": t["i"],
                "form": t["form"],
                "pos": t["pos"],
                "morph": _morph(str(t["morph"])),
                "rel": t["rel"],
                "head": t["head"],
                "error": mask[int(t["i"])],
            }
            for t in payload["reference_tokens"]
        ],
        "incorrect_positions": list(payload["incorrect_positions"]),
        "candidate_subjects": [
            {
                "subject_id": s["subject_id"],
                "name": s["name"],
                "definition": s["definition"],
                "english_criteria": s["english_criteria"],
                "limitations": s["limitations"],
                "detector_positions": list(s["detector_positions"]),
            }
            for s in payload["candidate_subjects"]
            if _prior_kind(s["correspondence_prior"]) != "NOT_PRESERVED"
        ],
    }
    _check_state(state)
    return state


def _q(kind: str, sid: str, extra: str = "") -> str:
    return f"{kind}__{sid}" + (f"__{extra}" if extra else "")


def _noul(instructions: str, yes: str, no: str) -> dict[str, Any]:
    return {"type": "noul", "instructions": PREAMBLE + instructions, "criteria": {"true": yes, "false": no}}


def questions_for(payload: Mapping[str, Any], *, salt: str) -> dict[str, Any]:
    tokens = {int(t["i"]): t for t in payload["reference_tokens"]}
    mask = [int(m) for m in payload["error_mask"]]
    incorrect = [int(i) for i in payload["incorrect_positions"]]
    correct = [i for i, m in enumerate(mask) if m == 0]
    item = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    questions: dict[str, Any] = {}
    for s in payload["candidate_subjects"]:
        if _prior_kind(s["correspondence_prior"]) == "NOT_PRESERVED":
            continue
        sid = s["subject_id"]
        label = f"«{s['name']}» (`{sid}`)"
        questions[_q("realised", sid)] = _noul(
            f"Subject {label}: {s['definition']} Is this construction realised by at least one "
            "token of the English reference, according to the subject's `english_criteria`? "
            "Ignore the `error` labels for this question.",
            "At least one reference token realises this construction as defined.",
            "No reference token realises this construction (for example the Spanish property "
            "has no counterpart in this English reference).",
        )
        for i in incorrect:
            tok = tokens[i]
            head = tok["head"]
            head_text = (
                f"{tok['rel']} of token {head} «{tokens[int(head)]['form']}»"
                if head is not None
                else "root"
            )
            questions[_q("errtok", sid, str(i))] = _noul(
                f"Reference token {i} «{tok['form']}» ({tok['pos']}, {head_text}) has error = 1. "
                f"Is this token itself part of the construction of subject {label}, as defined "
                "by its `english_criteria`? A token that merely depends on, governs or is next "
                "to that construction is NOT part of it.",
                "This incorrect token itself realises the subject's construction.",
                "This incorrect token belongs to another word or construction; the subject's "
                "construction is elsewhere or absent.",
            )
        questions[_q("correct", sid)] = _noul(
            f"Is the construction of subject {label} realised in the reference ONLY by tokens "
            "with error = 0, with no token of that construction having error = 1? Answer false "
            "if the construction is absent or if any of its tokens has error = 1.",
            "The construction is present and all of its tokens have error = 0.",
            "The construction is absent, or at least one of its tokens has error = 1.",
        )
        if correct:
            qid = _q("corrpos", sid)
            options = {
                f"pos_{i}": f"token {i} «{tokens[i]['form']}» (error = 0) realises the "
                "construction"
                for i in correct
            }
            options[NO_POSITION] = "no token with error = 0 realises the construction"
            questions[qid] = {
                "type": "choice",
                "instructions": PREAMBLE
                + f"Which token with error = 0 most directly realises the construction of "
                f"subject {label}?",
                "criteria": {o: options[o] for o in _order(list(options), salt, item, qid)},
            }
    return questions


def request_body(payload: Mapping[str, Any], *, salt: str, model: str) -> bytes:
    if not salt:
        raise ValueError("an option-order salt is required")
    body = {
        "model": model,
        "state": build_state(payload),
        "questions": questions_for(payload, salt=salt),
    }
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )


def needs_request(payload: Mapping[str, Any]) -> bool:
    """False when every candidate is resolved deterministically (all NOT_PRESERVED)."""
    return any(
        _prior_kind(s["correspondence_prior"]) != "NOT_PRESERVED"
        for s in payload["candidate_subjects"]
    )


@dataclass
class DecodeStats:
    conflicts: list[str] = field(default_factory=list)
    uncertain: list[str] = field(default_factory=list)
    deterministic_not_preserved: int = 0


def _judgement(
    sid: str,
    assessability: Assessability,
    state: State,
    positions: tuple[int, ...],
    note: str,
) -> SubjectJudgement:
    return SubjectJudgement(
        subject_id=sid,
        assessability=assessability,
        state=state,
        evidence_kind=EvidenceKind.DIRECT if positions else EvidenceKind.NONE,
        direct_positions=positions,
        relational_positions=(),
        correspondence=f"{CONTRACT_VERSION}: {assessability.value}",
        competing_interpretations=(),
        justification=note[:1200],
    )


def decode(
    reply_body: bytes | None,
    payload: Mapping[str, Any],
    request: AttributionInput,
    *,
    salt: str,
    model: str,
    accepted_models: frozenset[str] | None = None,
) -> tuple[ClassifierOutput, DecodeStats]:
    """Aggregate specialized answers into the common contract (predefined conservative rules).

    Raises AdapterFailure for undecodable replies (technical/invalid, never an observation).
    """
    stats = DecodeStats()
    mask = [int(m) for m in payload["error_mask"]]
    if tuple(mask) != tuple(request.error_mask):
        raise AdapterFailure("request_mismatch", "payload and request masks differ")
    questions = questions_for(payload, salt=salt)
    answers: dict[str, Any] = {}
    if questions:
        if reply_body is None:
            raise AdapterFailure("missing_reply")
        reply = _parse_reply(reply_body, questions, model, accepted_models)
        answers = dict(reply.answers)
    elif reply_body is not None:
        raise AdapterFailure("unexpected_reply", "no question was due")

    def noul(qid: str) -> float:
        return float(answers[qid].noul)

    incorrect = [int(i) for i in payload["incorrect_positions"]]
    subjects: list[SubjectJudgement] = []
    claimed: set[int] = set()
    for s in payload["candidate_subjects"]:
        sid = s["subject_id"]
        if _prior_kind(s["correspondence_prior"]) == "NOT_PRESERVED":
            stats.deterministic_not_preserved += 1
            subjects.append(
                _judgement(
                    sid,
                    Assessability.NOT_PRESERVED,
                    State.UNOBSERVED,
                    (),
                    "deterministic: frozen correspondence prior NOT_PRESERVED",
                )
            )
            continue
        p_real = noul(_q("realised", sid))
        p_err = {i: noul(_q("errtok", sid, str(i))) for i in incorrect}
        p_corr = noul(_q("correct", sid))
        err_pos = tuple(sorted(i for i, p in p_err.items() if p >= POSITIVE))
        err_unsure = any(NEGATIVE <= p < POSITIVE for p in p_err.values())
        claimed |= set(err_pos)
        note = (
            f"jev-noul realised={p_real:.3f} correct={p_corr:.3f} "
            + " ".join(f"err@{i}={p:.3f}" for i, p in sorted(p_err.items()))
        )
        if err_pos and (p_corr >= POSITIVE or p_real < NEGATIVE):
            stats.conflicts.append(sid)
            subjects.append(
                _judgement(
                    sid, Assessability.ASSESSABLE, State.AMBIGUOUS, (),
                    note + "; conflict: error token vs correct/unrealised -> AMBIGUOUS",
                )
            )
        elif err_pos:
            subjects.append(
                _judgement(sid, Assessability.ASSESSABLE, State.ERROR_SUPPORTED, err_pos, note)
            )
        elif p_corr >= POSITIVE and p_real >= POSITIVE and not err_unsure:
            detector = tuple(
                p for p in (int(x) for x in s["detector_positions"])
                if 0 <= p < len(mask) and mask[p] == 0
            )
            positions = detector
            if not positions and _q("corrpos", sid) in answers:
                answer = answers[_q("corrpos", sid)]
                best = min(answer.probabilities, key=lambda k: (-answer.probabilities[k], k))
                if best != NO_POSITION and answer.probabilities[best] >= 0.5:
                    positions = (int(best.removeprefix("pos_")),)
            if positions:
                subjects.append(
                    _judgement(
                        sid, Assessability.ASSESSABLE, State.CORRECT_SUPPORTED, positions,
                        note + ("; positions from detector" if detector else "; positions from corrpos"),
                    )
                )
            else:
                stats.uncertain.append(sid)
                subjects.append(
                    _judgement(
                        sid, Assessability.ASSESSABLE, State.AMBIGUOUS, (),
                        note + "; correct without evidence position -> AMBIGUOUS",
                    )
                )
        elif p_real < NEGATIVE and p_corr < NEGATIVE and all(p < NEGATIVE for p in p_err.values()):
            subjects.append(
                _judgement(
                    sid, Assessability.NOT_PRESERVED, State.UNOBSERVED, (),
                    note + "; construction not realised in the reference",
                )
            )
        else:
            stats.uncertain.append(sid)
            subjects.append(
                _judgement(
                    sid, Assessability.ASSESSABLE, State.AMBIGUOUS, (),
                    note + "; uncertain or insufficient -> AMBIGUOUS",
                )
            )
    has_errors = any(mask)
    any_error = any(j.state is State.ERROR_SUPPORTED for j in subjects)
    unclaimed = bool(set(incorrect) - claimed)
    output = ClassifierOutput(
        schema_version="g6-attribution-output-v1",
        subjects=tuple(subjects),
        event=EventDiagnostics(
            error_outside_taxonomy=False,
            unattributable_error=has_errors and unclaimed,
            insufficient_evidence=has_errors and not any_error,
            possible_annotation_defect=False,
        ),
    )
    try:
        validate_output(request, output)
    except ContractViolation as violation:
        raise AdapterFailure("decoded_contract_violation", violation.code) from None
    return output, stats

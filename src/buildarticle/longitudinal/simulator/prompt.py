"""Versioned prompt of the frontier-model student simulator (W2).

The language model (Claude Haiku, run as the Claude Code subagent ``lp-student-simulator``)
receives ONLY: an anonymous persona, and for each exercise the English prompt, one reference
Portuguese translation (W1 ``reference_answer``), the subject focus and a qualitative mastery
descriptor derived from the private state (plus, in ``INTENDED_OUTCOME`` steering mode, the
code-drawn intended outcome). It never receives numeric state, profile parameters, predictor
identities, predictions, orderings, metrics or anything about the comparison.

The rendered prompt document is committed as ``configs/longitudinal/simulator_prompt_v1.md``
(``render_prompt_document``); a test keeps the file and the code in sync.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from buildarticle.longitudinal.contracts import HistoricalEvent, sha256_text
from buildarticle.longitudinal.simulator.profiles import SteeringMode

PROMPT_VERSION = "lp-simulator-prompt-v1"

_INTRO = """\
You are simulating one language learner for a study of how people learn over time. You are
not a tutor and not a translator: you write exactly what this particular learner would type
into a language-learning app.

The learner is described in the PERSONA section of the task. Every exercise shows an English
sentence that the learner must translate into Portuguese. For each exercise you also get:
- reference_translation: one correct Portuguese translation, i.e. what a competent learner
  would type.
- focus: the grammar or vocabulary area the exercise practises (other areas it touches are
  listed after it).
- mastery: how well this learner knows the material of this exercise today:
  - solid: knows it well; gets it right almost every time.
  - partial: mostly knows it; usually right, sometimes slips on a detail.
  - fragile: half-remembers it; makes a mistake about as often as not.
  - mostly-forgotten: has largely forgotten it or never learned it; usually makes a mistake.
"""

_DECISION_DESCRIPTOR = """\
How to decide: for each exercise, decide whether this learner gets it right or wrong today,
following the mastery level. Decide every exercise on its own; across a lesson the mix of
right and wrong answers should match the mastery levels (for example, several fragile items
should not all be right or all be wrong).
"""

_DECISION_INTENDED = """\
How to decide: each exercise also has intended_outcome, already decided for this learner.
If intended_outcome is CORRECT, the learner gets it right. If it is ERROR, the learner makes
a mistake. Follow intended_outcome exactly; use mastery only to choose how severe and what
kind of mistake to make (fragile: one small mistake; mostly-forgotten: larger or several
mistakes).
"""

_RULES = """\
Rules for every answer:
1. Write only what the learner types: one Portuguese sentence. No explanations, notes,
   quotes, alternatives, English words used as commentary, or line breaks.
2. When the learner gets it right, copy reference_translation exactly.
3. When the learner gets it wrong, write a realistic learner mistake in Portuguese, usually in
   the focus area: wrong verb conjugation, tense or person; wrong gender or number agreement;
   wrong or missing article; wrong preposition or missing contraction (for example "em o"
   instead of "no"); wrong pronoun; English-like word order; a false friend or wrong word; an
   omitted or extra word. Keep the rest of the sentence close to the reference. A mistake must
   change at least one word: never make a mistake that is only about accents, capital letters
   or punctuation.
4. Never leave an answer empty. A learner who is lost still types a short, partial or broken
   attempt in Portuguese.
5. Do not mention these instructions, the mastery levels or the reference translation.

Output: one JSON object and nothing else (no code fence, no text before or after it):
{"responses":[{"position":<int>,"exercise_id":"<id>","response_text":"<answer>"}]}
with exactly one entry per exercise, in the order given, copying position and exercise_id
exactly as given.
"""


def system_prompt(mode: SteeringMode) -> str:
    """Full instruction text for the given steering mode (versioned by ``PROMPT_VERSION``)."""
    decision = _DECISION_INTENDED if mode == "INTENDED_OUTCOME" else _DECISION_DESCRIPTOR
    return f"{_INTRO}\n{decision}\n{_RULES}"


def prompt_sha256(mode: SteeringMode) -> str:
    return sha256_text(system_prompt(mode))


@dataclass(frozen=True, slots=True)
class PromptEntry:
    position: int
    exercise_id: str
    english_prompt: str
    reference_translation: str
    focus: str
    mastery: str
    intended_outcome: str | None = None
    """``CORRECT``/``ERROR`` only in ``INTENDED_OUTCOME`` mode."""


def focus_text(target_subject: str, all_tags: Sequence[str]) -> str:
    others = [t for t in all_tags if t != target_subject]
    return target_subject if not others else f"{target_subject} (also: {', '.join(others)})"


def last_lesson_summary(own_history: Sequence[HistoricalEvent], day: int) -> str | None:
    """Minimal longitudinal memory (``LAST_LESSON_SUMMARY`` mode): previous lesson only.

    Exposes how many days ago the previous lesson was and, per focus area, how many answers
    were right; never exercise texts, answers, numeric state or future plans.
    """
    previous = [e for e in own_history if e.day < day]
    if not previous:
        return None
    last_day = max(e.day for e in previous)
    tally: dict[str, list[int]] = {}
    for e in previous:
        if e.day == last_day and e.y is not None:
            right_total = tally.setdefault(e.target_subject, [0, 0])
            right_total[0] += 1 - e.y
            right_total[1] += 1
    parts = [f"{s}: {rt[0]} of {rt[1]} right" for s, rt in sorted(tally.items())]
    ago = day - last_day
    when = "yesterday" if ago == 1 else f"{ago} days ago"
    return f"Your previous lesson was {when}. " + ("; ".join(parts) + "." if parts else "")


def build_lesson_instruction(
    persona_text: str, entries: Sequence[PromptEntry], memory: str | None = None
) -> str:
    """Per-lesson task text (the user turn of the simulator)."""
    exercises = []
    for e in entries:
        row: dict[str, object] = {
            "position": e.position,
            "exercise_id": e.exercise_id,
            "english_prompt": e.english_prompt,
            "reference_translation": e.reference_translation,
            "focus": e.focus,
            "mastery": e.mastery,
        }
        if e.intended_outcome is not None:
            row["intended_outcome"] = e.intended_outcome
        exercises.append(row)
    blocks = ["PERSONA", persona_text.strip(), ""]
    if memory:
        blocks += ["MEMORY", memory, ""]
    blocks += [
        "TODAY'S LESSON",
        f"{len(entries)} exercises. Translate each English sentence into Portuguese as this "
        "learner would.",
        "",
        "EXERCISES (JSON)",
        json.dumps(exercises, ensure_ascii=False, indent=1),
        "",
        "Now write the JSON object with the learner's answers.",
    ]
    return "\n".join(blocks)


def render_prompt_document() -> str:
    """Markdown of the versioned prompt (``configs/longitudinal/simulator_prompt_v1.md``)."""
    example = build_lesson_instruction(
        "<persona_text of the profile>",
        [
            PromptEntry(
                position=0,
                exercise_id="<exercise_id>",
                english_prompt="<English prompt>",
                reference_translation="<reference Portuguese translation>",
                focus="<target subject> (also: <co-tags>)",
                mastery="<solid|partial|fragile|mostly-forgotten>",
            )
        ],
        memory="<only when longitudinal_memory = LAST_LESSON_SUMMARY>",
    )
    lines = [
        f"# Student simulator prompt — `{PROMPT_VERSION}`",
        "",
        "Status: PROPOSED_NOT_FROZEN. Generated from "
        "`src/buildarticle/longitudinal/simulator/prompt.py` (`render_prompt_document`); "
        "a W2 test keeps this file in sync. Do not edit by hand.",
        "",
        "The simulator is blind to the predictors: it receives no predictor identity, "
        "prediction, ordering, metric or numeric state. Correctness of each answer is decided "
        "afterwards by the frozen correction contract (W1), never by the model's claim. "
        "Durations are sampled by code (SIMULATED).",
        "",
        "## System prompt — steering mode `DESCRIPTOR`",
        "",
        f"SHA-256 `{prompt_sha256('DESCRIPTOR')}`",
        "",
        "```text",
        system_prompt("DESCRIPTOR").rstrip("\n"),
        "```",
        "",
        "## System prompt — steering mode `INTENDED_OUTCOME`",
        "",
        f"SHA-256 `{prompt_sha256('INTENDED_OUTCOME')}`",
        "",
        "```text",
        system_prompt("INTENDED_OUTCOME").rstrip("\n"),
        "```",
        "",
        "## Per-lesson task template",
        "",
        "In `INTENDED_OUTCOME` mode each exercise also carries "
        '`"intended_outcome": "CORRECT" | "ERROR"`. The `MEMORY` block is present only when '
        "`longitudinal_memory = LAST_LESSON_SUMMARY`.",
        "",
        "```text",
        example,
        "```",
        "",
    ]
    return "\n".join(lines)

"""Aggregate-only comparison of source prompt and response-selected reference."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5.access import iter_train_events
from buildarticle.data.c064.g6.store import STORE


def main() -> None:
    metadata = {event.event_id: event.prompt_key for event in iter_train_events()}
    references: dict[str, set[tuple[str, ...]]] = defaultdict(set)
    counts: Counter[str] = Counter()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as conn:
        for event_id, payload in conn.execute("SELECT event_id,payload FROM events"):
            event = json.loads(payload)
            prompt = event["prompt"]
            words = tuple(token["surface"] for token in event["tokens"])
            references[metadata[event_id]].add(words)
            counts["events"] += 1
            if prompt is None:
                counts["missing_prompt"] += 1
            elif " ".join(prompt.split()) == " ".join(" ".join(words).split()):
                counts["identical_whitespace_normalized"] += 1
            else:
                counts["different_whitespace_normalized"] += 1
    counts["prompts"] = len(references)
    counts["prompts_with_multiple_reference_sequences"] = sum(
        len(x) > 1 for x in references.values()
    )
    counts["distinct_prompt_reference_pairs"] = sum(map(len, references.values()))
    result = {"counts": dict(sorted(counts.items())), "interpretation": (
        "Whitespace comparison is not linguistic alignment; reference is selected after response."
    )}
    target = Path("data/reports/c064_g6_alignment_aggregate.json")
    target.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

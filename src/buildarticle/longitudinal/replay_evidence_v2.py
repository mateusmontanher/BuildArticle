"""Write one evaluated replay to a new, non-overwriting evidence directory.

The manifest is written last; its absence indicates an incomplete write. The
caller supplies a dedicated destination and is responsible for access control.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from itertools import combinations
from pathlib import Path

from buildarticle.longitudinal.contracts import canonical_json
from buildarticle.longitudinal.durability_v2 import sync_directory, write_completion, write_new
from buildarticle.longitudinal.replay_v2 import SealedReplay, evaluate_sealed


def write_evidence(
    destination: Path,
    replay: SealedReplay,
    outcomes: Mapping[str, Sequence[int | None]],
    *,
    outcome_event_ids: Mapping[str, Sequence[str]],
    prior: float,
    frequency_strength: float,
) -> None:
    """Write separate prediction, outcome, pair, membership and metric evidence."""
    if set(outcome_event_ids) != set(outcomes):
        raise ValueError("outcome event IDs must match outcome subjects")
    ids = [item for subject, values in outcomes.items() for item in outcome_event_ids[subject]]
    if (
        any(len(outcome_event_ids[subject]) != len(values) for subject, values in outcomes.items())
        or any(not item for item in ids)
        or len(set(ids)) != len(ids)
        or set(ids) & {event.event_id for event in replay.snapshot.events}
    ):
        raise ValueError("outcome event IDs must be unique, aligned and outside the prefix")
    evaluation = evaluate_sealed(
        replay, outcomes, prior=prior, frequency_strength=frequency_strength
    )
    rates = {
        subject: sum(valid) / len(valid)
        for subject, values in outcomes.items()
        if (valid := [y for y in values if y is not None])
    }
    scores: dict[str, Mapping[str, float] | None] = {
        record.model_key: record.raw_scores for record in replay.predictions
    }
    scores.update(evaluation.baselines)
    pairs = []
    associations = []
    for name, values in scores.items():
        if values is None:
            raise ValueError("scores are required for auditable pairs")
        for subject, ys in outcomes.items():
            for event_id, y in zip(outcome_event_ids[subject], ys, strict=True):
                associations.append(
                    {
                        "model": name,
                        "event_id": event_id,
                        "subject": subject,
                        "outcome": y,
                        "score": values[subject],
                        "snapshot_id": replay.snapshot.snapshot_id,
                    }
                )
        for left, right in combinations(sorted(rates), 2):
            if rates[left] == rates[right]:
                continue
            observed = 1 if rates[left] > rates[right] else -1
            predicted = (values[left] > values[right]) - (values[left] < values[right])
            pairs.append(
                {
                    "model": name,
                    "left": left,
                    "right": right,
                    "left_rate": rates[left],
                    "right_rate": rates[right],
                    "left_score": values[left],
                    "right_score": values[right],
                    "credit": 0.5 if predicted == 0 else float(predicted == observed),
                }
            )
    documents: dict[str, object] = {
        "predictions.json": [asdict(record) for record in replay.predictions],
        "outcomes.json": {subject: list(values) for subject, values in outcomes.items()},
        "pairs.json": pairs,
        "associations.json": associations,
        "metrics.json": asdict(evaluation),
        "membership.json": {
            "snapshot_id": replay.snapshot.snapshot_id,
            "window_id": replay.window_id,
            "window_days": replay.window_days,
            "event_ids": replay.member_event_ids,
            "prediction_seal": replay.seal,
            "prior": prior,
            "frequency_strength": frequency_strength,
        },
    }
    destination.mkdir(parents=True, exist_ok=False)
    sync_directory(destination.parent)
    hashes: dict[str, str] = {}
    for filename, document in documents.items():
        payload = (canonical_json(document) + "\n").encode("utf-8")
        write_new(destination / filename, payload)
        hashes[filename] = hashlib.sha256(payload).hexdigest()
    write_completion(
        destination / "manifest.json",
        (canonical_json({"format": "lp-r-replay-evidence-v1", "sha256": hashes}) + "\n").encode(
            "utf-8"
        ),
    )

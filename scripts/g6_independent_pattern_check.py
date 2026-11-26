"""Independent exact payload grouping; output aggregate counts only."""

import hashlib
import json
from collections import Counter

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access, common
from buildarticle.data.c064.g6.store import STORE


def valid_graph(tokens: list[dict[str, str]]) -> bool:
    if not tokens:
        return False
    try:
        pos = [int(t["token_id"][-2:]) for t in tokens]
        heads = [int(t["head"]) for t in tokens]
        if pos != list(range(1, len(tokens) + 1)):
            return False
        mapping = dict(zip(pos, heads, strict=True))
        if heads.count(0) != 1:
            return False
        for p, head, token in zip(pos, heads, tokens, strict=True):
            if (head == 0) != (token["dependency"].lower() == "root"):
                return False
            visited: set[int] = set()
            while p != 0:
                if p in visited or p not in mapping:
                    return False
                visited.add(p)
                p = mapping[p]
        return True
    except (KeyError, TypeError, ValueError):
        return False


def main() -> None:
    events = {event.event_id: event.prompt_key for event in access.iter_train_events()}
    annotations = {}
    with access.connect_ro() as cx:
        for key, record in cx.execute(
            "SELECT u.prompt_key,k.record FROM units u JOIN cache k ON k.cache_key=u.cache_key "
            "WHERE u.phase='A1' AND u.pass_kind='primary' AND u.status='VALIDATED'"
        ):
            annotations[key] = (
                sorted(s["subject_id"] for s in json.loads(record)["subjects"]),
                hashlib.sha256(record.encode()).hexdigest(),
            )
    groups: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    error_patterns: set[str] = set()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        for event_id, raw in db.execute("SELECT event_id,payload FROM events"):
            event = json.loads(raw)
            ts = event["tokens"]
            totals["events"] += 1
            totals["tokens"] += len(ts)
            if not valid_graph(ts) or event["prompt"] is None:
                totals["quarantined"] += 1
                continue
            subjects, revision = annotations[events[event_id]]
            indexes = {int(t["token_id"][-2:]): i for i, t in enumerate(ts)}
            tokens = [
                {
                    "position": i,
                    "surface": t["surface"],
                    "pos": t["pos"],
                    "morphology": [["provider_raw", t["morph"]]],
                    "relation": t["dependency"],
                    "head": indexes[int(t["head"])] if int(t["head"]) else None,
                }
                for i, t in enumerate(ts)
            ]
            mask = [t["outcome"] for t in ts]
            payload = {
                "request": {
                    "tokens": tokens,
                    "error_mask": mask,
                    "source_prompt": event["prompt"],
                    "candidate_subjects": subjects,
                    "alignment_evidence": None,
                    "protocol_version": "g6-attribution-provisional-v1",
                },
                "exercise_format": event["header"].get("format", ""),
                "source_language": "es",
                "reference_language": "en",
                "annotation_revision": revision,
                "taxonomy_version": common.TAXONOMY_VERSION,
                "schema_version": "g6-pattern-v1",
            }
            canonical = json.dumps(
                payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
            )
            groups[canonical] += 1
            totals["usable"] += 1
            if any(mask):
                totals["usable_error"] += 1
                error_patterns.add(canonical)
    totals["unique_patterns"] = len(groups)
    totals["unique_error_patterns"] = len(error_patterns)
    totals["reuse_error_events"] = totals["usable_error"] - len(error_patterns)
    totals["grouped_events"] = sum(groups.values())
    by_hash: dict[str, str] = {}
    pairs: list[tuple[str, int]] = []
    for canonical_payload, count in groups.items():
        fingerprint = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
        if fingerprint in by_hash and by_hash[fingerprint] != canonical_payload:
            raise ValueError("unequal payloads have equal fingerprints")
        by_hash[fingerprint] = canonical_payload
        pairs.append((fingerprint, count))
    grouping_fingerprint = hashlib.sha256(
        json.dumps(sorted(pairs), separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    print(json.dumps({"totals": dict(totals), "grouping_fingerprint": grouping_fingerprint},
                     sort_keys=True))


if __name__ == "__main__":
    main()

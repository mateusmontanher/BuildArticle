"""Compare frozen GPT calibration results against Opus without exposing individual cases."""

import json
import sqlite3
from collections import Counter
from typing import Any

from g6_phase2_g63_adjudication import ADJ, DB, ROOT, _outputs
from g6_phase2_protocol_v3_4 import canonical_fp


def supported(subjects: dict[str, dict[str, Any]]) -> set[str]:
    return {sid for sid, item in subjects.items() if item["state"] == "ERROR_SUPPORTED"}


def by_subject(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["subject_id"]: item for item in items}


def ratings(answer: dict[str, Any], a_is: str) -> dict[tuple[str, str], str]:
    return {
        (provider, item["subject_id"]): item["rating"]
        for side, provider in zip(
            ("A", "B"), (a_is, "jev" if a_is == "haiku" else "haiku"), strict=True
        )
        for item in answer[side]
    }


def main() -> None:
    calibration = sqlite3.connect(
        (ADJ / "v3_5_calibration.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    )
    history = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)
    units = calibration.execute(
        "SELECT protocol, unit FROM stages WHERE stage=2 ORDER BY unit"
    ).fetchall()
    manifest = json.loads(
        (ROOT / "data/manifests/c064_g6_phase2_protocol_v3_5_execution.json").read_text(
            encoding="utf-8"
        )
    )
    roster = json.loads((ADJ / "v3_5_roster.json").read_text(encoding="utf-8"))
    if canonical_fp(roster) != manifest["protocol"]["restricted_roster_sha256"]:
        raise RuntimeError("Calibration roster differs from the protocol")
    groups = {entry["unit"]: entry["selection_group"] for entry in roster["calibration"]}
    checked_before_both_stages = {entry["unit"] for entry in roster["calibration"][15:]}
    if set(units) != {(manifest["fingerprint"], unit) for unit in groups}:
        raise RuntimeError("Calibration must be fully frozen before comparison")
    summary: Counter[str] = Counter()
    details: dict[str, Counter[str]] = {name: Counter() for name in ("gpt", "opus")}
    arm_ratings: dict[str, dict[str, Counter[str]]] = {
        provider: {name: Counter() for name in details} for provider in ("haiku", "jev")
    }
    by_group: dict[str, Counter[str]] = {name: Counter() for name in groups.values()}
    fully_isolated: Counter[str] = Counter()
    differential: dict[str, Counter[str]] = {provider: Counter() for provider in arm_ratings}
    _, haiku, jev = _outputs()
    for protocol, uid in units:
        first, second, opus_a, payload_fp = history.execute(
            "SELECT stage1, stage2, a_is, payload_fp FROM units WHERE unit_id=? AND status='done'",
            (uid,),
        ).fetchone()
        opus1, opus2 = json.loads(first), json.loads(second)
        gpt1, gpt2 = (
            json.loads(answer)
            for (answer,) in calibration.execute(
                "SELECT answer FROM stages WHERE protocol=? AND unit=? ORDER BY stage",
                (protocol, uid),
            )
        )
        models = {"gpt": by_subject(gpt1["subjects"]), "opus": by_subject(opus1["subjects"])}
        gpt, opus = models.values()
        assert gpt.keys() == opus.keys()
        summary["units"] += 1
        summary["subjects"] += len(gpt)
        gpt_errors, opus_errors = supported(gpt), supported(opus)
        matches = gpt_errors == opus_errors
        summary["supported_set_matches"] += matches
        summary["jointly_empty_judgments"] += not gpt_errors and not opus_errors
        summary["nonempty_supported_set_matches"] += matches and bool(gpt_errors)
        by_group[groups[uid]].update(units=1, supported_set_matches=int(matches))
        if uid in checked_before_both_stages:
            fully_isolated.update(units=1, supported_set_matches=int(matches))
        for sid in gpt:
            for label, key in (("assessability", "assessability"), ("state", "state")):
                summary[f"{label}_matches"] += gpt[sid][key] == opus[sid][key]
            summary["position_set_matches"] += set(gpt[sid]["positions"]) == set(
                opus[sid]["positions"]
            )
        for name, items in models.items():
            for item in items.values():
                details[name]["not_preserved"] += item["assessability"] == "NOT_PRESERVED"
                details[name]["unobserved"] += item["state"] == "UNOBSERVED"
                details[name]["ambiguous"] += item["state"] == "AMBIGUOUS"
        parity = canonical_fp([protocol, uid])
        gpt_a = "haiku" if int(parity[0], 16) % 2 == 0 else "jev"
        gr, op = ratings(gpt2, gpt_a), ratings(opus2, opus_a)
        assert gr.keys() == op.keys()
        summary["ratings"] += len(gr)
        summary["rating_matches"] += sum(gr[key] == op[key] for key in gr)
        for name, result in (("gpt", gr), ("opus", op)):
            details[name].update(result.values())
            for (provider, _), rating in result.items():
                arm_ratings[provider][name][rating] += 1
        for provider, outputs in (("haiku", haiku), ("jev", jev)):
            for raw in outputs[payload_fp]["subjects"]:
                rating_key = (provider, raw["subject_id"])
                if gr[rating_key] != op[rating_key] and "OTHER_UNSUPPORTED" in (
                    gr[rating_key],
                    op[rating_key],
                ):
                    label = "|".join(
                        (op[rating_key], gr[rating_key], raw["assessability"], raw["state"])
                    )
                    differential[provider][label] += 1
    metering: Counter[str] = Counter()
    for (raw_usage,) in calibration.execute("SELECT usage FROM stages"):
        usage = json.loads(raw_usage)
        if usage is not None:
            metering.update(
                {key: value for key, value in usage["last"].items() if isinstance(value, int)}
            )
    print(
        json.dumps(
            {
                "comparison": summary,
                "by_adjudicator": details,
                "ratings_by_classifier": arm_ratings,
                "other_unsupported_disagreements": differential,
                "by_calibration_group": by_group,
                "turn_token_usage": metering,
                "verified_isolation_subset": fully_isolated,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()

"""W7 integration tests: population views, failing model, ordinal model, operations, figures,
frozen rules and the ``lp_evaluate`` script on a synthetic two-day run."""

from __future__ import annotations

import importlib.util
import json
import math
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from buildarticle.longitudinal.contracts import (
    EvaluationAssociation,
    PredictionRecord,
    UsageRecord,
    canonical_json,
    fingerprint,
    order_by_risk,
)
from buildarticle.longitudinal.evaluation import (
    association_from_dict,
    build_population,
    evaluate,
    find_cell,
    frozen_rules,
    prediction_from_dict,
)
from buildarticle.longitudinal.figures import build_figures, render_svg, rows_csv

TID = "lp1-A-r1"
SUBJECTS = ("s1", "s2", "s3", "s4")
# outcomes[day][subject] = (y of exercise 1, y of exercise 2)
OUTCOMES: dict[int, dict[str, tuple[int | None, int | None]]] = {
    1: {"s1": (1, 1), "s2": (1, 0), "s3": (0, 0), "s4": (0, None)},
    2: {"s1": (0, 0), "s2": (1, 1), "s3": (0, 1), "s4": (0, 0)},
}
P_RISK = {"s1": 0.9, "s2": 0.6, "s3": 0.2, "s4": 0.1}
JEV_RAW = {"s1": 1.0, "s2": 2.0, "s3": 3.0, "s4": 4.0}  # ordinal, reversed order
QWEN_RISK = {s: 0.5 for s in SUBJECTS}  # all tied -> tie-break by id


def _prediction(model: str, day: int) -> PredictionRecord:
    usage = UsageRecord(
        component=model,  # type: ignore[arg-type]
        category="COMPETITOR",
        requests=1,
        input_tokens=None if model == "P" else 100 * day,
        cost_usd_estimated=None if model == "P" else 0.01,
        cost_usd_observed=0.0 if model == "P" else None,
        cost_basis="local" if model == "P" else "synthetic",
        cpu_ms=5.0,
    )
    common: dict[str, Any] = {
        "snapshot_id": f"snap{day}",
        "trajectory_id": TID,
        "day": day,
        "model_key": model,
        "model_id": model.lower(),
        "model_version": "v",
        "eligible_subject_ids": SUBJECTS,
        "usage": usage,
        "latency_ms": 100.0 * (1 + len(model)),
    }
    if model == "QWEN" and day == 2:
        return PredictionRecord(
            **common, status="FAILED", ordered_subject_ids=(), score_semantics="PROBABILITY",
            risk_by_subject=None, raw_scores=None, failure_detail="synthetic",
        )  # fmt: skip
    if model == "JEV":
        return PredictionRecord(
            **common, status="OK", ordered_subject_ids=order_by_risk(JEV_RAW),
            score_semantics="ORDINAL", risk_by_subject=None, raw_scores=JEV_RAW,
        )  # fmt: skip
    risk = P_RISK if model == "P" else QWEN_RISK
    return PredictionRecord(
        **common, status="OK", ordered_subject_ids=order_by_risk(risk),
        score_semantics="PROBABILITY", risk_by_subject=risk, raw_scores=risk,
    )  # fmt: skip


def _associations(predictions: list[PredictionRecord]) -> list[EvaluationAssociation]:
    out = []
    for rec in predictions:
        for sid_i, sid in enumerate(SUBJECTS):
            for k, y in enumerate(OUTCOMES[rec.day][sid]):
                pos = sid_i * 2 + k
                ok = rec.status == "OK"
                out.append(
                    EvaluationAssociation(
                        trajectory_id=TID, profile_id="A", day=rec.day,
                        lesson_id=f"{TID}/d{rec.day:02d}",
                        event_id=f"{TID}/d{rec.day:02d}/p{pos:02d}", exercise_id=f"x{pos}",
                        subject_id=sid, y=y, model_key=rec.model_key, snapshot_id=rec.snapshot_id,
                        prediction_status=rec.status,
                        risk=rec.risk_by_subject[sid] if ok and rec.risk_by_subject else None,
                        raw_score=rec.raw_scores[sid] if ok and rec.raw_scores else None,
                        rank_position=rec.ordered_subject_ids.index(sid) + 1 if ok else None,
                        n_ranked=len(SUBJECTS),
                    )
                )  # fmt: skip
    return out


@pytest.fixture(scope="module")
def run_data() -> tuple[list[PredictionRecord], list[EvaluationAssociation]]:
    preds = [_prediction(m, d) for m in ("P", "JEV", "QWEN") for d in (1, 2)]
    return preds, _associations(preds)


@pytest.fixture(scope="module")
def metrics(run_data: tuple[list[PredictionRecord], list[EvaluationAssociation]]) -> Any:
    preds, assocs = run_data
    ledger = [UsageRecord(component="SIMULATOR", category="SHARED", requests=2)]
    return evaluate(assocs, preds, ledger)


def _p_ll(days: tuple[int, ...]) -> float:
    terms = []
    for d in days:
        for sid in SUBJECTS:
            for y in OUTCOMES[d][sid]:
                if y is not None:
                    p = P_RISK[sid]
                    terms.append(-math.log(p) if y else -math.log(1 - p))
    return sum(terms) / len(terms)


def test_intersection_excludes_failed_day(metrics: Any) -> None:
    assert metrics["population"]["n_intended_observations"] == 16
    assert metrics["population"]["n_common_intersection"] == 8


def test_failing_model_full_vs_intersection(metrics: Any) -> None:
    cells = metrics["cells"]
    p_full = find_cell(cells, model="P", view="FULL_INTENDED")
    p_int = find_cell(cells, model="P", view="COMMON_INTERSECTION")
    q_full = find_cell(cells, model="QWEN", view="FULL_INTENDED")
    assert p_full and p_int and q_full
    assert p_full["probabilistic"]["micro_log_loss"] == pytest.approx(_p_ll((1, 2)))
    assert p_int["probabilistic"]["micro_log_loss"] == pytest.approx(_p_ll((1,)))
    # QWEN's failed day never enters its metric but is visible in coverage.
    assert q_full["probabilistic"]["n"] == 7
    assert q_full["probabilistic"]["micro_log_loss"] == pytest.approx(-math.log(0.5))
    cov = q_full["coverage"]
    assert cov["n_intended"] == 16
    assert cov["status_counts"] == {"FAILED": 8, "OK": 8}
    assert cov["n_failed_or_missing"] == 8
    assert cov["coverage_scored_of_assessable"] == pytest.approx(7 / 15)
    assert q_full["ranking"]["concordance_days_unevaluable"] == {"MODEL_NOT_OK": 1}
    # P pooled concordance: day 1 = 5/5, day 2 = 3/5 -> 8/10 on the full view.
    assert p_full["ranking"]["concordance_pooled"] == pytest.approx(0.8)
    assert p_int["ranking"]["concordance_pooled"] == pytest.approx(1.0)


def test_ordinal_model_gets_ranking_only(metrics: Any) -> None:
    assert metrics["models"]["JEV"]["score_semantics"] == "ORDINAL"
    jev = find_cell(metrics["cells"], model="JEV", view="FULL_INTENDED")
    assert jev is not None
    assert jev["probabilistic"] == {"status": "NOT_APPLICABLE_ORDINAL_SEMANTICS"}
    # JEV ranks in reverse of P: day 1 all 5 pairs discordant; day 2 pairs: s1s2 1, s1s3 1,
    # s2s3 0, s2s4 0, s3s4 0 -> 2/10 pooled.
    assert jev["ranking"]["concordance_pooled"] == pytest.approx(0.2)
    assert jev["ranking"]["auc"] is not None


def test_ordinal_fallback_without_predictions(
    run_data: tuple[list[PredictionRecord], list[EvaluationAssociation]],
) -> None:
    _, assocs = run_data
    m = evaluate(assocs, bootstrap=False)
    assert m["models"]["JEV"]["score_semantics"] == "ORDINAL"
    assert m["models"]["P"]["score_semantics"] == "PROBABILITY"


def test_tied_scores_flagged(metrics: Any) -> None:
    q = find_cell(metrics["cells"], model="QWEN", view="COMMON_INTERSECTION")
    assert q is not None
    assert q["ranking"]["score_tied_pairs"] == q["ranking"]["concordance_pairs"] == 5


def test_time_scopes_and_windows(metrics: Any) -> None:
    cells = metrics["cells"]
    d2 = find_cell(cells, model="P", view="FULL_INTENDED", profile="A", time="day:02")
    c2 = find_cell(cells, model="P", view="FULL_INTENDED", profile="A", time="cum:02")
    w1 = find_cell(cells, model="P", view="FULL_INTENDED", profile="A", time="window:01-10")
    late = find_cell(cells, model="P", view="FULL_INTENDED", profile="A", time="half:>20")
    assert d2 and c2 and w1 and late
    assert d2["ranking"]["concordance_pooled"] == pytest.approx(0.6)
    assert c2["probabilistic"]["micro_log_loss"] == pytest.approx(_p_ll((1, 2)))
    assert w1["coverage"]["n_intended"] == 16
    assert late["coverage"]["n_intended"] == 0
    subj = find_cell(cells, model="P", view="FULL_INTENDED", profile="A", subject="s1")
    assert subj is not None
    assert subj["ranking"] == {"status": "NOT_APPLICABLE_SUBJECT_SCOPE"}
    assert subj["probabilistic"]["n"] == 4


def test_bootstrap_descriptive_labels(metrics: Any) -> None:
    rows = metrics["bootstrap"]
    assert rows
    assert all(r["interval_kind"] == "DESCRIPTIVE_WITHIN_TRAJECTORY" for r in rows)
    assert all(r["inferential"] is False for r in rows)
    deltas = {r["metric"] for r in rows if "-" in r["model"]}
    assert deltas == {"delta_concordance_pooled", "delta_micro_log_loss"}


def test_operations_and_cost(metrics: Any) -> None:
    ops = metrics["operations"]
    jev = [r for r in ops["per_day"] if r["model"] == "JEV"]
    assert [r["cumulative_cost_usd_best"] for r in jev] == pytest.approx([0.01, 0.02])
    assert jev[0]["cost_source"] == "ESTIMATED"
    assert [r["history_events"] for r in jev] == [0, 8]
    assert ops["ledger_summary"][0]["category"] == "SHARED"
    conc = ops["concurrency"][0]
    assert conc["idealized_concurrency_ratio"] == pytest.approx((200 + 400 + 500) / 500)


def test_validation_errors(
    run_data: tuple[list[PredictionRecord], list[EvaluationAssociation]],
) -> None:
    _, assocs = run_data
    with pytest.raises(ValueError, match="duplicate"):
        build_population([*assocs, assocs[0]])
    bad = asdict(assocs[0]) | {"y": 0 if assocs[0].y == 1 else 1}
    with pytest.raises(ValueError, match="disagree"):
        build_population([*assocs, association_from_dict(bad)])
    no_rank = asdict(assocs[0]) | {"rank_position": None}
    with pytest.raises(ValueError, match="rank"):
        build_population([association_from_dict(no_rank)])


def test_frozen_rules_fingerprint() -> None:
    fr = frozen_rules()
    assert fr["fingerprint"] == fingerprint(fr["rules"])
    assert frozen_rules() == fr
    assert fr["rules"]["probabilistic"]["log_loss"]["epsilon"] == 1e-6
    canonical_json(fr)


def test_prediction_round_trip(
    run_data: tuple[list[PredictionRecord], list[EvaluationAssociation]],
) -> None:
    preds, _ = run_data
    for rec in preds:
        doc = json.loads(canonical_json(rec.document()))
        assert prediction_from_dict(doc) == rec


def test_figures_render_with_unavailable(metrics: Any) -> None:
    figs = build_figures(metrics)
    assert [f.number for f in figs] == list(range(1, 13))
    for f in figs:
        ET.fromstring(render_svg(f))
        assert rows_csv(f.rows).startswith("figure,panel,series")
    fig1 = render_svg(figs[0])
    assert "UNAVAILABLE: JEV - ORDINAL score semantics" in fig1


def test_script_end_to_end(
    tmp_path: Path,
    run_data: tuple[list[PredictionRecord], list[EvaluationAssociation]],
) -> None:
    preds, assocs = run_data
    run = tmp_path / "run"
    (run / "evaluation").mkdir(parents=True)
    (run / "evaluation" / "associations.jsonl").write_text(
        "\n".join(canonical_json(asdict(a)) for a in assocs), encoding="utf-8"
    )
    for model in ("P", "JEV", "QWEN"):
        folder = run / "predictions" / model
        folder.mkdir(parents=True)
        # W6 store format: {"attempt": n, "record": {...}}
        (folder / f"{TID}.jsonl").write_text(
            "\n".join(
                canonical_json({"attempt": 1, "record": r.document()})
                for r in preds
                if r.model_key == model
            ),
            encoding="utf-8",
        )
    (run / "ledger").mkdir()
    sim_usage = asdict(UsageRecord("SIMULATOR", "SHARED", cost_usd_observed=0.0))
    (run / "ledger" / "usage.jsonl").write_text(
        "\n".join(
            canonical_json(row)
            for row in (
                {"v": 1, "seq": 1, "op": "open", "caps_usd": {}},
                {"v": 1, "seq": 2, "op": "settle", "key": "sim-d01", "usage": sim_usage},
                {"v": 1, "seq": 3, "op": "release", "key": "x"},
            )
        ),
        encoding="utf-8",
    )
    script = Path(__file__).resolve().parents[2] / "scripts" / "lp_evaluate.py"
    spec = importlib.util.spec_from_file_location("lp_evaluate", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--run-dir", str(run)]) == 0
    out = run / "evaluation"
    metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["population"]["n_common_intersection"] == 8
    for view in ("full_intended", "common_intersection"):
        assert len(list((out / "figures" / view).glob("fig*.svg"))) == 12
        assert (out / "figures" / view / "index.html").exists()
    assert (out / "tables" / "summary.md").exists()
    manifest = json.loads((out / "outputs_manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["inputs"]) == 5
    ledger_rows = metrics["operations"]["ledger_summary"]
    assert [(r["component"], r["n_entries"]) for r in ledger_rows] == [("SIMULATOR", 1)]

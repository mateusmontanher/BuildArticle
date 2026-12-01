"""Fail-closed local replay in two explicit phases; never performs provider calls.

The prospective manifest and post-generation trajectory seal require independently retained
hashes. The prediction digest returned by ``commit_local`` must be retained independently and
passed to ``evaluate_local``. Hashes do not authenticate approvals or prove their timing.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from buildarticle.fse.adapters.cache import Transport, usage_to_doc
from buildarticle.fse.adapters.payload import build_payload
from buildarticle.fse.adapters.replies import DeepSeekReplyPolicy, JevReplyPolicy
from buildarticle.fse.adapters.requests import (
    build_deepseek_request,
    build_jev_request,
    fse_jev_route,
    load_deepseek_route,
)
from buildarticle.fse.context.window import parse_policy
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.ledger.authorization import AuthorizationRecord, require_route
from buildarticle.fse.ledger.ledger import FseBudgetLedger
from buildarticle.fse.replay.local import commit_predictions, read_commit, window_snapshot
from buildarticle.fse.replay.paid_ledger import ledger_backed_runner
from buildarticle.fse.replay.sealed import (
    ReplayAnchorError,
    prepare_anchored_predictions,
    sealed_public_prefix,
)
from buildarticle.fse.replay.transport import LedgerBoundHttpsTransport
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary
from buildarticle.longitudinal.evaluation_v2 import concordance

REPO_ROOT = Path(__file__).resolve().parents[4]
REQUIRED_ARTIFACTS = (
    "src/buildarticle/fse/replay/local.py",
    "src/buildarticle/fse/replay/sealed.py",
    "src/buildarticle/fse/replay/workflow.py",
    "src/buildarticle/fse/adapters/p_pin.py",
    "src/buildarticle/fse/context/window.py",
    "src/buildarticle/fse/contracts.py",
    "src/buildarticle/data/v0/contract.py",
    "src/buildarticle/longitudinal/adapters/p_adapter.py",
    "src/buildarticle/longitudinal/evaluation_v2.py",
    "runs/p-m2m3-final-v1/model.json",
)
REQUIRED_PAID_ARTIFACTS = (
    "src/buildarticle/fse/replay/paid_ledger.py",
    "src/buildarticle/fse/replay/transport.py",
    "src/buildarticle/fse/adapters/cache.py",
    "src/buildarticle/fse/adapters/payload.py",
    "src/buildarticle/fse/adapters/requests.py",
    "src/buildarticle/fse/adapters/replies.py",
    "src/buildarticle/fse/adapters/prompts/deepseek_prob_fse_v1.txt",
    "src/buildarticle/fse/ledger/authorization.py",
    "src/buildarticle/fse/ledger/ledger.py",
    "src/buildarticle/longitudinal/adapters/jev_adapter.py",
    "configs/fse/providers_v1.json",
)


def _manifest(
    path: Path, expected_sha256: str, trajectory_id: str, lesson_index: int
) -> dict[str, Any]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ReplayAnchorError("freeze manifest differs from retained hash")
    manifest = json.loads(raw)
    contract = manifest.get("replay_contract")
    if not isinstance(contract, dict):
        raise ReplayAnchorError("freeze does not declare replay contract")
    try:
        parse_policy(contract["primary_window"])
        anchors = contract["anchor_lessons"][trajectory_id]
        artifacts = contract["artifact_sha256"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ReplayAnchorError("invalid replay policy, anchors, or artifacts") from exc
    if not isinstance(anchors, list) or any(type(k) is not int for k in anchors):
        raise ReplayAnchorError("anchor lessons must be an integer list")
    if len(set(anchors)) != len(anchors) or lesson_index not in anchors:
        raise ReplayAnchorError("lesson is not an approved primary anchor")
    if not isinstance(artifacts, dict) or not set(REQUIRED_ARTIFACTS).issubset(artifacts):
        raise ReplayAnchorError("freeze does not bind required replay code and P checkpoint")
    for relative in REQUIRED_ARTIFACTS:
        expected = artifacts[relative]
        actual = hashlib.sha256((REPO_ROOT / relative).read_bytes()).hexdigest()
        if expected != actual:
            raise ReplayAnchorError(f"frozen artifact differs: {relative}")
    return contract


def commit_local(
    layout: TrajectoryLayout,
    *,
    lesson_index: int,
    freeze_manifest: Path,
    freeze_sha256: str,
    seal_sha256: str,
    destination: Path,
) -> str:
    """Predict P/B0–B3 using the frozen policy, then durably commit before evaluation."""
    contract = _manifest(freeze_manifest, freeze_sha256, layout.trajectory_id, lesson_index)
    prefix = sealed_public_prefix(
        layout,
        lesson_index=lesson_index,
        freeze_manifest=freeze_manifest,
        freeze_sha256=freeze_sha256,
        trajectory_seal_sha256=seal_sha256,
    )
    body = prepare_anchored_predictions(prefix, contract["primary_window"])
    body["phase"] = "PRIMARY"
    return commit_predictions(destination, body)


def commit_primary(
    layout: TrajectoryLayout,
    *,
    lesson_index: int,
    freeze_manifest: Path,
    freeze_sha256: str,
    seal_sha256: str,
    destination: Path,
    cache_path: Path,
    authorization: AuthorizationRecord,
    ledger: FseBudgetLedger,
    transport: Transport,
) -> str:
    """Commit all seven models on one frozen public window before evaluating outcomes.

    This function supplies no network transport or credentials. The caller is responsible for
    independently verified researcher approval and retaining the returned digest before evaluation.
    Every paid request goes through the SQLite ledger and content cache.
    """
    contract = _manifest(freeze_manifest, freeze_sha256, layout.trajectory_id, lesson_index)
    artifacts = contract["artifact_sha256"]
    if not set(REQUIRED_PAID_ARTIFACTS).issubset(artifacts):
        raise ReplayAnchorError("freeze does not bind paid replay artifacts")
    for name in REQUIRED_PAID_ARTIFACTS:
        if hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest() != artifacts[name]:
            raise ReplayAnchorError(f"frozen artifact differs: {name}")
    paid = contract.get("paid")
    if (
        not isinstance(paid, dict)
        or paid.get("authorization_fingerprint") != authorization.fingerprint
    ):
        raise ReplayAnchorError("freeze does not bind the researcher authorization record")
    reservations = paid.get("reservation_usd")
    if not isinstance(reservations, dict) or set(reservations) != {
        "typesafe_jev",
        "openrouter_deepseek",
    }:
        raise ReplayAnchorError("freeze needs both paid route reservations")
    for route in reservations:
        require_route(route, authorization)
    bounds = paid.get("billing_upper_bounds")
    if not isinstance(bounds, dict) or set(bounds) != set(reservations):
        raise ReplayAnchorError("freeze lacks verified per-route billing upper bounds")
    for route, minimum_input, minimum_output in (
        ("typesafe_jev", 64000, 0),
        ("openrouter_deepseek", 1048576, 4096),
    ):
        rule = bounds[route]
        if not isinstance(rule, dict) or rule.get("verified") is not True:
            raise ReplayAnchorError(f"{route}: billing bound has not been verified")
        if not isinstance(rule.get("evidence"), str) or not rule["evidence"].strip():
            raise ReplayAnchorError(f"{route}: billing bound has no evidence")
        input_max = rule.get("input_tokens_max")
        output_max = rule.get("output_tokens_max")
        if (
            type(input_max) is not int
            or input_max < minimum_input
            or type(output_max) is not int
            or output_max < minimum_output
        ):
            raise ReplayAnchorError(f"{route}: billing token maxima are not conservative")
        try:
            amounts = [
                Decimal(str(rule[key]))
                for key in ("input_usd_per_million", "output_usd_per_million", "fees_upper_usd")
            ]
            reserve = Decimal(reservations[route])
        except (KeyError, ValueError, InvalidOperation, TypeError) as exc:
            raise ReplayAnchorError(f"{route}: invalid billing bound") from exc
        if any(not value.is_finite() or value < 0 for value in amounts):
            raise ReplayAnchorError(f"{route}: invalid billing amount")
        minimum_rates = (
            (Decimal("0.042"), Decimal("0"))
            if route == "typesafe_jev"
            else (Decimal("0.20"), Decimal("0.60"))
        )
        if amounts[0] < minimum_rates[0] or amounts[1] < minimum_rates[1]:
            raise ReplayAnchorError(
                f"{route}: frozen rates below conservative published references"
            )
        upper = (Decimal(input_max) * amounts[0] + Decimal(output_max) * amounts[1]) / Decimal(
            1_000_000
        ) + amounts[2]
        if amounts[0] <= 0 or not reserve.is_finite() or reserve < upper:
            raise ReplayAnchorError(f"{route}: per-call reservation below verified upper bound")
    ledger_config = json.loads(ledger._config_text)
    config_sha = hashlib.sha256(ledger._config_text.encode("utf-8")).hexdigest()
    if (
        paid.get("ledger_config_sha256") != config_sha
        or ledger_config.get("authorization_fingerprint") != authorization.fingerprint
    ):
        raise ReplayAnchorError("budget ledger configuration does not match the freeze")
    prefix = sealed_public_prefix(
        layout,
        lesson_index=lesson_index,
        freeze_manifest=freeze_manifest,
        freeze_sha256=freeze_sha256,
        trajectory_seal_sha256=seal_sha256,
    )
    policy = contract["primary_window"]
    if destination.exists():
        stored = read_commit(destination)
        expected_window = dict(zip(("kind", "value"), parse_policy(policy), strict=True))
        if (
            stored.get("phase") != "PRIMARY_COMPLETE"
            or stored.get("trajectory_id") != layout.trajectory_id
            or stored.get("prediction_lesson_index") != lesson_index
            or stored.get("full_snapshot_id") != prefix.snapshot.snapshot_id
            or stored.get("window") != expected_window
            or stored.get("provenance", {}).get("freeze_sha256") != freeze_sha256
            or stored.get("provenance", {}).get("trajectory_seal_sha256") != seal_sha256
        ):
            raise ReplayAnchorError("existing prediction commit differs from frozen anchor")
        return str(json.loads(destination.read_bytes())["sha256"])
    snapshot = window_snapshot(prefix.snapshot, policy)
    history = build_payload(snapshot, windowed=policy != "FULL")
    subjects = tuple(sorted(snapshot.eligible_subject_ids))
    glossary = dict(subject_glossary(subjects))
    jev = fse_jev_route()
    deepseek = load_deepseek_route(REPO_ROOT / "configs/fse/providers_v1.json")
    # Build both requests before either send so context/schema errors cannot cause a partial spend.
    jev_request = build_jev_request(jev, history, glossary)
    deepseek_request = build_deepseek_request(deepseek, history, glossary)
    if isinstance(transport, LedgerBoundHttpsTransport):
        if transport.ledger is not ledger:
            raise ReplayAnchorError("transport must use the same budget ledger")
        transport.bind(jev_request)
        transport.bind(deepseek_request)
    runner = ledger_backed_runner(
        store_path=cache_path,
        transport=transport,
        ledger=ledger,
        authorization=authorization,
        reservation_usd=reservations,
    )
    body = prepare_anchored_predictions(prefix, policy)
    jev_result = runner.call(jev_request, JevReplyPolicy(jev.model, subjects))
    deepseek_result = runner.call(
        deepseek_request,
        DeepSeekReplyPolicy(
            deepseek.expected_reply_model, deepseek.expected_reply_provider, subjects
        ),
    )
    body["predictions"]["P_FULL"] = body["predictions"].pop("P")
    body["predictions"]["JEV_V2_1"] = dict(jev_result.value.scores)
    body["predictions"]["DEEPSEEK_PROB"] = dict(deepseek_result.value.probabilities)
    body["paid_requests"] = {
        name: {
            "request_key": result.request_key,
            "usage": usage_to_doc(result.usage),
            "transport_observation": (
                transport.observations.get(result.request_key)
                if isinstance(transport, LedgerBoundHttpsTransport) and not result.from_cache
                else None
            ),
        }
        for name, result in (("JEV_V2_1", jev_result), ("DEEPSEEK_PROB", deepseek_result))
    }
    body["phase"] = "PRIMARY_COMPLETE"
    return commit_predictions(destination, body)


def evaluate_local(
    layout: TrajectoryLayout,
    *,
    lesson_index: int,
    freeze_manifest: Path,
    freeze_sha256: str,
    seal_sha256: str,
    prediction_path: Path,
    prediction_sha256: str,
    _complete_primary: bool = False,
) -> dict[str, Any]:
    """Evaluate only a previously committed prediction against its sealed lesson.

    The separately retained digest is the commit body digest returned by ``commit_local``.
    The caller is responsible for recording it before opening target outcomes.
    """
    contract = _manifest(freeze_manifest, freeze_sha256, layout.trajectory_id, lesson_index)
    # Until the full multi-model commit exists, local-only evaluation must not expose outcomes in
    # the scientific run while paid predictions remain uncommitted.
    if (
        not _complete_primary
        and json.loads(freeze_manifest.read_bytes()).get("test_only") is not True
    ):
        raise ReplayAnchorError("local-only evaluation is restricted to synthetic test manifests")
    envelope = json.loads(prediction_path.read_bytes())
    if envelope.get("sha256") != prediction_sha256:
        raise ReplayAnchorError("prediction commit differs from independently retained hash")
    body = read_commit(prediction_path)
    prefix = sealed_public_prefix(
        layout,
        lesson_index=lesson_index,
        freeze_manifest=freeze_manifest,
        freeze_sha256=freeze_sha256,
        trajectory_seal_sha256=seal_sha256,
    )
    if (
        body.get("trajectory_id") != layout.trajectory_id
        or body.get("prediction_lesson_index") != lesson_index
        or body.get("full_snapshot_id") != prefix.snapshot.snapshot_id
        or body.get("phase") != ("PRIMARY_COMPLETE" if _complete_primary else "PRIMARY")
        or body.get("window")
        != dict(zip(("kind", "value"), parse_policy(contract["primary_window"]), strict=True))
        or body.get("provenance", {}).get("freeze_sha256") != freeze_sha256
        or body.get("provenance", {}).get("trajectory_seal_sha256") != seal_sha256
    ):
        raise ReplayAnchorError("prediction does not match the frozen anchor and policy")
    target = read_json_object(layout.lesson_path(lesson_index))
    outcomes: dict[str, list[int | None]] = {}
    for event in target["exposures"]:
        outcomes.setdefault(event["subject_id"], []).append(event["observed_y"])
    predictions = body["predictions"]
    metrics = {}
    models = (
        ("P_FULL", "B0", "B1", "B2", "B3", "JEV_V2_1", "DEEPSEEK_PROB")
        if _complete_primary
        else ("P", "B0", "B1", "B2", "B3")
    )
    if set(predictions) != set(models):
        raise ReplayAnchorError("prediction commit lacks complete model coverage")
    for model in models:
        scores = (
            predictions[model]["risk_by_subject"]
            if model in ("P", "P_FULL")
            else predictions[model]
        )
        result = concordance(outcomes, scores)
        metrics[model] = {**asdict(result), "value": result.value}
    return {
        "prediction_sha256": prediction_sha256,
        "trajectory_id": layout.trajectory_id,
        "lesson_index": lesson_index,
        "outcomes": outcomes,
        "concordance": metrics,
    }


def evaluate_primary(
    layout: TrajectoryLayout,
    *,
    lesson_index: int,
    freeze_manifest: Path,
    freeze_sha256: str,
    seal_sha256: str,
    prediction_path: Path,
    prediction_sha256: str,
) -> dict[str, Any]:
    """Evaluate only after a complete seven-model prediction commit was retained."""
    return evaluate_local(
        layout,
        lesson_index=lesson_index,
        freeze_manifest=freeze_manifest,
        freeze_sha256=freeze_sha256,
        seal_sha256=seal_sha256,
        prediction_path=prediction_path,
        prediction_sha256=prediction_sha256,
        _complete_primary=True,
    )

"""Coordinator-owned factories wiring the real workstream components into ``scripts/lp_run.py``.

Every factory takes one ``engine.WiringContext``. Options (``--option KEY=VALUE``):

* ``bank_dir`` (default ``<run_dir>/bank``), ``bank_fingerprint`` (expected, optional)
* ``sampling_config`` (default ``configs/longitudinal/sampling_v1.json``)
* ``profiles`` (default ``configs/longitudinal/profiles_v1.json``)
* ``sim_seed`` (default 20261130)
* ``authorization_ref`` - researcher approval reference; required for paid Jev/Qwen calls
* ``jev_transport`` / ``qwen_transport`` - ``mock`` (default) or ``live``
* ``p_measure_memory`` - ``0``/``1`` (default 0: tracemalloc distorts latency, W3 note)
* ``attribution_version`` - ``lp1`` (default) or ``target-only-v2`` for P and simulator

Live transports also need the provider keys in the process environment; ``load_env_file``
reads ``.env`` without printing anything.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.adapters.jev_adapter import (
    HttpJevTransport,
    JevAdapter,
    JevConfig,
    MockJevTransport,
)
from buildarticle.longitudinal.adapters.p_adapter import PAdapter
from buildarticle.longitudinal.adapters.qwen_adapter import (
    MockTransport,
    OpenRouterHttpTransport,
    QwenAdapter,
    QwenInferenceConfig,
)
from buildarticle.longitudinal.agenda_v2 import PairedAgendaSampler
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.engine import WiringContext
from buildarticle.longitudinal.sampler import ExogenousSubjectSampler, load_sampling_config
from buildarticle.longitudinal.simulator.external import ExternalFileSimulator
from buildarticle.longitudinal.simulator.mock import MockSimulator
from buildarticle.longitudinal.simulator.profiles import ProfileSet, load_profiles
from buildarticle.longitudinal.simulator.state import initial_state
from buildarticle.longitudinal.staple import StapleExerciseBank, load_bank

REPO = Path(__file__).resolve().parents[3]
DEFAULT_SAMPLING = REPO / "configs" / "longitudinal" / "sampling_v1.json"
DEFAULT_PROFILES = REPO / "configs" / "longitudinal" / "profiles_v1.json"
DEFAULT_SIM_SEED = 20261130


def load_env_file(path: Path = REPO / ".env") -> None:
    """Populate missing environment variables from ``KEY=VALUE`` lines (values never echoed)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _opt(ctx: WiringContext, key: str, default: str) -> str:
    return str(ctx.options.get(key, default))


def _profiles(ctx: WiringContext) -> ProfileSet:
    return load_profiles(_opt(ctx, "profiles", str(DEFAULT_PROFILES)))


def build_bank(ctx: WiringContext) -> StapleExerciseBank:
    expected = ctx.options.get("bank_fingerprint")
    return load_bank(
        Path(_opt(ctx, "bank_dir", str(ctx.run_dir / "bank"))),
        expected_fingerprint=str(expected) if expected else None,
    )


def build_sampler(ctx: WiringContext) -> ExogenousSubjectSampler:
    config = load_sampling_config(Path(_opt(ctx, "sampling_config", str(DEFAULT_SAMPLING))))
    return ExogenousSubjectSampler(ctx.bank, config)


def build_agenda_v2_sampler(ctx: WiringContext) -> PairedAgendaSampler:
    """LP2 exogenous paired agenda (A and D share the exercise sequence)."""
    return PairedAgendaSampler(ctx.bank)


def build_corrector(ctx: WiringContext) -> AcceptedAnswerCorrector:
    return AcceptedAnswerCorrector()


def build_mock_simulator(ctx: WiringContext) -> MockSimulator:
    return MockSimulator(
        _profiles(ctx),
        AcceptedAnswerCorrector(),
        attribution_version=_opt(ctx, "attribution_version", "lp1"),
    )


def build_external_simulator(ctx: WiringContext) -> ExternalFileSimulator:
    return ExternalFileSimulator(
        _profiles(ctx),
        AcceptedAnswerCorrector(),
        attribution_version=_opt(ctx, "attribution_version", "lp1"),
    )


def build_initial_state(ctx: WiringContext) -> dict[str, Any]:
    if ctx.profile_id is None or ctx.trajectory_id is None:
        raise ValueError("initial state needs profile and trajectory ids")
    profiles = _profiles(ctx)
    state = initial_state(
        profiles.profile(ctx.profile_id),
        trajectory_id=ctx.trajectory_id,
        seed=int(_opt(ctx, "sim_seed", str(DEFAULT_SIM_SEED))),
        subject_ids=ctx.bank.eligible_subjects(),
        profile_fingerprint=profiles.fingerprint,
    )
    mapping = dict(state.to_mapping())
    version = _opt(ctx, "attribution_version", "lp1")
    if version not in ("lp1", "target-only-v2"):
        raise ValueError("unknown attribution version")
    if version != "lp1":
        mapping["attribution_version"] = version
    return mapping


def build_p_adapter(ctx: WiringContext) -> PAdapter:
    return PAdapter(
        measure_memory=_opt(ctx, "p_measure_memory", "0") == "1",
        attribution_version=_opt(ctx, "attribution_version", "lp1"),
    )


def _calendar_v2(ctx: WiringContext) -> bool:
    version = _opt(ctx, "history_serialization", "lp1")
    attribution = _opt(ctx, "attribution_version", "lp1")
    if version not in ("lp1", "calendar-v2"):
        raise ValueError("unknown history serialization")
    if (version == "calendar-v2") != (attribution == "target-only-v2"):
        raise ValueError("calendar-v2 and target-only-v2 must be selected together")
    return version == "calendar-v2"


def build_jev_adapter(ctx: WiringContext) -> JevAdapter:
    if ctx.ledger is None:
        raise ValueError("Jev adapter needs the shared budget ledger")
    live = _opt(ctx, "jev_transport", "mock") == "live"
    if live:
        load_env_file()
    config = JevConfig(
        calendar_serialization_v2=_calendar_v2(ctx),
        calendar_legend_v2_1=_opt(ctx, "jev_calendar_legend", "0") == "1",
        authorization_ref=_opt(ctx, "authorization_ref", "") if live else "",
        raw_dir=str(ctx.run_dir / "raw" / "JEV"),
    )
    transport = HttpJevTransport() if live else MockJevTransport()
    return JevAdapter(transport, ctx.ledger, config)


def build_qwen_adapter(ctx: WiringContext) -> QwenAdapter:
    if ctx.ledger is None:
        raise ValueError("Qwen adapter needs the shared budget ledger")
    live = _opt(ctx, "qwen_transport", "mock") == "live"
    if live:
        load_env_file()
    transport = (
        OpenRouterHttpTransport(live_calls_authorized=bool(_opt(ctx, "authorization_ref", "")))
        if live
        else MockTransport()
    )
    return QwenAdapter(
        transport=transport,
        ledger=ctx.ledger,
        config=QwenInferenceConfig(calendar_serialization_v2=_calendar_v2(ctx)),
        raw_dir=ctx.run_dir / "raw" / "QWEN",
    )


def build_llm_v2_adapter(ctx: WiringContext) -> Any:
    """LP2 LLM competitor (selected in LP-R3) from a frozen ``LlmAdapterConfig`` JSON."""
    import json
    from dataclasses import fields

    from buildarticle.longitudinal.adapters.llm_v2 import (
        LlmAdapterConfig,
        LlmAdapterV2,
        deterministic_mock_reply_v2,
    )

    path = _opt(ctx, "llm_config", "")
    if not path:
        raise ValueError("llm_config option (frozen LlmAdapterConfig JSON) is required")
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    names = {f.name for f in fields(LlmAdapterConfig)}
    unknown = sorted(set(raw) - names)
    if unknown:
        raise ValueError(f"unknown LlmAdapterConfig fields {unknown}")
    kwargs: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in raw.items()}
    config = LlmAdapterConfig(**kwargs)
    live = _opt(ctx, "qwen_transport", "mock") == "live"
    if live:
        load_env_file()
    transport = (
        OpenRouterHttpTransport(live_calls_authorized=bool(_opt(ctx, "authorization_ref", "")))
        if live
        else MockTransport(default=deterministic_mock_reply_v2)
    )
    if ctx.ledger is None:
        raise ValueError("a budget ledger is required")
    return LlmAdapterV2(
        transport=transport, ledger=ctx.ledger, raw_dir=ctx.run_dir / "raw" / "LLM", config=config
    )

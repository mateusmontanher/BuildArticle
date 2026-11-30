"""W8 - usage, cost and budget ledger of the longitudinal pilot.

``JsonlBudgetLedger`` implements ``contracts.BudgetLedger``:

* per-component USD caps plus a global cap; a component absent from the caps, or capped at
  ``0``, is UNAUTHORIZED and every reservation for it is refused (even a zero one);
* ``reserve`` is atomic under a ``threading.Lock`` and refuses when the cap would be exceeded
  counting settled charges AND outstanding reservations;
* every operation is appended (fsync) to ``ledger/usage.jsonl`` *before* the in-memory state
  changes; ``ledger/budget.json`` is a derived state snapshot rewritten atomically;
* ``settle`` is idempotent by key (same usage -> no-op, different usage -> ``ValueError``);
* reload after a crash replays the log; reservations still outstanding are ORPHANED and keep
  counting as spent until explicitly reconciled with ``settle`` or ``release``.

Charge rule on settle (documented, conservative): the provider-observed cost when reported,
else the estimated cost, else the full reserved amount (``RESERVATION_FALLBACK``). The charge
basis is logged. Observed and estimated costs are always aggregated separately and never summed
into one figure.

Money is handled internally as integer nano-USD so cap comparisons are exact.
"""

from __future__ import annotations

import datetime as _dt
import math
import os
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from buildarticle.longitudinal.contracts import (
    BudgetExceeded,
    Component,
    CostCategory,
    UsageRecord,
    canonical_json,
    fingerprint,
)
from buildarticle.longitudinal.history import (
    IntegrityViolation,
    append_line_durable,
    atomic_write_text,
    plain,
    read_jsonl,
    repair_torn_tail,
)

LEDGER_VERSION = "lp-ledger-v1"
ASSUMPTION_UNVERIFIED: Final = "ASSUMPTION_UNVERIFIED"

COMPONENTS: tuple[Component, ...] = (
    "P",
    "JEV",
    "QWEN",
    "SIMULATOR",
    "CORRECTION",
    "STAPLE",
    "HARNESS",
    "EVALUATION",
    "STORAGE",
)
COMPETITOR_COMPONENTS: frozenset[str] = frozenset({"P", "JEV", "QWEN"})

ChargeBasis = Literal["OBSERVED", "ESTIMATED", "RESERVATION_FALLBACK"]

_NANO = 1_000_000_000


def _to_nano(usd: float) -> int:
    if not math.isfinite(usd) or usd < 0:
        raise ValueError(f"USD amount must be finite and >= 0, got {usd!r}")
    return round(usd * _NANO)


def _usd(nano: int) -> float:
    return nano / _NANO


def usage_to_dict(usage: UsageRecord) -> dict[str, Any]:
    result: dict[str, Any] = plain(usage)
    return result


def usage_from_dict(data: Mapping[str, Any]) -> UsageRecord:
    values = dict(data)
    values["phases_ms"] = {str(k): float(v) for k, v in dict(values.get("phases_ms") or {}).items()}
    return UsageRecord(**values)


def charge_for(usage: UsageRecord, reserved_nano: int) -> tuple[int, ChargeBasis]:
    if usage.cost_usd_observed is not None:
        return _to_nano(usage.cost_usd_observed), "OBSERVED"
    if usage.cost_usd_estimated is not None:
        return _to_nano(usage.cost_usd_estimated), "ESTIMATED"
    return reserved_nano, "RESERVATION_FALLBACK"


def _utc_now() -> _dt.datetime:
    return _dt.datetime.now(_dt.UTC)


@dataclass(slots=True)
class _Reservation:
    component: Component
    nano: int
    orphaned: bool = False


@dataclass(slots=True)
class _Settlement:
    component: Component
    charge_nano: int
    usage_fp: str


class JsonlBudgetLedger:
    """Thread-safe, crash-safe, append-only budget ledger (``contracts.BudgetLedger``)."""

    USAGE = "usage.jsonl"
    BUDGET = "budget.json"

    def __init__(
        self,
        directory: Path,
        caps_usd: Mapping[str, float],
        *,
        global_cap_usd: float,
        clock: Callable[[], _dt.datetime] = _utc_now,
    ) -> None:
        unknown = set(caps_usd) - set(COMPONENTS)
        if unknown:
            raise ValueError(f"unknown components in caps: {sorted(unknown)}")
        self._dir = directory
        self._usage_path = directory / self.USAGE
        self._budget_path = directory / self.BUDGET
        self._clock = clock
        self._caps: dict[Component, int] = {c: _to_nano(caps_usd.get(c, 0.0)) for c in COMPONENTS}
        self._global = _to_nano(global_cap_usd)
        self._lock = threading.Lock()
        self._outstanding: dict[str, _Reservation] = {}
        self._settled: dict[str, _Settlement] = {}
        self._released: set[str] = set()
        self._usage_keys: dict[str, str] = {}
        self._spent: dict[Component, int] = dict.fromkeys(COMPONENTS, 0)
        self._overrun: dict[Component, int] = dict.fromkeys(COMPONENTS, 0)
        self._entries: list[dict[str, Any]] = []
        self._seq = 0
        with self._lock:
            torn = self._load()
            orphans = sorted(self._outstanding)
            for key in orphans:
                self._outstanding[key].orphaned = True
            self._append(
                {
                    "op": "open",
                    "caps_usd": {c: _usd(n) for c, n in self._caps.items()},
                    "global_cap_usd": _usd(self._global),
                    "orphaned_reservations": orphans,
                    "recovered_torn_bytes": torn,
                }
            )
            self._write_state()

    # -- persistence --------------------------------------------------------------------

    def _load(self) -> int:
        torn = repair_torn_tail(self._usage_path)
        rows, _ = read_jsonl(self._usage_path)
        for row in rows:
            self._apply(row)
            self._entries.append(row)
            self._seq = max(self._seq, int(row.get("seq", 0)))
        return torn

    def _append(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        row = {
            "v": LEDGER_VERSION,
            "seq": self._seq,
            "at_utc": self._clock().isoformat(),
            **payload,
        }
        append_line_durable(self._usage_path, canonical_json(row))
        self._entries.append(row)
        return row

    def _apply(self, row: Mapping[str, Any]) -> None:
        op = row.get("op")
        key = str(row.get("key", ""))
        if op == "reserve":
            comp = _component(row["component"])
            self._outstanding[key] = _Reservation(comp, int(row["nano"]))
        elif op == "settle":
            res = self._outstanding.pop(key, None)
            comp = _component(row["component"])
            charge = int(row["charge_nano"])
            self._settled[key] = _Settlement(comp, charge, str(row["usage_fp"]))
            self._spent[comp] += charge
            if res is not None and charge > res.nano:
                self._overrun[comp] += charge - res.nano
        elif op == "release":
            self._outstanding.pop(key, None)
            self._released.add(key)
        elif op == "usage":
            self._usage_keys[key] = str(row["usage_fp"])
        elif op in ("open", "refused"):
            pass
        else:
            raise IntegrityViolation(f"unknown ledger op {op!r}")

    def _write_state(self) -> None:
        atomic_write_text(self._budget_path, canonical_json(self._state_unlocked()))

    # -- helpers ------------------------------------------------------------------------

    def _outstanding_by(self, comp: Component) -> int:
        return sum(r.nano for r in self._outstanding.values() if r.component == comp)

    def _committed_total(self) -> int:
        return sum(self._spent.values()) + sum(r.nano for r in self._outstanding.values())

    def _remaining_nano(self, comp: Component) -> int:
        if self._caps[comp] == 0:
            return 0
        own = self._caps[comp] - self._spent[comp] - self._outstanding_by(comp)
        glob = self._global - self._committed_total()
        return max(0, min(own, glob))

    def _state_unlocked(self) -> dict[str, Any]:
        per = {
            c: {
                "cap_usd": _usd(self._caps[c]),
                "authorized": self._caps[c] > 0,
                "spent_usd": _usd(self._spent[c]),
                "outstanding_usd": _usd(self._outstanding_by(c)),
                "overrun_usd": _usd(self._overrun[c]),
                "remaining_usd": _usd(self._remaining_nano(c)),
            }
            for c in COMPONENTS
        }
        return {
            "v": LEDGER_VERSION,
            "seq": self._seq,
            "global_cap_usd": _usd(self._global),
            "global_committed_usd": _usd(self._committed_total()),
            "global_remaining_usd": _usd(max(0, self._global - self._committed_total())),
            "components": per,
            "outstanding_keys": sorted(self._outstanding),
            "orphaned_keys": sorted(k for k, r in self._outstanding.items() if r.orphaned),
            "n_settled": len(self._settled),
            "n_released": len(self._released),
            "n_usage_only": len(self._usage_keys),
            "note": "outstanding (incl. orphaned) reservations count as spent until reconciled",
        }

    def _key_used(self, key: str) -> bool:
        return (
            key in self._outstanding
            or key in self._settled
            or key in self._released
            or key in self._usage_keys
        )

    # -- BudgetLedger protocol ----------------------------------------------------------

    def reserve(
        self,
        component: Component,
        usd: float,
        *,
        key: str,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        comp = _component(component)
        nano = _to_nano(usd)
        if not key:
            raise ValueError("reservation key required")
        with self._lock:
            existing = self._outstanding.get(key)
            if existing is not None:
                if existing.component == comp and existing.nano == nano:
                    return  # idempotent re-reservation
                raise ValueError(f"key {key!r} already reserved with different terms")
            if self._key_used(key):
                raise ValueError(f"key {key!r} already used")
            reason = None
            if self._caps[comp] == 0:
                reason = f"component {comp} not authorized (cap 0)"
            elif self._spent[comp] + self._outstanding_by(comp) + nano > self._caps[comp]:
                reason = f"component {comp} cap {_usd(self._caps[comp])} USD would be exceeded"
            elif self._committed_total() + nano > self._global:
                reason = f"global cap {_usd(self._global)} USD would be exceeded"
            if reason is not None:
                self._append(
                    {
                        "op": "refused",
                        "key": key,
                        "component": comp,
                        "nano": nano,
                        "reason": reason,
                        "meta": plain(meta or {}),
                    }
                )
                raise BudgetExceeded(reason)
            self._append(
                {
                    "op": "reserve",
                    "key": key,
                    "component": comp,
                    "nano": nano,
                    "usd": _usd(nano),
                    "meta": plain(meta or {}),
                }
            )
            self._outstanding[key] = _Reservation(comp, nano)
            self._write_state()

    def settle(
        self, key: str, usage: UsageRecord, *, meta: Mapping[str, Any] | None = None
    ) -> None:
        ufp = fingerprint(usage_to_dict(usage))
        with self._lock:
            done = self._settled.get(key)
            if done is not None:
                if done.usage_fp == ufp:
                    return  # idempotent
                raise ValueError(f"key {key!r} already settled with different usage")
            res = self._outstanding.get(key)
            if res is None:
                raise KeyError(f"settle without an outstanding reservation: {key!r}")
            if usage.component != res.component:
                raise ValueError("usage component differs from the reservation")
            charge, basis = charge_for(usage, res.nano)
            self._append(
                {
                    "op": "settle",
                    "key": key,
                    "component": res.component,
                    "category": usage.category,
                    "reserved_nano": res.nano,
                    "charge_nano": charge,
                    "charge_usd": _usd(charge),
                    "charge_basis": basis,
                    "overrun_usd": _usd(max(0, charge - res.nano)),
                    "reconciled_orphan": res.orphaned,
                    "usage_fp": ufp,
                    "usage": usage_to_dict(usage),
                    "meta": plain(meta or {}),
                }
            )
            del self._outstanding[key]
            self._settled[key] = _Settlement(res.component, charge, ufp)
            self._spent[res.component] += charge
            if charge > res.nano:
                self._overrun[res.component] += charge - res.nano
            self._write_state()

    def release(self, key: str) -> None:
        with self._lock:
            if key in self._released:
                return
            if key in self._settled:
                raise ValueError(f"key {key!r} already settled; cannot release")
            res = self._outstanding.get(key)
            if res is None:
                raise KeyError(f"release of unknown reservation {key!r}")
            self._append(
                {
                    "op": "release",
                    "key": key,
                    "component": res.component,
                    "nano": res.nano,
                    "reconciled_orphan": res.orphaned,
                }
            )
            del self._outstanding[key]
            self._released.add(key)
            self._write_state()

    def remaining_usd(self, component: Component) -> float:
        with self._lock:
            return _usd(self._remaining_nano(_component(component)))

    # -- extras -------------------------------------------------------------------------

    def record_usage(
        self, key: str, usage: UsageRecord, *, meta: Mapping[str, Any] | None = None
    ) -> None:
        """Log usage that involves no spend (subscription route, local CPU, estimates).

        Refuses any observed charge > 0: real spend must go through reserve/settle.
        Idempotent by key.
        """
        if usage.cost_usd_observed not in (None, 0.0):
            raise ValueError("observed spend must be reserved and settled, not recorded")
        ufp = fingerprint(usage_to_dict(usage))
        with self._lock:
            done = self._usage_keys.get(key)
            if done is not None:
                if done == ufp:
                    return
                raise ValueError(f"usage key {key!r} already recorded with different usage")
            if self._key_used(key):
                raise ValueError(f"key {key!r} already used")
            self._append(
                {
                    "op": "usage",
                    "key": key,
                    "component": usage.component,
                    "category": usage.category,
                    "usage_fp": ufp,
                    "usage": usage_to_dict(usage),
                    "meta": plain(meta or {}),
                }
            )
            self._usage_keys[key] = ufp
            self._write_state()

    def state(self) -> dict[str, Any]:
        with self._lock:
            return self._state_unlocked()

    def orphaned_reservations(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(k for k, r in self._outstanding.items() if r.orphaned))

    def entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._entries)

    @property
    def usage_path(self) -> Path:
        return self._usage_path


def _component(value: object) -> Component:
    if value not in COMPONENTS:
        raise ValueError(f"unknown component {value!r}")
    comp: Component = value
    return comp


def read_ledger_entries(directory: Path) -> list[dict[str, Any]]:
    rows, _ = read_jsonl(directory / JsonlBudgetLedger.USAGE)
    return rows


# --------------------------------------------------------------------------------------------
# Usage aggregation
# --------------------------------------------------------------------------------------------

GroupKey = Literal["component", "category", "model", "trajectory", "sim_day", "utc_date"]


@dataclass(slots=True)
class UsageTotals:
    """Sums over usage records. Observed and estimated costs are separate fields by design;
    there is deliberately no combined total."""

    n_records: int = 0
    requests: int = 0
    primitive_evaluations: int = 0
    retries: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0
    n_tokens_reported: int = 0
    credits: float = 0.0
    cost_usd_observed: float = 0.0
    n_cost_observed: int = 0
    cost_usd_estimated: float = 0.0
    n_cost_estimated: int = 0
    n_cost_unreported: int = 0
    charged_usd: float = 0.0
    wall_ms: float = 0.0
    cpu_ms: float = 0.0
    cost_bases: list[str] = field(default_factory=list)

    def add(self, usage: UsageRecord, *, charged_usd: float = 0.0) -> None:
        self.n_records += 1
        self.requests += usage.requests
        self.primitive_evaluations += usage.primitive_evaluations
        self.retries += usage.retries
        if usage.input_tokens is not None or usage.output_tokens is not None:
            self.n_tokens_reported += 1
        self.input_tokens += usage.input_tokens or 0
        self.output_tokens += usage.output_tokens or 0
        self.reasoning_tokens += usage.reasoning_tokens or 0
        self.cached_tokens += usage.cached_tokens or 0
        self.credits += usage.credits or 0.0
        if usage.cost_usd_observed is not None:
            self.cost_usd_observed += usage.cost_usd_observed
            self.n_cost_observed += 1
        if usage.cost_usd_estimated is not None:
            self.cost_usd_estimated += usage.cost_usd_estimated
            self.n_cost_estimated += 1
        if usage.cost_usd_observed is None and usage.cost_usd_estimated is None:
            self.n_cost_unreported += 1
        self.charged_usd += charged_usd
        self.wall_ms += usage.wall_ms or 0.0
        self.cpu_ms += usage.cpu_ms or 0.0
        if usage.cost_basis and usage.cost_basis not in self.cost_bases:
            self.cost_bases.append(usage.cost_basis)

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = plain(self)
        result["cost_bases"] = sorted(self.cost_bases)
        return result


@dataclass(frozen=True, slots=True)
class UsageRow:
    usage: UsageRecord
    model: str
    trajectory: str
    sim_day: str
    utc_date: str
    charged_usd: float

    def group(self, key: GroupKey) -> str:
        if key == "component":
            return self.usage.component
        if key == "category":
            return self.usage.category
        if key == "model":
            return self.model
        if key == "trajectory":
            return self.trajectory
        if key == "sim_day":
            return self.sim_day
        return self.utc_date


def usage_rows(entries: Iterable[Mapping[str, Any]]) -> list[UsageRow]:
    """Usage-bearing ledger lines (``settle`` and ``usage``) as rows."""
    rows: list[UsageRow] = []
    for e in entries:
        if e.get("op") not in ("settle", "usage"):
            continue
        meta = e.get("meta") or {}
        usage = usage_from_dict(e["usage"])
        rows.append(
            UsageRow(
                usage=usage,
                model=str(meta.get("model_id", usage.component)),
                trajectory=str(meta.get("trajectory_id", "-")),
                sim_day=str(meta.get("day", "-")),
                utc_date=str(e.get("at_utc", "-"))[:10],
                charged_usd=float(e.get("charge_usd", 0.0)),
            )
        )
    return rows


def aggregate_rows(rows: Iterable[UsageRow], by: Sequence[GroupKey]) -> dict[str, UsageTotals]:
    out: dict[str, UsageTotals] = {}
    for row in rows:
        k = "|".join(row.group(g) for g in by) if by else "ALL"
        out.setdefault(k, UsageTotals()).add(row.usage, charged_usd=row.charged_usd)
    return dict(sorted(out.items()))


def aggregate_usage(
    entries: Iterable[Mapping[str, Any]], by: Sequence[GroupKey] = ("component",)
) -> dict[str, dict[str, Any]]:
    """Totals per group (e.g. ``("component",)``, ``("model", "utc_date")``,
    ``("trajectory", "sim_day")``) over ledger entries."""
    return {k: v.as_dict() for k, v in aggregate_rows(usage_rows(entries), by).items()}


def aggregate_usages(usages: Iterable[UsageRecord]) -> UsageTotals:
    totals = UsageTotals()
    for u in usages:
        totals.add(u)
    return totals


def expected_category(component: str) -> CostCategory:
    return "COMPETITOR" if component in COMPETITOR_COMPONENTS else "SHARED"


def competitor_vs_shared(entries: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """COMPETITOR vs SHARED totals; category/component inconsistencies are listed, not fixed."""
    rows = usage_rows(entries)
    mismatches = sorted(
        {
            f"{r.usage.component}:{r.usage.category}"
            for r in rows
            if r.usage.category != expected_category(r.usage.component)
        }
    )
    totals = aggregate_rows(rows, ("category",))
    return {
        "COMPETITOR": totals.get("COMPETITOR", UsageTotals()).as_dict(),
        "SHARED": totals.get("SHARED", UsageTotals()).as_dict(),
        "competitor_by_component": {
            k: v.as_dict()
            for k, v in aggregate_rows(
                [r for r in rows if r.usage.category == "COMPETITOR"], ("component",)
            ).items()
        },
        "category_mismatches": mismatches,
    }


# --------------------------------------------------------------------------------------------
# P equivalent infrastructure cost (ESTIMATE under an explicit pricing assumption)
# --------------------------------------------------------------------------------------------

PricingStatus = Literal["ASSUMPTION_UNVERIFIED", "RESEARCHER_APPROVED"]


@dataclass(frozen=True, slots=True)
class InfraPricing:
    """Explicit pricing assumption for local compute. 1 GB = 2**30 bytes (GiB billing)."""

    usd_per_vcpu_hour: float
    usd_per_gb_hour: float
    status: PricingStatus
    basis: str
    min_billable_ms: float = 1.0
    assumed_memory_bytes: int = 512 * 2**20
    """Used only when no peak memory was measured (flagged ``ASSUMED_DEFAULT``)."""

    def __post_init__(self) -> None:
        for name in ("usd_per_vcpu_hour", "usd_per_gb_hour", "min_billable_ms"):
            v = getattr(self, name)
            if not (math.isfinite(v) and v > 0):
                raise ValueError(f"{name} must be finite and > 0")
        if self.assumed_memory_bytes <= 0:
            raise ValueError("assumed_memory_bytes must be > 0")
        if not self.basis:
            raise ValueError("pricing basis must be documented")


DEFAULT_INFRA_PRICING = InfraPricing(
    usd_per_vcpu_hour=0.04048,
    usd_per_gb_hour=0.004445,
    status=ASSUMPTION_UNVERIFIED,
    basis=(
        "ASSUMPTION_UNVERIFIED: generic on-demand container list-price-like rates "
        "(USD 0.04048 per vCPU-hour, USD 0.004445 per GB-hour) recalled from memory and NOT "
        "verified against any current provider price sheet; billed vCPU-time = "
        "max(cpu_ms, wall_ms, min_billable_ms); memory billed as peak GB x wall time. "
        "Researcher must confirm or replace before any reported comparison."
    ),
)


def infra_pricing_from_config(config: Mapping[str, Any]) -> InfraPricing:
    """Build pricing from config; missing ``status`` defaults to ``ASSUMPTION_UNVERIFIED``."""
    status = str(config.get("status", ASSUMPTION_UNVERIFIED))
    if status not in ("ASSUMPTION_UNVERIFIED", "RESEARCHER_APPROVED"):
        raise ValueError(f"invalid pricing status {status!r}")
    return InfraPricing(
        usd_per_vcpu_hour=float(config["usd_per_vcpu_hour"]),
        usd_per_gb_hour=float(config["usd_per_gb_hour"]),
        status=status,  # type: ignore[arg-type]
        basis=str(config.get("basis") or f"{status}: configured rates without stated basis"),
        min_billable_ms=float(config.get("min_billable_ms", 1.0)),
        assumed_memory_bytes=int(config.get("assumed_memory_bytes", 512 * 2**20)),
    )


@dataclass(frozen=True, slots=True)
class InfraCostEstimate:
    cost_usd_estimated: float
    billed_ms: float
    vcpu_hours: float
    gb_hours: float
    memory_gb: float
    memory_source: Literal["MEASURED_PEAK", "ASSUMED_DEFAULT"]
    pricing_status: PricingStatus
    basis: str
    kind: Literal["ESTIMATED_EQUIVALENT"] = "ESTIMATED_EQUIVALENT"
    """Never an observed charge: P runs locally and is not billed."""

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = plain(self)
        return result

    def to_usage(self, component: Component = "P") -> UsageRecord:
        return UsageRecord(
            component=component,
            category=expected_category(component),
            cost_usd_observed=None,
            cost_usd_estimated=self.cost_usd_estimated,
            cost_basis=f"ESTIMATED_EQUIVALENT[{self.pricing_status}] {self.basis}",
        )


def p_equivalent_infra_cost(
    *,
    cpu_ms: float | None,
    wall_ms: float | None,
    peak_memory_bytes: int | None,
    pricing: InfraPricing = DEFAULT_INFRA_PRICING,
) -> InfraCostEstimate:
    """Equivalent infrastructure cost of measured local compute. Strictly positive.

    Raises ``ValueError`` when neither CPU nor wall time was measured (no invented numbers).
    """
    measured = [v for v in (cpu_ms, wall_ms) if v is not None]
    if not measured:
        raise ValueError("no cpu_ms/wall_ms measurement: equivalent cost cannot be estimated")
    if any(not math.isfinite(v) or v < 0 for v in measured):
        raise ValueError("invalid time measurement")
    billed_ms = max(*measured, pricing.min_billable_ms)
    mem_wall_ms = max(wall_ms if wall_ms is not None else billed_ms, pricing.min_billable_ms)
    if peak_memory_bytes is not None and peak_memory_bytes > 0:
        mem_bytes, source = peak_memory_bytes, "MEASURED_PEAK"
    else:
        mem_bytes, source = pricing.assumed_memory_bytes, "ASSUMED_DEFAULT"
    memory_gb = mem_bytes / 2**30
    vcpu_hours = billed_ms / 3_600_000.0
    gb_hours = memory_gb * mem_wall_ms / 3_600_000.0
    cost = vcpu_hours * pricing.usd_per_vcpu_hour + gb_hours * pricing.usd_per_gb_hour
    if not cost > 0:  # defensive: positive prices and billable floor make this impossible
        raise ValueError("equivalent cost must be > 0")
    return InfraCostEstimate(
        cost_usd_estimated=cost,
        billed_ms=billed_ms,
        vcpu_hours=vcpu_hours,
        gb_hours=gb_hours,
        memory_gb=memory_gb,
        memory_source=source,  # type: ignore[arg-type]
        pricing_status=pricing.status,
        basis=pricing.basis,
    )


def p_equivalent_from_usage(
    usage: UsageRecord, pricing: InfraPricing = DEFAULT_INFRA_PRICING
) -> InfraCostEstimate | None:
    """Estimate for one P usage record; ``None`` when it carries no time measurement."""
    if usage.cpu_ms is None and usage.wall_ms is None:
        return None
    return p_equivalent_infra_cost(
        cpu_ms=usage.cpu_ms,
        wall_ms=usage.wall_ms,
        peak_memory_bytes=usage.peak_memory_bytes,
        pricing=pricing,
    )


# --------------------------------------------------------------------------------------------
# Concurrency measurement
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CallTiming:
    adapter: str
    label: str
    start_offset_ms: float
    latency_ms: float
    ok: bool


@dataclass(frozen=True, slots=True)
class BatchTiming:
    label: str
    start_offset_ms: float
    wall_ms: float
    process_cpu_ms: float
    """Process-wide CPU time during the batch (includes any overlapping work)."""


class ConcurrencyRecorder:
    """Per-call latency, per-adapter time, batch wall time and process CPU (contention)."""

    def __init__(
        self,
        *,
        wall_clock: Callable[[], float] = time.perf_counter,
        cpu_clock: Callable[[], float] = time.process_time,
    ) -> None:
        self._wall = wall_clock
        self._cpu = cpu_clock
        self._origin = wall_clock()
        self._lock = threading.Lock()
        self._calls: list[CallTiming] = []
        self._batches: list[BatchTiming] = []

    def _offset_ms(self, t: float) -> float:
        return (t - self._origin) * 1000.0

    def record_call(
        self, adapter: str, start: float, end: float, *, label: str = "", ok: bool = True
    ) -> None:
        timing = CallTiming(adapter, label, self._offset_ms(start), (end - start) * 1000.0, ok)
        with self._lock:
            self._calls.append(timing)

    @contextmanager
    def call(self, adapter: str, label: str = "") -> Iterator[None]:
        start = self._wall()
        ok = False
        try:
            yield
            ok = True
        finally:
            self.record_call(adapter, start, self._wall(), label=label, ok=ok)

    @contextmanager
    def batch(self, label: str = "batch") -> Iterator[None]:
        w0, c0 = self._wall(), self._cpu()
        try:
            yield
        finally:
            w1, c1 = self._wall(), self._cpu()
            with self._lock:
                self._batches.append(
                    BatchTiming(label, self._offset_ms(w0), (w1 - w0) * 1000.0, (c1 - c0) * 1000.0)
                )

    def report(self) -> dict[str, Any]:
        with self._lock:
            calls = list(self._calls)
            batches = list(self._batches)
        per: dict[str, dict[str, float]] = {}
        for c in calls:
            a = per.setdefault(c.adapter, {"n": 0, "n_failed": 0, "total_ms": 0.0, "max_ms": 0.0})
            a["n"] += 1
            a["n_failed"] += 0 if c.ok else 1
            a["total_ms"] += c.latency_ms
            a["max_ms"] = max(a["max_ms"], c.latency_ms)
        for a in per.values():
            a["mean_ms"] = a["total_ms"] / a["n"] if a["n"] else 0.0
        batch_rows = []
        for b in batches:
            inside = [
                c
                for c in calls
                if c.start_offset_ms >= b.start_offset_ms
                and c.start_offset_ms + c.latency_ms <= b.start_offset_ms + b.wall_ms + 1e-6
            ]
            summed = sum(c.latency_ms for c in inside)
            batch_rows.append(
                {
                    **plain(b),
                    "n_calls": len(inside),
                    "sum_call_latency_ms": summed,
                    "overlap_factor": summed / b.wall_ms if b.wall_ms > 0 else None,
                    "cpu_per_wall": b.process_cpu_ms / b.wall_ms if b.wall_ms > 0 else None,
                }
            )
        return {
            "kind": "MEASURED_WALL_CLOCK",
            "cpu_count": os.cpu_count(),
            "n_calls": len(calls),
            "per_adapter": dict(sorted(per.items())),
            "batches": batch_rows,
            "calls": [plain(c) for c in calls],
        }

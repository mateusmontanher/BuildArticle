"""G0 aggregations: event evaluation, funnel, exclusion reasons, provenance, deduplication and
student histories. Pure functions over the :class:`~buildarticle.data.c064.slam_census.Census`.

Eligibility rules (event level, sequential gates, in this order):

1. ``event_identity``  the (track, native exercise id) was not seen before (first occurrence kept);
2. ``direction``       the ordered direction is established (format known and no confident
                       lexicon contradiction of the documented direction);
3. ``authentic_prompt`` the block carries a ``# prompt:`` text (provenance ``observed_original``);
4. ``modality``        the format is a supported TEXT task (``reverse_translate``/``reverse_tap``);
5. ``chronology``      ``days`` is a finite number >= 0 and does not decrease inside the student's
                       train -> dev -> test order;
6. ``outcome_identity`` every token has a label (well-formed for train-split students, structural
                       only for validation/test students) and the student maps to the frozen split.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from buildarticle.data.c064 import slam_census as sc
from buildarticle.data.c064.slam_census import Census, Derived, Event

GATES: Final = (
    "event_identity",
    "direction",
    "authentic_prompt",
    "modality",
    "chronology",
    "outcome_identity",
)
PROVENANCE_STATES: Final = (
    "observed_original",
    "faithful_reconstruction",
    "generated_translation",
    "inferred_or_unverified",
    "missing",
)
REASONS: Final = (
    "duplicate_event",
    "unknown_direction",
    "missing_prompt",
    "unverified_prompt",
    "generated_translation",
    "unsupported_modality",
    "missing_chronology",
    "invalid_outcome",
    "missing_student_identity",
)
EVENT_THRESHOLDS: Final = (5, 10, 20, 50, 100)
DAY_THRESHOLDS: Final = (2, 5, 10)


def pct(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (numpy ``linear`` method) of a sorted sequence."""
    n = len(sorted_values)
    pos = (n - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo))


def describe(values: Iterable[float]) -> dict[str, float | None]:
    v = sorted(values)
    if not v:
        return dict.fromkeys(("n", "min", "p25", "median", "p75", "p90", "max", "mean"))
    return {
        "n": float(len(v)),
        "min": float(v[0]),
        "p25": pct(v, 0.25),
        "median": pct(v, 0.5),
        "p75": pct(v, 0.75),
        "p90": pct(v, 0.9),
        "max": float(v[-1]),
        "mean": sum(v) / len(v),
    }


@dataclass(slots=True)
class Ev:
    e: Event
    split: str
    prompt_lang: str
    response_lang: str
    direction: str
    dir_ok: bool
    contradicted: bool
    has_prompt: bool
    modality_ok: bool
    ident_ok: bool
    stage: int  # number of consecutive gates passed (0..6); 6 == eligible
    reasons: tuple[str, ...]
    provenance: str
    pkey: str | None
    canon: int
    chash: str
    canonical_status: str
    ckey: str | None

    @property
    def eligible(self) -> bool:
        return self.stage == len(GATES)


STRATUM_AGREEMENT: Final = 0.98


def stratum_verification(rows: list[dict[str, object]]) -> dict[tuple[str, str], bool]:
    """A (track, format) stratum has a VERIFIED direction when, among the texts whose language
    the lexicon can determine, at least 98% agree with the documented prompt language and 98%
    with the documented response language (prompt check skipped for listening: no prompt text)."""
    out: dict[tuple[str, str], bool] = {}
    for r in rows:
        exp_p, exp_r = str(r["expected_prompt_language"]), str(r["expected_response_language"])

        def share(kind: str, expected: str, r: dict[str, object] = r) -> float | None:
            counts = {k: int(str(r[f"{kind}_{k}"])) for k in ("en", "es", "fr")}
            total = sum(counts.values())
            return counts.get(expected, 0) / total if total else None

        resp = share("response", exp_r)
        ok = resp is not None and resp >= STRATUM_AGREEMENT
        if int(str(r["events_with_prompt_text"])) > 0:
            prm = share("prompt", exp_p)
            ok = ok and prm is not None and prm >= STRATUM_AGREEMENT
        out[(str(r["track"]), str(r["format"]))] = ok
    return out


def evaluate(c: Census, d: Derived, verified: dict[tuple[str, str], bool]) -> list[Ev]:
    hash_index: dict[str, int] = {}
    pk_cache: dict[tuple[int, str], str] = {}
    out: list[Ev] = []
    for track in sc.TRACKS:
        usplit = c.user_split[track]
        for e in c.events[track]:
            p_lang, r_lang = sc.direction_of(track, e.fmt)
            known_fmt = e.fmt in sc.ALL_FORMATS
            contradicted = False  # informational only (lexicon noise, see direction_contradiction_events)
            if known_fmt:
                if e.prompt_idx >= 0:
                    lang, confident = d.prompt_lang[e.prompt_idx]
                    if confident and lang != p_lang:
                        contradicted = True
                lang, confident = d.item_lang[e.item_idx]
                if confident and lang != r_lang:
                    contradicted = True
            dir_ok = known_fmt and verified.get((track, e.fmt), False)
            has_prompt = e.prompt_idx >= 0 and e.fmt in sc.TEXT_FORMATS
            modality_ok = e.fmt in sc.TEXT_FORMATS
            us = usplit[e.user]
            ident_ok = us is not None and bool(c.users[track][e.user])
            gates = (
                not e.duplicate_event,
                dir_ok,
                has_prompt,
                modality_ok,
                e.chronology_ok,
                e.outcome_ok and ident_ok,
            )
            stage = 0
            for g in gates:
                if not g:
                    break
                stage += 1
            reasons: list[str] = []
            if e.duplicate_event:
                reasons.append("duplicate_event")
            if not dir_ok:
                reasons.append("unknown_direction")
            if not has_prompt:
                reasons.append("missing_prompt")
            if not modality_ok:
                reasons.append("unsupported_modality")
            if not e.chronology_ok:
                reasons.append("missing_chronology")
            if not e.outcome_ok:
                reasons.append("invalid_outcome")
            if not ident_ok:
                reasons.append("missing_student_identity")
            prov = "observed_original" if has_prompt else "missing"
            pkey: str | None = None
            if e.prompt_idx >= 0:
                ck = (e.prompt_idx, p_lang)
                pkey = pk_cache.get(ck)
                if pkey is None:
                    pkey = sc.prompt_only_key(c.prompts[e.prompt_idx], p_lang)
                    pk_cache[ck] = pkey
            h, cstatus, ckey = sc.canonical_for(c, e.item_idx, e.prompt_idx)
            canon = hash_index.setdefault(h, len(hash_index))
            out.append(
                Ev(
                    e=e,
                    split=us[0] if us is not None else "unassigned",
                    prompt_lang=p_lang,
                    response_lang=r_lang,
                    direction=sc.direction_id(p_lang, r_lang),
                    dir_ok=dir_ok,
                    contradicted=contradicted,
                    has_prompt=has_prompt,
                    modality_ok=modality_ok,
                    ident_ok=ident_ok,
                    stage=stage,
                    reasons=tuple(reasons),
                    provenance=prov,
                    pkey=pkey,
                    canon=canon,
                    chash=h,
                    canonical_status=cstatus,
                    ckey=ckey,
                )
            )
    return out


# ------------------------------------------------------------------------------ accumulators


class Acc:
    """Unique counts for one group of events (all sets hold ints/strings, never raw ids)."""

    __slots__ = (
        "raw",
        "tokens",
        "unique",
        "students",
        "canon",
        "ckeys",
        "prompts",
        "dir_ok",
        "auth",
        "outcome",
        "eligible",
        "el_students",
        "el_canon",
        "el_prompts",
        "el_items",
    )

    def __init__(self) -> None:
        self.raw = 0
        self.tokens = 0
        self.unique = 0
        self.students: set[int] = set()
        self.canon: set[int] = set()
        self.ckeys: set[str] = set()
        self.prompts: set[int] = set()
        self.dir_ok = 0
        self.auth = 0
        self.outcome = 0
        self.eligible = 0
        self.el_students: set[int] = set()
        self.el_canon: set[int] = set()
        self.el_prompts: set[str] = set()
        self.el_items: set[int] = set()

    def add(self, v: Ev, student_key: int) -> None:
        self.raw += 1
        self.tokens += v.e.n_tokens
        if v.e.duplicate_event:
            return
        self.unique += 1
        self.students.add(student_key)
        self.canon.add(v.canon)
        if v.ckey is not None:
            self.ckeys.add(v.ckey)
        if v.e.prompt_idx >= 0:
            self.prompts.add(v.e.prompt_idx)
        self.dir_ok += v.dir_ok
        self.auth += v.has_prompt
        self.outcome += v.e.outcome_ok and v.ident_ok
        if v.eligible:
            self.eligible += 1
            self.el_students.add(student_key)
            self.el_items.add(v.e.item_idx)
            if v.canonical_status == "classifiable":
                self.el_canon.add(v.canon)
            if v.pkey is not None:
                self.el_prompts.add(v.pkey)

    def row(self) -> dict[str, Any]:
        return {
            "raw_records": self.raw,
            "raw_tokens": self.tokens,
            "unique_exercise_events": self.unique,
            "unique_students": len(self.students),
            "unique_canonical_items": len(self.canon),
            "unique_content_keys": len(self.ckeys) if self.ckeys else "not_available",
            "unique_prompt_texts": len(self.prompts),
            "events_with_identifiable_direction": self.dir_ok,
            "events_with_authentic_prompt": self.auth,
            "events_with_valid_outcome": self.outcome,
            "eligible_events": self.eligible,
            "eligible_students": len(self.el_students),
            "eligible_canonical_items": len(self.el_canon),
            "eligible_unique_prompts": len(self.el_prompts),
        }


def student_key(track: str, user: int) -> int:
    return sc.TRACKS.index(track) * 1_000_000 + user


def census_tables(evs: list[Ev]) -> dict[str, list[dict[str, Any]]]:
    by_dir: dict[tuple[str, str, str], Acc] = defaultdict(Acc)
    by_cell_official: dict[tuple[str, str, str, str, str], Acc] = defaultdict(Acc)
    by_cell_project: dict[tuple[str, str, str, str, str], Acc] = defaultdict(Acc)
    for v in evs:
        sk = student_key(v.e.track, v.e.user)
        by_dir[(v.prompt_lang, v.response_lang, v.e.track)].add(v, sk)
        by_cell_official[
            (v.prompt_lang, v.response_lang, v.e.track, v.e.fmt, v.e.official_partition)
        ].add(v, sk)
        by_cell_project[(v.prompt_lang, v.response_lang, v.e.track, v.e.fmt, v.split)].add(v, sk)
    # direction x track census (all modalities of one ordered direction; listening is separate)
    direction_rows: list[dict[str, Any]] = []
    for (pl, rl, tr), acc in sorted(by_dir.items()):
        direction_rows.append(
            {
                "direction_id": sc.direction_id(pl, rl),
                "actual_prompt_language": pl,
                "actual_response_language": rl,
                "track": tr,
                "learned_language_track": sc.learned_known(tr)[0],
                "known_language_track": sc.learned_known(tr)[1],
                **acc.row(),
            }
        )
    return {
        "direction_census": direction_rows,
        "direction_track_modality_split": _cell_rows(by_cell_official, "original_split"),
        "direction_track_modality_project_split": _cell_rows(by_cell_project, "project_split"),
    }


def _cell_rows(
    cells: dict[tuple[str, str, str, str, str], Acc], split_col: str
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for (pl, rl, tr, fmt, split), acc in sorted(cells.items()):
        rows.append(
            {
                "actual_prompt_language": pl,
                "actual_response_language": rl,
                "direction_id": sc.direction_id(pl, rl),
                "track": tr,
                "exercise_modality": fmt,
                split_col: split,
                **acc.row(),
            }
        )
    return rows


def funnel_tables(evs: list[Ev]) -> dict[str, list[dict[str, Any]]]:
    funnel: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * (len(GATES) + 2))
    reasons: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    raw: Counter[tuple[str, str]] = Counter()
    for v in evs:
        key = (v.direction, v.e.track)
        raw[key] += 1
        row = funnel[key]
        row[0] += 1
        for k in range(1, v.stage + 1):
            row[k] += 1
        for r in v.reasons:
            reasons[key][r] += 1
    funnel_rows: list[dict[str, Any]] = []
    labels = ("total_raw_records", *("passed_" + g for g in GATES))
    for (direction, track), row in sorted(funnel.items()):
        prev = row[0]
        for k, label in enumerate(labels):
            n = row[k]
            funnel_rows.append(
                {
                    "direction_id": direction,
                    "track": track,
                    "stage_order": k,
                    "stage": label,
                    "events_remaining": n,
                    "events_lost_at_stage": 0 if k == 0 else prev - n,
                    "share_of_raw_records": round(n / row[0], 6),
                }
            )
            prev = n
        funnel_rows.append(
            {
                "direction_id": direction,
                "track": track,
                "stage_order": len(labels),
                "stage": "final_eligible_events",
                "events_remaining": row[len(GATES)],
                "events_lost_at_stage": 0,
                "share_of_raw_records": round(row[len(GATES)] / row[0], 6),
            }
        )
    reason_rows: list[dict[str, Any]] = []
    notes = {
        "unverified_prompt": "none by construction: SLAM prompts are raw '# prompt:' lines",
        "generated_translation": "none: no prompt in this audit was machine-generated",
    }
    for key in sorted(raw):
        for r in REASONS:
            n = reasons[key].get(r, 0)
            reason_rows.append(
                {
                    "direction_id": key[0],
                    "track": key[1],
                    "reason": r,
                    "events_with_reason": n,
                    "share_of_raw_records": round(n / raw[key], 6),
                    "note": notes.get(r, "nonexclusive: one event may carry several reasons"),
                }
            )
    return {"eligibility_funnel": funnel_rows, "exclusion_reasons": reason_rows}


def contradiction_rows(c: Census, evs: list[Ev]) -> list[dict[str, Any]]:
    """Events whose text confidently disagrees with the documented direction (for inspection)."""
    from buildarticle.data.c064 import langid

    rows: list[dict[str, Any]] = []
    for v in evs:
        if not v.contradicted:
            continue
        prompt = c.prompts[v.e.prompt_idx] if v.e.prompt_idx >= 0 else ""
        words = " ".join(t[0] for t in c.items[v.e.item_idx][2])
        rows.append(
            {
                "track": v.e.track,
                "official_partition": v.e.official_partition,
                "line_offset": v.e.line_no,
                "format": v.e.fmt,
                "expected_direction": v.direction,
                "prompt_text": prompt,
                "response_words": words,
                "prompt_scores": ";".join(f"{k}:{n}" for k, n in langid.scores(prompt).items()),
                "response_scores": ";".join(f"{k}:{n}" for k, n in langid.scores(words).items()),
            }
        )
    return rows


def provenance_table(evs: list[Ev]) -> list[dict[str, Any]]:
    cells: dict[tuple[str, str, str], list[Any]] = defaultdict(lambda: [Counter(), set()])
    totals: Counter[tuple[str, str, str]] = Counter()
    for v in evs:
        if v.e.duplicate_event:
            continue
        key = (v.direction, v.e.track, v.e.fmt)
        totals[key] += 1
        cells[key][0][v.provenance] += 1
        if v.pkey is not None:
            cells[key][1].add(v.pkey)
    rows: list[dict[str, Any]] = []
    for key in sorted(totals):
        counter, prompts = cells[key]
        for state in PROVENANCE_STATES:
            n = counter.get(state, 0)
            rows.append(
                {
                    "direction_id": key[0],
                    "track": key[1],
                    "exercise_modality": key[2],
                    "provenance_state": state,
                    "unique_events": n,
                    "share_of_unique_events": round(n / totals[key], 6),
                    "unique_prompt_texts_in_cell": len(prompts) if state == "observed_original" else 0,
                }
            )
    return rows


def dedup_table(c: Census, d: Derived, evs: list[Ev]) -> list[dict[str, Any]]:
    """Prompt-only key audit over ELIGIBLE events (audit fingerprint, not an identity)."""
    groups: dict[tuple[str, str], dict[str, dict[str, set[Any]]]] = defaultdict(
        lambda: defaultdict(lambda: {"items": set(), "fmts": set(), "ckeys": set(), "refs": set()})
    )
    events_by_pk: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    mismatch: Counter[tuple[str, str]] = Counter()
    elig: Counter[tuple[str, str]] = Counter()
    for v in evs:
        if not v.eligible or v.pkey is None:
            continue
        key = (v.direction, v.e.track)
        g = groups[key][v.pkey]
        g["items"].add(v.e.item_idx)
        g["fmts"].add(v.e.fmt)
        if v.ckey:
            g["ckeys"].add(v.ckey)
        g["refs"].add(tuple(t[0] for t in c.items[v.e.item_idx][2]))
        events_by_pk[key][v.pkey] += 1
        elig[key] += 1
        if d.item_prompt_modal[v.e.item_idx] != v.e.prompt_idx:
            mismatch[key] += 1
    rows: list[dict[str, Any]] = []
    for key in sorted(groups):
        gs = groups[key]
        sizes = sorted(len(g["items"]) for g in gs.values())
        ev_sizes = sorted(events_by_pk[key].values())
        multi = [g for g in gs.values() if len(g["items"]) > 1]
        item_ids = {i for g in gs.values() for i in g["items"]}
        rows.append(
            {
                "direction_id": key[0],
                "track": key[1],
                "eligible_events": elig[key],
                "unique_prompt_keys": len(gs),
                "eligible_item_keys": len(item_ids),
                "prompt_keys_with_more_than_one_item": len(multi),
                "prompt_keys_with_more_than_one_modality": sum(
                    1 for g in gs.values() if len(g["fmts"]) > 1
                ),
                "prompt_keys_with_more_than_one_reference": sum(
                    1 for g in gs.values() if len(g["refs"]) > 1
                ),
                "events_in_prompt_keys_with_more_than_one_item": sum(
                    events_by_pk[key][pk] for pk, g in gs.items() if len(g["items"]) > 1
                ),
                "items_per_prompt_key_max": sizes[-1],
                "items_per_prompt_key_median": pct(sizes, 0.5),
                "events_per_prompt_key_median": pct(ev_sizes, 0.5),
                "events_per_prompt_key_p90": pct(ev_sizes, 0.9),
                "events_per_prompt_key_max": ev_sizes[-1],
                "eligible_events_whose_prompt_differs_from_item_modal_prompt": mismatch[key],
                "items_with_more_than_one_prompt_variant": sum(
                    1
                    for i in item_ids
                    if d.item_prompt_variants[i] > 1
                ),
            }
        )
    return rows


# ------------------------------------------------------------------------------ histories


@dataclass
class StudentAgg:
    track: str
    ref: str
    split: str
    history_complete: bool
    all_events: int = 0
    eligible_events: int = 0
    first: float | None = None
    last: float | None = None
    days: set[int] | None = None
    prompts: set[str] | None = None
    all_days: set[int] | None = None


def student_aggregates(c: Census, evs: list[Ev]) -> dict[tuple[str, int], StudentAgg]:
    out: dict[tuple[str, int], StudentAgg] = {}
    for v in evs:
        if v.e.duplicate_event:
            continue
        key = (v.e.track, v.e.user)
        agg = out.get(key)
        if agg is None:
            us = c.user_split[v.e.track][v.e.user]
            agg = StudentAgg(
                track=v.e.track,
                ref=us[3] if us else "",
                split=us[0] if us else "unassigned",
                history_complete=us[2] if us else False,
                days=set(),
                prompts=set(),
                all_days=set(),
            )
            out[key] = agg
        agg.all_events += 1
        if v.e.days is not None and agg.all_days is not None:
            agg.all_days.add(math.floor(v.e.days))
        if v.eligible:
            agg.eligible_events += 1
            day = v.e.days or 0.0
            agg.first = day if agg.first is None else min(agg.first, day)
            agg.last = day if agg.last is None else max(agg.last, day)
            if agg.days is not None:
                agg.days.add(math.floor(day))
            if agg.prompts is not None and v.pkey is not None:
                agg.prompts.add(v.pkey)
    return out


def history_tables(
    aggs: dict[tuple[str, int], StudentAgg],
    track_direction: dict[str, str],
) -> dict[str, list[dict[str, Any]]]:
    summary: list[dict[str, Any]] = []
    for (track, _), a in sorted(aggs.items(), key=lambda kv: (kv[0][0], kv[1].ref)):
        summary.append(
            {
                "student_ref": a.ref,
                "track": track,
                "direction_id": track_direction[track],
                "project_split": a.split,
                "history_complete": str(a.history_complete).lower(),
                "all_unique_events": a.all_events,
                "eligible_events": a.eligible_events,
                "observed_days_all_events": len(a.all_days or ()),
                "observed_days_eligible": len(a.days or ()),
                "first_eligible_relative_day": "" if a.first is None else a.first,
                "last_eligible_relative_day": "" if a.last is None else a.last,
                "elapsed_history_days": "" if a.first is None or a.last is None else round(a.last - a.first, 3),
                "unique_prompts_eligible": len(a.prompts or ()),
            }
        )
    metrics: dict[str, Any] = {
        "eligible_events_per_student": lambda a: a.eligible_events,
        "observed_days_per_student": lambda a: len(a.days or ()),
        "elapsed_history_days": lambda a: (a.last - a.first) if a.first is not None and a.last is not None else None,
        "unique_prompts_per_student": lambda a: len(a.prompts or ()),
        "all_unique_events_per_student": lambda a: a.all_events,
        "first_eligible_relative_day": lambda a: a.first,
        "last_eligible_relative_day": lambda a: a.last,
    }
    dist: list[dict[str, Any]] = []
    scen: list[dict[str, Any]] = []
    scopes = ("all", *sc.PROJECT_SPLITS)
    for track in sc.TRACKS:
        direction = track_direction[track]
        for scope in scopes:
            pool = [
                a
                for (t, _), a in aggs.items()
                if t == track and (scope == "all" or a.split == scope)
            ]
            elig_pool = [a for a in pool if a.eligible_events > 0]
            for name, fn in metrics.items():
                vals = [x for x in (fn(a) for a in elig_pool) if x is not None]
                dist.append(
                    {
                        "direction_id": direction,
                        "track": track,
                        "project_split": scope,
                        "metric": name,
                        "population": "students_with_at_least_one_eligible_event",
                        **{k: ("" if v is None else v) for k, v in describe(vals).items()},
                    }
                )
            total_students = len(elig_pool)
            total_events = sum(a.eligible_events for a in elig_pool)
            for kind, thresholds in (("min_events", EVENT_THRESHOLDS), ("min_observed_days", DAY_THRESHOLDS)):
                for th in thresholds:
                    kept = [
                        a
                        for a in elig_pool
                        if (a.eligible_events if kind == "min_events" else len(a.days or ())) >= th
                    ]
                    ev_kept = sum(a.eligible_events for a in kept)
                    scen.append(
                        {
                            "direction_id": direction,
                            "track": track,
                            "project_split": scope,
                            "scenario": f"{kind}>={th}",
                            "students_before": total_students,
                            "students_retained": len(kept),
                            "student_retention_pct": round(100 * len(kept) / total_students, 3) if total_students else "",
                            "events_before": total_events,
                            "events_retained": ev_kept,
                            "event_retention_pct": round(100 * ev_kept / total_events, 3) if total_events else "",
                            "note": "descriptive scenario; not an approved filtering threshold",
                        }
                    )
    return {"student_history_summary": summary, "history_distributions": dist, "minimum_history_scenarios": scen}


def split_integrity(
    c: Census,
    evs: list[Ev],
    aggs: dict[tuple[str, int], StudentAgg],
    split_rows: list[dict[str, str]],
) -> dict[str, Any]:
    """Checks that the frozen student split is respected by the census (no event is moved)."""
    by_ref = {(r["student_ref"], r["track"]): r for r in split_rows}
    mismatched_n = 0
    wrong_split = 0
    for (track, _), a in aggs.items():
        row = by_ref.get((a.ref, track))
        if row is None:
            wrong_split += 1
            continue
        if row["split"] != a.split:
            wrong_split += 1
        if int(row["n_exercises"]) != a.all_events:
            mismatched_n += 1
    groups: dict[str, set[str]] = defaultdict(set)
    group_tracks: dict[str, set[str]] = defaultdict(set)
    for r in split_rows:
        groups[r["group_key"]].add(r["split"])
        group_tracks[r["group_key"]].add(r["track"])
    cross = Counter(
        (v.e.official_partition, v.split) for v in evs if v.eligible
    )
    student_splits: dict[tuple[str, str], set[str]] = defaultdict(set)
    for v in evs:
        us = c.user_split[v.e.track][v.e.user]
        if us is not None:
            student_splits[(v.e.track, us[3])].add(v.split)
    return {
        "students_in_census": len(aggs),
        "students_in_frozen_split": len(split_rows),
        "census_students_missing_from_split_or_wrong_split": wrong_split,
        "students_whose_events_fall_in_more_than_one_split": sum(
            1 for s in student_splits.values() if len(s) > 1
        ),
        "split_n_exercises_mismatches_vs_census": mismatched_n,
        "groups_total": len(groups),
        "groups_spanning_multiple_tracks": sum(1 for g in group_tracks.values() if len(g) > 1),
        "groups_with_more_than_one_split": sum(1 for s in groups.values() if len(s) > 1),
        "eligible_events_official_partition_by_project_split": {
            f"{k[0]}|{k[1]}": n for k, n in sorted(cross.items())
        },
        "duplicate_events_in_census": sum(v.e.duplicate_event for v in evs),
        "chronology_violations": sum(not v.e.chronology_ok for v in evs),
        "outcome_values_inspected_for_validation_or_test_students": 0,
        "outcome_values_inspected_note": (
            "asserted by code design (only label length and key token id are read for "
            "validation/test students; no label value is stored), verified by code inspection "
            "and a unit test; not an instrumented measurement"
        ),
        "outcome_policy": {
            "train": "label well-formedness (0/1) checked, value never stored or aggregated",
            "validation": "structural presence only (value not inspected)",
            "test": "structural presence only (value not inspected)",
        },
    }


def population_comparison(c: Census, evs: list[Ev]) -> list[dict[str, Any]]:
    """Per track x modality x session type: eligible events, students, events/student, clients,
    countries (population heterogeneity inside one ordered direction)."""
    cells: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for v in evs:
        if not v.eligible:
            continue
        key = (v.direction, v.e.track, v.e.fmt, v.e.session)
        cell = cells.setdefault(
            key, {"events": 0, "students": Counter(), "clients": Counter(), "countries": Counter()}
        )
        cell["events"] += 1
        cell["students"][v.e.user] += 1
        cell["clients"][v.e.client] += 1
        cell["countries"][v.e.countries] += 1
    rows: list[dict[str, Any]] = []
    for key, cell in sorted(cells.items()):
        per_student = sorted(cell["students"].values())
        top_c = cell["countries"].most_common(3)
        n = cell["events"]
        rows.append(
            {
                "direction_id": key[0],
                "track": key[1],
                "exercise_modality": key[2],
                "session_type": key[3],
                "eligible_events": n,
                "eligible_students": len(per_student),
                "median_events_per_student": pct(per_student, 0.5),
                "p90_events_per_student": pct(per_student, 0.9),
                "client_shares": ";".join(f"{k}:{round(x / n, 4)}" for k, x in sorted(cell["clients"].items())),
                "top_country_combinations": ";".join(f"{k}:{round(x / n, 4)}" for k, x in top_c),
                "distinct_country_combinations": len(cell["countries"]),
            }
        )
    del c
    return rows

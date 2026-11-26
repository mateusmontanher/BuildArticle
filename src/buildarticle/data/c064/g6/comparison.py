"""Aggregate-only matched S0/S1 replay over a restricted, materialized training store.

Never serialize individual observations or student identifiers. Bootstrap resamples
students, preserving within-student dependence. Caller must verify store provenance.
"""

import hashlib
import json
import math
import os
import random
import time
import unicodedata
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.ranking import Event, History, Token, scores
from buildarticle.data.c064.g6.source import load_membership


def peak_process_memory_bytes() -> int | None:
    """OS-reported process high-water mark; includes other allocations in the process."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "peak_working_set",
                    "working_set",
                    "peak_paged",
                    "paged",
                    "peak_nonpaged",
                    "nonpaged",
                    "pagefile",
                    "peak_pagefile",
                )
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        if psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            return int(counters.peak_working_set)
    return None


def compare(
    store: Path, *, expected_fingerprint: str, seed: int = 6201, bootstrap: int = 1000
) -> dict[str, Any]:
    started = time.perf_counter()
    if not store.is_file():
        raise FileNotFoundError("restricted training store is not materialized")
    if bootstrap < 1:
        raise ValueError("bootstrap must be positive")
    histories = (History("S0"), History("S1"))
    per_student: dict[str, list[list[float]]] = defaultdict(lambda: [[0.0] * 5, [0.0] * 5])
    support: list[list[int]] = [[], []]
    surface_pos: dict[str, set[str | None]] = defaultdict(set)
    student_keys: list[dict[str, set[tuple[str, str | None]]]] = [
        defaultdict(set),
        defaultdict(set),
    ]
    calibration: list[dict[int, list[float]]] = [
        defaultdict(lambda: [0.0] * 3),
        defaultdict(lambda: [0.0] * 3),
    ]
    # count, Brier sum, log-loss sum; all classifications use matched observations.
    strata: dict[str, list[list[float]]] = defaultdict(lambda: [[0.0] * 3, [0.0] * 3])
    membership = load_membership()
    seen: set[str] = set()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(store) as conn:
        meta = dict(conn.execute("SELECT key, value FROM metadata"))
        if meta.get("schema") != "c064-g6-training-token-store-v1":
            raise ValueError("unexpected restricted store schema")
        digest = hashlib.sha256()
        for row in conn.execute(
            "SELECT event_id, student_ref, provider, replay_order, payload "
            "FROM events ORDER BY rowid"
        ):
            canonical = json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            digest.update(canonical.encode("utf-8"))
            for token in json.loads(row[4])["tokens"]:
                surface_pos[unicodedata.normalize("NFC", token["surface"])].add(
                    token["pos"] or None
                )
        if (
            digest.hexdigest() != expected_fingerprint
            or meta.get("content_sha256") != expected_fingerprint
        ):
            raise ValueError("store content fingerprint mismatch")
        metadata_rows = conn.execute(
            "SELECT event_id, student_ref, provider, replay_order FROM events"
        )
        for event_id, ref, provider, event_order in metadata_rows:
            if (
                event_id in seen
                or membership.students.get(event_id) != ref
                or membership.provider.get(event_id) != provider
                or membership.replay_order.get(event_id) != event_order
            ):
                raise ValueError("store membership mismatch")
            seen.add(event_id)
        if seen != membership.students.keys():
            raise ValueError("store membership incomplete")
        seen.clear()
        rows = conn.execute(
            "SELECT student_ref, replay_order, payload, json_extract(payload, '$.header.days'), event_id, provider FROM events "
            "ORDER BY student_ref, replay_order, event_id"
        )
        last_day: dict[str, float] = {}

        def day_key(row: Any) -> tuple[str, float]:
            day = float(row[3])
            if not math.isfinite(day) or day < 0:
                raise ValueError("invalid event timestamp")
            return row[0], day

        for (student, day), group in groupby(rows, key=day_key):
            if student in last_day and day <= last_day[student]:
                raise ValueError("event timestamps not chronological")
            last_day[student] = day
            events = []
            grouped = list(group)
            order = grouped[0][1]
            for ref, event_order, payload, _, event_id, provider in grouped:
                if (
                    event_id in seen
                    or membership.students.get(event_id) != ref
                    or membership.provider.get(event_id) != provider
                    or membership.replay_order.get(event_id) != event_order
                ):
                    raise ValueError("store membership mismatch")
                seen.add(event_id)
                data = json.loads(payload)
                if data.get("event_id") != event_id or data.get("student_ref") != ref:
                    raise ValueError("store payload identity mismatch")
                events.append(
                    Event(
                        student,
                        order,
                        tuple(
                            Token(t["surface"], t["pos"] or None, t["outcome"])
                            for t in data["tokens"]
                        ),
                    )
                )
            batch = tuple(events)
            estimates = [history.evaluate_batch(batch) for history in histories]
            for event, estimates0, estimates1 in zip(batch, *estimates, strict=True):
                for token, e0, e1 in zip(event.tokens, estimates0, estimates1, strict=True):
                    surface = unicodedata.normalize("NFC", token.surface)
                    student_keys[0][student].add((surface, None))
                    student_keys[1][student].add((surface, token.pos))
                    labels = ["multiple_pos" if len(surface_pos[surface]) > 1 else "single_pos"]
                    labels += [
                        "different_predictions"
                        if e0.probability != e1.probability
                        else "same_predictions"
                    ]
                    for arm, estimate in enumerate((e0, e1)):
                        n = estimate.correct + estimate.incorrect
                        bucket = (
                            "0"
                            if n == 0
                            else "1-2"
                            if n < 3
                            else "3-4"
                            if n < 5
                            else "5-9"
                            if n < 10
                            else "10-19"
                            if n < 20
                            else "20+"
                        )
                        brier, loss = scores(estimate.probability, token.error)
                        for label in (*labels, "support_" + bucket):
                            row = strata[label][arm]
                            row[0] += 1
                            row[1] += brier
                            row[2] += loss
                        bin_id = min(int(estimate.probability * 10), 9)
                        cell = calibration[arm][bin_id]
                        cell[0] += 1
                        cell[1] += estimate.probability
                        cell[2] += 1 - token.error
            for arm in range(2):
                stats = per_student[student][arm]
                for event, event_estimates in zip(batch, estimates[arm], strict=True):
                    for token, estimate in zip(event.tokens, event_estimates, strict=True):
                        brier, loss = scores(estimate.probability, token.error)
                        n = estimate.correct + estimate.incorrect
                        support[arm].append(n)
                        stats[0] += 1
                        stats[1] += brier
                        stats[2] += loss
                        stats[3] += int(n == 0)
                        stats[4] += int((estimate.probability >= 0.5) == (token.error == 0))
    if seen != membership.students.keys():
        raise ValueError("store membership incomplete")
    if not per_student:
        raise ValueError("empty training store")
    result: dict[str, Any] = {
        "seed": seed,
        "bootstrap_replicates": bootstrap,
        "students": len(per_student),
        "arms": {},
    }
    for arm, name in enumerate(("S0", "S1")):
        rows2 = [x[arm] for x in per_student.values()]
        total = sum(x[0] for x in rows2)
        ordered = sorted(support[arm])
        result["arms"][name] = {
            "observations": int(total),
            "brier_micro": sum(x[1] for x in rows2) / total,
            "log_loss_micro": sum(x[2] for x in rows2) / total,
            "brier_student_macro": sum(x[1] / x[0] for x in rows2) / len(rows2),
            "log_loss_student_macro": sum(x[2] / x[0] for x in rows2) / len(rows2),
            "accuracy_micro": sum(x[4] for x in rows2) / total,
            "cold_start_rate": sum(x[3] for x in rows2) / total,
            "median_support": ordered[len(ordered) // 2],
            "support_quantiles": {
                str(q): ordered[int((len(ordered) - 1) * q)]
                for q in (0.0, 0.25, 0.5, 0.75, 0.9, 0.99, 1.0)
            },
            "support_mean": sum(ordered) / len(ordered),
            "stored_keys": sum(len(s) for s in student_keys[arm].values()),
            "keys_per_student_quantiles": {
                str(q): sorted(map(len, student_keys[arm].values()))[int((len(rows2) - 1) * q)]
                for q in (0.0, 0.25, 0.5, 0.75, 0.9, 1.0)
            },
            "calibration": {
                str(k): {
                    "n": int(v[0]),
                    "mean_prediction": v[1] / v[0],
                    "correct_rate": v[2] / v[0],
                }
                for k, v in sorted(calibration[arm].items())
            },
            "support_at_least": {
                str(k): sum(n >= k for n in ordered) / total for k in (1, 3, 5, 10, 20)
            },
        }
    students = list(per_student.values())
    student_differences: dict[str, Any] = {}
    for metric, index in (("brier", 1), ("log_loss", 2)):
        differences = sorted((x[1][index] - x[0][index]) / x[0][0] for x in students)
        n_students = len(differences)
        student_differences[metric] = {
            "definition": "per-student average loss S1 minus S0; lower loss wins",
            "fraction_s0_better": sum(x > 0 for x in differences) / n_students,
            "fraction_s1_better": sum(x < 0 for x in differences) / n_students,
            "fraction_equal": sum(x == 0 for x in differences) / n_students,
            "quantiles": {
                str(q): differences[int((n_students - 1) * q)]
                for q in (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)
            },
        }
    result["student_paired_differences"] = student_differences
    rng = random.Random(seed)
    intervals: dict[str, list[float]] = {}
    for metric, index in (("brier", 1), ("log_loss", 2)):
        differences = []
        for _ in range(bootstrap):
            sample = rng.choices(students, k=len(students))
            differences.append(
                sum(x[1][index] - x[0][index] for x in sample) / sum(x[0][0] for x in sample)
            )
        differences.sort()
        intervals[metric] = [differences[int((bootstrap - 1) * q)] for q in (0.025, 0.975)]
    result["paired_s1_minus_s0_cluster_bootstrap_95"] = intervals
    result["strata"] = {
        label: {
            name: {
                "observations": int(row[0]),
                "brier": row[1] / row[0] if row[0] else None,
                "log_loss": row[2] / row[0] if row[0] else None,
            }
            for name, row in zip(("S0", "S1"), values, strict=True)
        }
        for label, values in sorted(strata.items())
    }
    result["surface_pos_ambiguity"] = {
        "distinct_surfaces": len(surface_pos),
        "surfaces_with_multiple_pos": sum(len(v) > 1 for v in surface_pos.values()),
        "definition": "POS categories across entire authorized training corpus; descriptive subgroup, not causal input",
    }
    result["stored_key_fragmentation"] = (
        result["arms"]["S1"]["stored_keys"] - result["arms"]["S0"]["stored_keys"]
    )
    result["elapsed_seconds"] = time.perf_counter() - started
    result["peak_process_working_set_bytes"] = peak_process_memory_bytes()
    result["store_size_bytes"] = store.stat().st_size
    result["replay_tokens_per_second_including_validation"] = (
        result["arms"]["S0"]["observations"] / result["elapsed_seconds"]
    )
    return result

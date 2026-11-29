"""Local, read-only retrieval of C2 datasets: one D(u, c) at a time or the global union.

Every accessor returns X and y separately for model consumption; identifiers, counters and
availability flags are metadata and never part of X. Exports are written only inside the
restricted C2 tree.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from buildarticle.data.c2 import contract as c2
from buildarticle.data.c2.access import ROOT, connect_ro
from buildarticle.data.c2.materialize import logical_fingerprints

EXPORT_DIR = ROOT / "data/processed/m1_1_c2/restricted/exports"
Matrix = list[tuple[float, float, float, float]]


class C2Store:
    def __init__(
        self, path: Path | None = None, *, require_complete: bool = True, verify: bool = False
    ) -> None:
        self.path = path or ROOT / c2.OUTPUT_DB
        self.db = connect_ro(self.path)
        self.meta = dict(self.db.execute("SELECT key, value FROM metadata"))
        if require_complete and self.meta.get("status") != "COMPLETE":
            raise ValueError("C2 store is not COMPLETE")
        if json.loads(self.meta["model_features"]) != list(c2.MODEL_FEATURES):
            raise ValueError("C2 store feature order differs from the C1 contract")
        if verify:
            prints = logical_fingerprints(self.db)
            if any(self.meta.get(k) != v for k, v in prints.items()):
                raise ValueError("C2 store logical fingerprint mismatch")

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> C2Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _dicts(self, query: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = self.db.execute(query, args)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row, strict=True)) for row in cur]

    def pairs(self) -> list[tuple[str, str]]:
        return [
            (s, c)
            for s, c in self.db.execute(
                "SELECT student_id, subject_id FROM pair_manifest ORDER BY student_id, subject_id"
            )
        ]

    def pair_manifest(self, student: str, subject: str) -> dict[str, Any]:
        rows = self._dicts(
            "SELECT * FROM pair_manifest WHERE student_id = ? AND subject_id = ?",
            (student, subject),
        )
        if not rows:
            raise KeyError("no such student x subject history")
        return rows[0]

    def exposure_history(self, student: str, subject: str) -> list[dict[str, Any]]:
        """Every confirmed exposure of the pair (with or without outcome), chronological."""
        return self._dicts(
            "SELECT h.*, l.days, l.days_original, l.effective_duration, l.duration_status "
            "FROM exposure_history h JOIN event_ledger l USING(event_id) "
            "WHERE h.student_id = ? AND h.subject_id = ? "
            "ORDER BY h.causal_batch_index, h.event_id",
            (student, subject),
        )

    def supervised_history(self, student: str, subject: str) -> list[dict[str, Any]]:
        return self._dicts(
            "SELECT * FROM supervised_history WHERE student_id = ? AND subject_id = ? "
            "ORDER BY causal_batch_index, event_id",
            (student, subject),
        )

    def feature_dataset(self, student: str, subject: str) -> list[dict[str, Any]]:
        """Factual D(u, c): one pre-batch snapshot per supervised observation."""
        return self._dicts(
            "SELECT * FROM features WHERE student_id = ? AND subject_id = ? "
            "ORDER BY causal_batch_index, event_id",
            (student, subject),
        )

    def model_dataset(self, student: str, subject: str) -> tuple[Matrix, list[int]]:
        """Model-ready D(u, c): X (C1 order) and y, separately."""
        rows = self.db.execute(
            "SELECT x.alpha, x.e_star, x.v, x.t, y.y FROM model_rows r "
            "JOIN model_x x USING(row_id) JOIN model_y y USING(row_id) "
            "WHERE r.student_id = ? AND r.subject_id = ? ORDER BY r.row_id",
            (student, subject),
        ).fetchall()
        return [tuple(r[:4]) for r in rows], [int(r[4]) for r in rows]

    def iter_global(self, chunk: int = 100_000) -> Iterator[tuple[Matrix, list[int]]]:
        """Global training matrix (union of all D(u, c)) in canonical row order, chunked."""
        cur = self.db.execute(
            "SELECT x.alpha, x.e_star, x.v, x.t, y.y FROM model_x x JOIN model_y y "
            "USING(row_id) ORDER BY row_id"
        )
        while batch := cur.fetchmany(chunk):
            yield [tuple(r[:4]) for r in batch], [int(r[4]) for r in batch]

    def global_matrix(self) -> tuple[Matrix, list[int]]:
        xs: Matrix = []
        ys: list[int] = []
        for x, y in self.iter_global():
            xs.extend(x)
            ys.extend(y)
        return xs, ys

    def export_pair_csv(self, student: str, subject: str, out: Path) -> int:
        """Write the factual D(u, c) to CSV inside the restricted export directory."""
        target = out.resolve()
        if EXPORT_DIR.resolve() not in target.parents:
            raise PermissionError("C2 exports are restricted to " + str(EXPORT_DIR))
        rows = self.feature_dataset(student, subject)
        if not rows:
            raise KeyError("no supervised rows for this student x subject")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)

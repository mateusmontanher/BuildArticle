"""Offline reproduction of the C0.6.3 comparisons from the raw bundle files. Zero network, stdlib only.

    python code/reproduce_offline.py [bundle_root]

Checks (exit code 0 only if all pass): member checksums vs ``manifest.json``; sample membership and
strata; per-arm item counts; no duplicate keys; recomputation of every comparison CSV and
``analysis/metrics.json`` byte-for-byte against the shipped copies.
"""

import hashlib
import json
import socket
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if __package__:
    from buildarticle.data.c063 import compute
else:
    sys.path.insert(0, str(HERE))
    import compute  # type: ignore[import-not-found,no-redef,unused-ignore]

COMPARISONS = (
    "comparisons/stage1_ablation.csv",
    "comparisons/stage2_paired_item_results.csv",
    "comparisons/per_subject_stability.csv",
    "comparisons/per_language_results.csv",
    "comparisons/evidence_span_comparison.csv",
    "comparisons/tag_density_analysis.csv",
    "analysis/metrics.json",
)


def _block_network() -> None:
    def refuse(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("network access is forbidden in the offline reproduction")

    socket.socket.connect = refuse  # type: ignore[method-assign,assignment,unused-ignore]
    socket.create_connection = refuse  # type: ignore[assignment,unused-ignore]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root: Path) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    bad = [f["path"] for f in manifest["files"] if sha256_file(root / f["path"]) != f["sha256"]]
    results.append(
        ("member checksums", not bad, f"{len(manifest['files'])} files; mismatches={bad}")
    )
    m1 = compute.load_csv(root / "samples/historical_20_manifest.csv")
    m2 = compute.load_csv(root / "samples/new_80_manifest.csv")
    results.append(
        (
            "20 historical anchors",
            len(m1) == 20 == len({r["content_key"] for r in m1}),
            f"{len(m1)}",
        )
    )
    results.append(
        ("80 new items", len(m2) == 80 == len({r["content_key"] for r in m2}), f"{len(m2)}")
    )
    results.append(
        (
            "anchors and new items disjoint",
            not {r["content_key"] for r in m1} & {r["content_key"] for r in m2},
            "",
        )
    )
    dirs = Counter(r["direction"] for r in m2)
    results.append(
        (
            "20 new items per direction",
            set(dirs.values()) == {20} and len(dirs) == 4,
            str(dict(dirs)),
        )
    )
    anchor_dirs = Counter(r["direction"] for r in m1)
    results.append(
        (
            "5 anchors per direction",
            set(anchor_dirs.values()) == {5} and len(anchor_dirs) == 4,
            str(dict(anchor_dirs)),
        )
    )
    outs = compute.load_outputs(root)
    for (stage, arm), (p1, p2) in sorted(outs.items()):
        n = 20 if stage == "s1" else 80
        ok = len(p1) == n == len(p2)
        results.append((f"{stage} arm {arm}: {n} items in both passes", ok, f"{len(p1)}/{len(p2)}"))
    with tempfile.TemporaryDirectory() as tmp:
        out_root = Path(tmp)
        compute.compute_all(root, out_root)
        for rel in COMPARISONS:
            same = (out_root / rel).read_bytes() == (root / rel).read_bytes()
            results.append((f"recomputed {rel} identical", same, ""))
    return results


def main(argv: list[str]) -> int:
    _block_network()
    root = Path(argv[1]).resolve() if len(argv) > 1 else HERE.parent
    results = check(root)
    for name, ok, info in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {info}")
    failed = [n for n, ok, _ in results if not ok]
    print(
        f"\n{len(results) - len(failed)}/{len(results)} checks passed; network calls: 0 (sockets blocked)"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""Build and verify the sanitized G5 review bundle.

    python -m buildarticle.data.c064.g5.bundle <code_commit>

Stages sanitized artefacts only, scans them against the actual restricted values (prompt texts, prompt keys, student
identifiers, reviewer free text, adjudication rationales), writes a deterministic ZIP, re-extracts it into a fresh
directory and runs the bundled offline reproduction with an isolated interpreter.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import access, notes, report
from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5 import figures as fg

STAGE = c.OUT / "bundle_src"
ROOT_FILES = ("RELATORIO_G5_pt-BR.md",)
QA_FILES = ("independent_verification.csv", "independent_verification_summary.json")
EXCLUDE_TABLES = {"RELATORIO_G5_pt-BR.md", *QA_FILES}


def qa_summary() -> dict[str, str]:
    q = c.OUT / "qa"
    out: dict[str, str] = {}
    codes = dict(x.strip().split("=") for x in (q / "exit_codes.txt").read_text(encoding="utf-8-sig").splitlines() if "=" in x)

    def tail(name: str) -> str:
        lines = [x.strip().lstrip("﻿") for x in (q / name).read_text(encoding="utf-8", errors="replace").splitlines()
                 if x.strip()]
        return lines[-1] if lines else ""

    pyt = [x for x in (q / "pytest.txt").read_text(encoding="utf-8", errors="replace").splitlines() if "passed" in x]
    out["pytest"] = f"exit {codes.get('pytest_exit')}: {pyt[-1].strip() if pyt else 'no summary'}"
    out["ruff"] = f"exit {codes.get('ruff_exit')}: {tail('ruff.txt')}"
    out["mypy"] = f"exit {codes.get('mypy_exit')}: {tail('mypy.txt')} (mypy --strict)"
    uv = (q / "uvlock.txt").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Resolved \d+ packages[^\n:]*", uv)
    out["uv_lock"] = f"exit {codes.get('uvlock_exit')}: {m.group(0) if m else 'see uvlock.txt'} (uv lock --check)"
    return out


def status(qa: dict[str, str], ver: dict[str, Any]) -> dict[str, Any]:
    qa_ok = all(v.startswith("exit 0") for v in qa.values())
    sub = {
        "G5.0": "COMPLETE", "G5.1": "COMPLETE", "G5.2": "COMPLETE", "G5.3": "COMPLETE", "G5.4": "COMPLETE",
        "G5.5": "COMPLETE", "G5.6": "COMPLETE (PROPOSED_NOT_FROZEN)", "G5.7": "AWAITING_RESEARCHER",
        "G5.8": "COMPLETE" if qa_ok and ver["failed"] == 0 else "PARTIAL",
    }
    overall = "COMPLETE_ANALYSIS" if qa_ok and ver["failed"] == 0 else "PARTIAL"
    return {"overall": overall, "subphases": sub, "qa_ok": qa_ok}


def restricted_needles() -> list[str]:
    needles: set[str] = set()
    for ph in ("A1", "A2"):
        for t in access.prompt_texts(ph).values():
            if len(t) >= 12:
                needles.add(t)
    with access.connect_ro() as cx:
        needles |= {pk for (pk,) in cx.execute("SELECT DISTINCT prompt_key FROM units")}
    for r in c.read_json(c.RESTRICTED / "review_results.json").values():
        rec = r.get("record") or {}
        if len(rec.get("uncertainty", "")) >= 12:
            needles.add(rec["uncertainty"])
        for a in rec.get("ambiguous_detail", []):
            if len(a.get("reason", "")) >= 12:
                needles.add(a["reason"])
    for a in c.read_json(c.RESTRICTED / "adjudication.json").values():
        needles.add(a["rationale"])
    return sorted(needles)


def student_needles() -> set[str]:
    from buildarticle.data.c064.g5.dataset import load_slam

    return set(load_slam().students)


def leak_scan(stage: Path) -> list[str]:
    needles = restricted_needles()
    studs = student_needles()
    hits = []
    hexre = re.compile(r"\b[0-9a-f]{32}\b")
    for p in sorted(stage.rglob("*")):
        if not p.is_file() or p.suffix not in (".md", ".csv", ".json", ".svg", ".py", ".txt"):
            continue
        t = p.read_text(encoding="utf-8")
        for n in needles:
            if n in t:
                hits.append(f"{p.relative_to(stage)}: restricted value ({len(n)} chars)")
                break
        if any(m in studs for m in hexre.findall(t)):
            hits.append(f"{p.relative_to(stage)}: student identifier")
    return hits


def stage(code_commit: str) -> dict[str, Any]:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    (STAGE / "tables").mkdir(parents=True)
    notes.write()
    fg.run(c.SANITIZED, c.SANITIZED / "figures")
    qa = qa_summary()
    ver = c.read_json(c.SANITIZED / "independent_verification_summary.json")
    st = status(qa, ver)
    report.write(code_commit, st, qa)
    shutil.copy2(c.SANITIZED / "RELATORIO_G5_pt-BR.md", STAGE / "RELATORIO_G5_pt-BR.md")
    for p in sorted(c.SANITIZED.iterdir()):
        if p.is_file() and p.name not in EXCLUDE_TABLES:
            shutil.copy2(p, STAGE / "tables" / p.name)
    shutil.copytree(c.SANITIZED / "figures", STAGE / "figures")
    for n in QA_FILES:
        (STAGE / "QA").mkdir(exist_ok=True)
        shutil.copy2(c.SANITIZED / n, STAGE / "QA" / n)
    c.write_json(STAGE / "QA/qa_report.json", {"qa": qa, "status": st, "independent_verification": ver,
                                                "g5_tests": "tests/test_c064_g5.py"})
    base = c.read_json(c.SANITIZED / "baseline_integrity.json")
    c.write_json(STAGE / "source_fingerprints.json", {**base["fingerprints"], "taxonomy_sha256": c.TAXONOMY_SHA256,
                                                      "taxonomy_version": c.TAXONOMY_VERSION,
                                                      "g5_config_fingerprint": c.config_fingerprint(),
                                                      "sampling_manifest_fingerprint": c.read_json(c.SANITIZED / "sampling_manifest.json")["sampling_manifest_fingerprint"],
                                                      "code_commit": code_commit})
    from buildarticle.data.c064.g5 import policy

    c.write_json(STAGE / "analysis_config.json", {"config": c.CONFIG, "config_fingerprint": c.config_fingerprint(),
                                                  "scenarios": policy.SCENARIOS})
    code = STAGE / "code"
    code.mkdir()
    src = Path(__file__).resolve().parent
    for p in sorted(src.glob("*.py")):
        shutil.copy2(p, code / p.name)
    shutil.copy2(src / "reproduce_offline.py", STAGE / "reproduce_offline.py")
    c.write_text(STAGE / "reproduction_instructions.md", REPRO)
    c.write_text(STAGE / "README_FIRST.md", README.format(commit=code_commit))
    leaks = leak_scan(STAGE)
    if leaks:
        raise RuntimeError(f"restricted content in the bundle stage: {leaks[:5]}")
    sums = {str(p.relative_to(STAGE)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(STAGE.rglob("*")) if p.is_file()}
    c.write_json(STAGE / "checksums.json", sums)
    r = subprocess.run([sys.executable, "-I", str(STAGE / "reproduce_offline.py")], capture_output=True, text=True, check=False)
    c.write_json(STAGE / "QA/offline_reproduction.json", {"exit_code": r.returncode, "stdout": json.loads(r.stdout) if r.stdout.strip().startswith("{") else r.stdout,
                                                           "where": "staging directory before zipping"})
    return {"status": st, "qa": qa, "members": len(sums) + 2, "staged_repro_exit": r.returncode}


def write_zip() -> dict[str, Any]:
    files = sorted(p for p in STAGE.rglob("*") if p.is_file())
    tmp = c.BUNDLE.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            info = zipfile.ZipInfo(str(p.relative_to(STAGE)).replace("\\", "/"), date_time=(2026, 11, 25, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    tmp.replace(c.BUNDLE)
    with zipfile.ZipFile(c.BUNDLE) as z:
        names = z.namelist()
        bad = z.testzip()
    d = Path(tempfile.mkdtemp(prefix="g5_bundle_"))
    with zipfile.ZipFile(c.BUNDLE) as z:
        z.extractall(d)
    r = subprocess.run([sys.executable, "-I", str(d / "reproduce_offline.py")], capture_output=True, text=True, check=False, cwd=d)
    shutil.rmtree(d, ignore_errors=True)
    return {
        "path": str(c.BUNDLE),
        "bytes": c.BUNDLE.stat().st_size,
        "sha256": c.sha256_file(c.BUNDLE),
        "members": len(names),
        "zip_test_ok": bad is None,
        "membership_matches_stage": sorted(names) == sorted(str(p.relative_to(STAGE)).replace("\\", "/") for p in files),
        "offline_reproduction_exit": r.returncode,
        "offline_reproduction": r.stdout.strip()[-600:],
    }


README = """# G5 - Subject Reliability, Coverage & Eligibility Review Bundle

Comece por `RELATORIO_G5_pt-BR.md`. Codigo: commit local `{commit}`.

- `tables/`: tabelas sanitizadas (IDs de subject, contagens, fracoes, metricas de concordancia, cenarios). Nenhum texto
  de prompt, span de evidencia, ID de aluno, outcome, resposta, traducao ou credencial.
- `figures/`: SVG reproduziveis a partir de `tables/`.
- `QA/`: verificacao independente, resultados de pytest/ruff/mypy/uv lock e reproducao offline.
- `code/`: codigo-fonte G5 (sem dados). `reproduce_offline.py`: reproducao offline so com a biblioteca padrao.
- Politica de subjects: PROPOSED_NOT_FROZEN. Anotacoes: AI_ASSISTED_ONLY. Fase B: DEFERRED.
"""
REPRO = """# Reproducao

Offline (so este bundle, Python >= 3.11, biblioteca padrao):

    python reproduce_offline.py

Recalcula checksums, metricas de concordancia da amostra probabilistica (exata, Jaccard medio, Wilson) a partir dos
conjuntos de subjects por prompt opaco, contagens de status por cenario, conjuntos de treino dos cenarios A/B a partir da
grade de suporte, as 144 linhas de sensibilidade (subjects retidos) e a ausencia de campos restritos.

Recalculo completo a partir dos dados (exige os artefatos restritos locais do repositorio, nao incluidos):

    python -m buildarticle.data.c064.g5.run freeze          # baseline + manifesto amostral (recusa substituir um diferente)
    python -m buildarticle.data.c064.g5.run ingest-review   # valida as saidas cegas ja gravadas (nao chama modelo)
    python -m buildarticle.data.c064.g5.run analyze
    python -m buildarticle.data.c064.g5.verify              # verificacao independente (stdlib + SQLite so-leitura)
    python -m buildarticle.data.c064.g5.bundle <commit>

Coberturas por uniao alem dos cenarios A/B, horizontes H=5/10 e medianas temporais exigem os dados restritos.
"""


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        raise SystemExit("usage: bundle <code_commit>")
    s = stage(args[0])
    z = write_zip()
    out = {"stage": s, "zip": z}
    c.write_json(c.OUT / "bundle_result.json", out)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0 if z["offline_reproduction_exit"] == 0 and s["staged_repro_exit"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

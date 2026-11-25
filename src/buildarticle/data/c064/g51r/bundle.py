"""Build and verify the sanitized G5.1-R remediation bundle (G5 conventions).

    python -m buildarticle.data.c064.g51r.bundle <code_commit>

Stages sanitized artefacts only, scans them against the actual restricted values (prompt texts, prompt keys, student
identifiers, reviewer evidence/criteria/reasons), writes a deterministic ZIP, re-extracts it into a fresh directory and
runs the bundled offline reproduction with an isolated interpreter.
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

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g51r import common as c

STAGE = c.OUT / "bundle_src"
REPORT = "RELATORIO_G51R_pt-BR.md"
QA_FILES = ("independent_qa.json", "independent_qa_post_promotion.json", "quality_gates.json")


def restricted_needles() -> list[str]:
    needles: set[str] = set()
    for ph in ("A1", "A2"):
        needles |= {t for t in access.prompt_texts(ph).values() if len(t) >= 12}
    with access.connect_ro() as cx:
        needles |= {pk for (pk,) in cx.execute("SELECT DISTINCT prompt_key FROM units")}
    for r in c.read_json(c.RESTRICTED / "review_results.json").values():
        rec = r.get("record") or {}
        needles |= {e for e in rec.get("evidence", []) if len(e) >= 8}
        needles |= {rec[k] for k in ("criterion", "reason") if len(rec.get(k, "")) >= 12}
    return sorted(needles)


def leak_scan(stage: Path) -> list[str]:
    from buildarticle.data.c064.g5.dataset import load_slam

    needles = restricted_needles()
    studs = set(load_slam().students)
    hexre = re.compile(r"\b[0-9a-f]{32}\b")
    hits = []
    for p in sorted(stage.rglob("*")):
        if not p.is_file() or p.suffix not in (".md", ".csv", ".json", ".py", ".txt"):
            continue
        t = p.read_text(encoding="utf-8")
        if p.parent.name == "code":
            continue  # source code: scanned for prompt keys only below
        for n in needles:
            if n in t:
                hits.append(f"{p.relative_to(stage)}: restricted value ({len(n)} chars)")
                break
        if any(m in studs for m in hexre.findall(t)):
            hits.append(f"{p.relative_to(stage)}: student identifier")
    keys = {n for n in needles if re.fullmatch(r"[0-9a-f]{64}", n)}
    for p in sorted((stage / "code").glob("*.py")):
        if any(k in p.read_text(encoding="utf-8") for k in keys):
            hits.append(f"code/{p.name}: prompt key")
    return hits


def stage(code_commit: str) -> dict[str, Any]:
    from buildarticle.data.c064.g51r import report

    if STAGE.exists():
        shutil.rmtree(STAGE)
    (STAGE / "tables").mkdir(parents=True)
    (STAGE / "QA").mkdir()
    status = report.write(code_commit)
    shutil.copy2(c.SANITIZED / REPORT, STAGE / REPORT)
    for p in sorted(c.SANITIZED.iterdir()):
        if p.is_file() and p.name not in (REPORT, *QA_FILES):
            shutil.copy2(p, STAGE / "tables" / p.name)
    for n in QA_FILES:
        shutil.copy2(c.SANITIZED / n, STAGE / "QA" / n)
    code = STAGE / "code"
    code.mkdir()
    src = Path(__file__).resolve().parent
    for p in sorted(src.glob("*.py")):
        shutil.copy2(p, code / p.name)
    shutil.copy2(c.ROOT / "tests/test_c064_g51r.py", code / "test_c064_g51r.py")
    shutil.copy2(src / "reproduce_offline.py", STAGE / "reproduce_offline.py")
    c.write_text(STAGE / "README_FIRST.md", README.format(commit=code_commit))
    c.write_text(STAGE / "reproduction_instructions.md", REPRO)
    leaks = leak_scan(STAGE)
    if leaks:
        raise RuntimeError(f"restricted content in the bundle stage: {leaks[:5]}")
    sums = {str(p.relative_to(STAGE)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(STAGE.rglob("*")) if p.is_file()}  # fmt: skip
    c.write_json(STAGE / "checksums.json", sums)
    r = subprocess.run([sys.executable, "-I", str(STAGE / "reproduce_offline.py")], capture_output=True, text=True,
                       check=False)  # fmt: skip
    return {"status": status, "members": len(sums) + 1, "staged_repro_exit": r.returncode, "staged_repro": r.stdout}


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
    d = Path(tempfile.mkdtemp(prefix="g51r_bundle_"))
    with zipfile.ZipFile(c.BUNDLE) as z:
        z.extractall(d)
    r = subprocess.run([sys.executable, "-I", str(d / "reproduce_offline.py")], capture_output=True, text=True,
                       check=False, cwd=d)  # fmt: skip
    shutil.rmtree(d, ignore_errors=True)
    return {
        "path": str(c.BUNDLE.relative_to(c.ROOT)).replace("\\", "/"),
        "bytes": c.BUNDLE.stat().st_size,
        "sha256": c.sha256_file(c.BUNDLE),
        "members": len(names),
        "zip_test_ok": bad is None,
        "membership_matches_stage": sorted(names)
        == sorted(str(p.relative_to(STAGE)).replace("\\", "/") for p in files),
        "offline_reproduction_exit": r.returncode,
        "offline_reproduction": r.stdout.strip()[-600:],
    }


README = """# G5.1-R - Source-Only Semantic Label Remediation Bundle

Comece por `RELATORIO_G51R_pt-BR.md`. Codigo: commit local `{commit}`.

- `tables/`: tabelas sanitizadas (IDs opacos de prompt/candidato/correcao, IDs de subject, contagens, impressoes
  digitais). Nenhum texto de prompt, span de evidencia, chave de prompt, ID de aluno, outcome, resposta, traducao ou
  credencial.
- `QA/`: verificacao independente (Agent E, stdlib) e portoes de qualidade (pytest/ruff/mypy/uv lock).
- `code/`: codigo-fonte G5.1-R e testes (sem dados). `reproduce_offline.py`: reproducao offline so com a stdlib.
- Revisao: AI-assisted (Sonnet), nao validada por humanos. Fase B: DEFERRED. G5.2-R/G6: NAO INICIADOS.
"""
REPRO = """# Reproducao

Offline (so este bundle, Python >= 3.11, biblioteca padrao):

    python reproduce_offline.py

Recalcula checksums, contagens de candidatos, disposicoes, ligacao 1:1 disposicao aprovada -> correcao -> diff e os
deltas por subject antes/depois.

Recalculo completo (exige os artefatos restritos locais do repositorio, nao incluidos; nenhum passo chama modelo):

    python -m buildarticle.data.c064.g51r.run baseline
    python -m buildarticle.data.c064.g51r.run discover        # recusa substituir um manifesto diferente
    python -m buildarticle.data.c064.g51r.run ingest-review   # valida as saidas cegas ja gravadas
    python -m buildarticle.data.c064.g51r.run adjudicate
    python -m buildarticle.data.c064.g51r.run dry-run
    python -m buildarticle.data.c064.g51r.verify              # Agent E, pre-promocao (portao; so antes de promover)
    python -m buildarticle.data.c064.g51r.run promote         # exige autorizacao + QA PASS (idempotente)
    python -m buildarticle.data.c064.g51r.verify --post-promotion   # Agent E, producao = dry-run
    python -m buildarticle.data.c064.g51r.run stats
    python -m buildarticle.data.c064.g51r.run post-audit
    python -m buildarticle.data.c064.g51r.bundle <commit>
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

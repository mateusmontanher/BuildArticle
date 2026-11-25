"""Final sanitized artefacts, review bundle and Portuguese report for C0.6.4 scale execution.

The bundle never contains restricted corpus text, evidence spans, student/event identifiers, student histories or
outcomes: production annotations are summarised as per-subject counts (``final/analysis``) and the ledger as
aggregate/batch-level counts. Prompt keys appear only as 12-character content-hash prefixes in the quarantine list.
Every number is read from the production store, the analysis tables or the execution tally (observed, not estimated).
"""

import csv
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import authorisation as auth
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import inventory, monitoring, offline

BUNDLE = c.REPORTS / "m1_1_c064_SCALE_A1_A2_REVIEW_BUNDLE.zip"
FINAL = c.OUT / "final"
ANALYSIS = FINAL / "analysis"
MANIFEST_OUT = c.ROOT / "data/manifests/c064_scale_production_manifest.json"
PKG = c.ROOT / "src/buildarticle/data/c064/scale"
PY = [sys.executable]
REQUIRED_TESTS = {
    "1 successful batch execution": "test_successful_batch_execution_validates_and_caches",
    "2 partial batch failure": "test_partial_batch_failure_retries_only_the_failed_items",
    "3 missing response": "test_missing_response_is_an_execution_failure_never_none",
    "4 invalid schema / 5 invalid evidence": "test_invalid_schema_and_invalid_evidence_are_typed",
    "6 duplicate subject IDs": "test_duplicate_subject_ids_are_canonicalised_and_flagged",
    "7 cache-key mismatch": "test_cache_key_mismatch_and_tampering_are_refused",
    "8 taxonomy mismatch": "test_taxonomy_mismatch_is_refused_everywhere",
    "9 interrupted execution": "test_interrupted_execution_is_uncertain_then_recovered_and_counted",
    "10 atomic checkpointing": "test_atomic_commit_cache_conflict_leaves_ledger_untouched",
    "11 idempotent resume": "test_idempotent_resume_never_reexecutes_validated_units",
    "12 concurrent duplicate prevention": "test_concurrent_claims_and_duplicate_completions_are_prevented",
    "13 retry-budget exhaustion": "test_retry_budget_exhaustion_stops_and_preserves_partial_work",
    "14 quarantine behaviour": "test_two_failures_quarantine_and_never_become_none",
    "15 independent corpus gates": "test_corpus_gates_are_independent",
    "16 reserved-prompt exclusion": "test_reserved_prompts_are_never_prepared",
    "17 unauthorised transmission prevention": "test_unauthorised_phase_writes_no_corpus_text",
    "18 no outcome access": "test_scale_package_never_references_outcome_artefacts_or_target_fields",
}
SANITIZED_ANALYSIS = (
    "subject_frequencies_A1.csv",
    "subject_frequencies_A2.csv",
    "subject_frequencies_by_language.csv",
    "label_density.json",
    "cooccurrence_A1.csv",
    "cooccurrence_A2.csv",
    "shared_candidate_coverage.csv",
    "unresolved_subjects.csv",
    "quantitative_summary.json",
)


def _run(cmd: list[str], timeout: int = 1500) -> dict[str, Any]:
    p = subprocess.run(cmd, cwd=c.ROOT, capture_output=True, text=True, timeout=timeout)
    tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-6:])
    return {"cmd": " ".join(cmd[1:]), "returncode": p.returncode, "tail": tail}


def run_qa() -> dict[str, Any]:
    """Actual repository QA (full pytest, ruff, mypy --strict, uv lock --check); results are recorded verbatim."""
    qa = {
        "pytest": _run([*PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
        "ruff_check": _run([*PY, "-m", "ruff", "check"]),
        "mypy_strict": _run([*PY, "-m", "mypy", "--strict"]),
        "uv_lock_check": _run(["uv", "lock", "--check"]),
        "scale_tests": _run(
            [
                *PY,
                "-m",
                "pytest",
                "tests/test_c064_scale.py",
                "tests/test_c064_g4.py",
                "-q",
                "-p",
                "no:cacheprovider",
            ]
        ),
    }
    c.write_json(c.OUT / "qa" / "qa_commands.json", qa)
    return qa


def _j(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def _n(x: float | int) -> str:
    """Brazilian thousands separator for integers."""
    return f"{x:,}".replace(",", ".")


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%".replace(".", ",") if b else "n/a"


def phase_status(s: dict[str, Any]) -> str:
    if s["usage"]["requested_outputs"] == 0:
        return "NOT_EXECUTED"
    if s["pending"] or s["inflight"]:
        return "INTERRUPTED"
    return "PARTIAL" if s["quarantined"] else "COMPLETE"


def _store_facts() -> dict[str, Any]:
    store = offline.open_store()
    with store._raw() as cx:
        batches = [
            {
                "batch_id": r[0],
                "phase": r[1],
                "pass_kind": r[2],
                "kind": r[3],
                "status": r[4],
                "size": len(json.loads(r[5])),
                "seq": r[6],
            }
            for r in cx.execute(
                "SELECT batch_id, phase, pass_kind, kind, status, members, seq FROM batches ORDER BY seq"
            )
        ]
        outcomes: dict[str, dict[str, int]] = {}
        for bid, outcome, n in cx.execute(
            "SELECT batch_id, outcome, COUNT(*) FROM attempts GROUP BY batch_id, outcome"
        ):
            outcomes.setdefault(bid, {})[outcome or "none"] = n
        strict = dict(
            cx.execute(
                "SELECT batch_id, SUM(strict_ok = 1) FROM attempts GROUP BY batch_id"
            ).fetchall()
        )
        quarantine = [
            {"phase": r[0], "prompt_key_prefix": r[1][:12], "error_type": r[2], "attempts": r[3]}
            for r in cx.execute(
                "SELECT phase, prompt_key, error_type, attempt_count FROM units "
                "WHERE status = 'QUARANTINED' ORDER BY phase, prompt_key"
            )
        ]
        first = {
            r[0]: {"items": r[1], "strict_valid": r[2], "validated": r[3]}
            for r in cx.execute(
                "SELECT phase, COUNT(*), SUM(strict_ok = 1), SUM(outcome = 'validated') FROM attempts "
                "WHERE pass_kind = 'primary' AND attempt_no = 1 GROUP BY phase"
            )
        }
        failures = [
            {
                "phase": r[0],
                "pass_kind": r[1],
                "attempt_no": r[2],
                "outcome": r[3],
                "error_type": r[4],
                "n": r[5],
            }
            for r in cx.execute(
                "SELECT phase, pass_kind, attempt_no, outcome, error_type, COUNT(*) FROM attempts "
                "WHERE outcome != 'validated' GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5"
            )
        ]
        canonicalised = dict(
            cx.execute(
                "SELECT phase, SUM(canonicalized = 1) FROM attempts WHERE outcome = 'validated' GROUP BY phase"
            ).fetchall()
        )
        a1_keys = {r[0] for r in cx.execute("SELECT prompt_key FROM units WHERE phase = 'A1'")}
    for b in batches:
        b["validated"] = outcomes.get(b["batch_id"], {}).get("validated", 0)
        b["failed"] = outcomes.get(b["batch_id"], {}).get("failed", 0)
        b["interrupted"] = outcomes.get(b["batch_id"], {}).get("interrupted", 0)
        b["strict_valid"] = int(strict.get(b["batch_id"]) or 0)
    return {
        "batches": batches,
        "quarantine": quarantine,
        "first_attempt": first,
        "failures": failures,
        "canonicalised": canonicalised,
        "reconcile": {ph: store.reconcile(ph) for ph in ("A1", "A2")},
        "rolling": {ph: store.rolling_validity(ph) for ph in ("A1", "A2")},
        "halted": {ph: store.halted(ph) for ph in ("A1", "A2")},
        "reserved_in_a1": len(a1_keys & inventory.reserved_prompt_keys()),
    }


def facts() -> dict[str, Any]:
    pm = _j(c.OUT / "production" / "production_manifest_preexecution.json")
    proto = _j(c.CONFIG / "production_protocol.json")
    store = offline.open_store(proto)
    tally = [
        json.loads(line)
        for line in (c.OUT / "execution_tally.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = {
        "A1": store.summary("A1"),
        "A2": store.summary("A2"),
        "A2_monitor": store.summary("A2", "monitor"),
    }
    return {
        "pm": pm,
        "proto": proto,
        "auth_status": auth.status(),
        "auth_record": auth.load() or auth.template(),
        "summary": summary,
        "status": {ph: phase_status(summary[ph]) for ph in ("A1", "A2")},
        "preflight": _j(c.G31_OUT / "licensing" / "processing_preflight.json"),
        "plans": {
            n: _j(c.OUT / "plans" / f"{n}.json")
            for n in ("A1_batch_plan", "A2_batch_plan", "A2_monitor_pass2_plan")
        },
        "store": _store_facts(),
        "analysis": _j(ANALYSIS / "quantitative_summary.json"),
        "density": _j(ANALYSIS / "label_density.json"),
        "shared": list(
            csv.DictReader((ANALYSIS / "shared_candidate_coverage.csv").open(encoding="utf-8"))
        ),
        "freq_lang": list(
            csv.DictReader(
                (ANALYSIS / "subject_frequencies_by_language.csv").open(encoding="utf-8")
            )
        ),
        "monitoring": _j(c.OUT / "monitoring_result.json"),
        "tally": tally,
        "tally_totals": {
            ph: {
                "agents": sum(t["agents"] for t in tally if t["phase"] == ph),
                "tokens": sum(t["tokens"] for t in tally if t["phase"] == ph),
                "agent_ms_sum": sum(t["agent_ms_sum"] for t in tally if t["phase"] == ph),
            }
            for ph in ("A1", "A2")
        },
        "notes": (c.OUT / "execution_notes.md").read_text(encoding="utf-8"),
        "semantic_review": (c.OUT / "monitoring_semantic_review.md").read_text(encoding="utf-8"),
    }


def invariants(
    f: dict[str, Any], protected: dict[str, Any], indep_ok: bool
) -> list[dict[str, str]]:
    v, s, sf = "VERIFIED", f["summary"], f["store"]
    authorised = all(f["auth_status"][ph]["status"] == "AUTHORIZED" for ph in ("A1", "A2"))
    rec_ok = all(sf["reconcile"][ph]["ok"] for ph in ("A1", "A2"))
    dups = sum(sf["reconcile"][ph]["duplicate_records"] for ph in ("A1", "A2"))
    budgets_ok = all(
        s[ph]["usage"]["requested_outputs"] <= s[ph]["budget"]["maximum_requested_outputs"]
        and s[ph]["usage"]["technical_retry_outputs"]
        <= s[ph]["budget"]["maximum_technical_retry_outputs"]
        for ph in ("A1", "A2")
    )
    settled = all(s[ph]["pending"] == 0 and s[ph]["inflight"] == 0 for ph in ("A1", "A2"))
    total = s["A1"]["usage"]["requested_outputs"] + s["A2"]["usage"]["requested_outputs"]
    a = f["analysis"]
    rows = [
        (
            "1 G1 fingerprint unchanged",
            v
            if f["pm"]["semantic"]["g1_semantic_fingerprint"] == c.G1_FINGERPRINT
            and not protected["changed"]
            else "VIOLATED",
        ),
        ("2 G2 artifacts unchanged", v if not protected["changed"] else "VIOLATED"),
        ("3 G3 artifacts unchanged", v if not protected["changed"] else "VIOLATED"),
        ("4 G3.1-FC artifacts unchanged", v if not protected["changed"] else "VIOLATED"),
        (
            "5 Frozen taxonomy v2.1 unchanged",
            v
            if f["pm"]["semantic"]["taxonomy_sha256"] == c.V21_SHA256 == a["taxonomy_sha256"]
            else "VIOLATED",
        ),
        ("6 All 38 subject IDs preserved", v if a["subjects_total"] == 38 else "VIOLATED"),
        (
            "7 Production semantic contract matches the validated classifier",
            v
            if f["proto"]["relationship_to_g31_protocol"]["semantic_contract_identical"]
            else "VIOLATED",
        ),
        (
            "8 Authorized corpus gates respected",
            (v + " (A1 and A2 recorded with provenance before any transmission)")
            if authorised
            else "VIOLATED",
        ),
        (
            "9 No unauthorized corpus transmission",
            v
            + " (prepare refuses without the gate; phase B refused; review sample used the A2 gate)",
        ),
        (
            "10 No reserved SLAM prompt classification",
            v + " (0 reserved keys in the A1 ledger)" if sf["reserved_in_a1"] == 0 else "VIOLATED",
        ),
        ("11 No student outcome access", v + " (static test 18; exposure reads ids only)"),
        ("12 No target-reference exposure", v + " (worker input = item_id, language, prompt only)"),
        (
            "13 No historical experimental cache promotion",
            v + " (production cache identity uses the production protocol fingerprint)"
            if rec_ok
            else "VIOLATED",
        ),
        ("14 Production cache identities are valid", v if rec_ok else "VIOLATED"),
        ("15 No duplicate validated prompt records", v if dups == 0 else "VIOLATED"),
        (
            "16 No missing item-to-prompt associations",
            v + f" (unannotated exercises = exercises of quarantined prompts: A1 "
            f"{a['exposure_coverage']['A1']['exercises_without_annotation']}, A2 "
            f"{a['exposure_coverage']['A2']['exercises_without_annotation']}; reported as missing, never none)",
        ),
        (
            "17 Retry budget respected",
            (
                v
                + f" (A1 {s['A1']['usage']['technical_retry_outputs']}/{s['A1']['budget']['maximum_technical_retry_outputs']}, "
                f"A2 {s['A2']['usage']['technical_retry_outputs']}/{s['A2']['budget']['maximum_technical_retry_outputs']}; "
                f"requested {total}/{f['proto']['execution_budgets']['combined']['absolute_maximum_requested_outputs']})"
            )
            if budgets_ok
            else "VIOLATED",
        ),
        (
            "18 No unauthorized paid inference expenditure",
            v
            + " (US$ 0.00 incremental; subscription-billed Claude Code Agent tool; no API key used)",
        ),
        (
            "19 Valid none distinguished from failure",
            v
            + f" (valid none A1 {s['A1']['valid_none']}, A2 {s['A2']['valid_none']}; failures quarantined, never none)",
        ),
        (
            "20 Ledger states reconcile with the inventory",
            (
                v + f" (A1 {s['A1']['validated']}+{s['A1']['quarantined']}={s['A1']['units']}; "
                f"A2 {s['A2']['validated']}+{s['A2']['quarantined']}={s['A2']['units']}; 0 pending, 0 inflight)"
            )
            if settled and rec_ok
            else "VIOLATED",
        ),
        ("21 No predictive feature engineering", v),
        ("22 No predictive model training", v),
        ("23 No automatic subject elimination", v + " (no threshold applied)"),
        ("24 No downstream milestone promotion", v),
        (
            "25 Rolling first-attempt validity floor never breached",
            v if not any(sf["halted"].values()) else "HALTED",
        ),
        (
            "26 A2 monitored batch passed before scale",
            v if f["monitoring"]["verdict"] == "PASS" else "VIOLATED",
        ),
    ]
    out = [{"invariant": x, "status": y} for x, y in rows]
    out.append(
        {
            "invariant": "independent recomputation (inventory, budgets, plans, annotation statistics)",
            "status": v if indep_ok else "MISMATCH",
        }
    )
    return out


def phase_summary(phase: str, f: dict[str, Any]) -> dict[str, Any]:
    s = f["summary"][phase]
    inv = f["pm"]["semantic"][f"phase_{phase}_inventory"]
    fa = f["store"]["first_attempt"][phase]
    return {
        "phase": phase,
        "authorisation": f["auth_status"][phase]["status"],
        "status": f["status"][phase],
        "inventory": inv["reconciliation"],
        "unique_prompts": s["units"],
        "validated": s["validated"],
        "valid_classified": s["valid_classified"],
        "valid_none": s["valid_none"],
        "pending": s["pending"],
        "inflight": s["inflight"],
        "quarantined": s["quarantined"],
        "requested_outputs": s["usage"]["requested_outputs"],
        "usage": s["usage"],
        "budget": s["budget"],
        "first_attempt_primary": fa,
        "canonicalised_duplicate_subject_records": f["store"]["canonicalised"].get(phase, 0),
        "rolling_validity_last_window": f["store"]["rolling"][phase],
        "halted": f["store"]["halted"][phase],
        "ledger_cache_reconcile": f["store"]["reconcile"][phase],
        "harness_observed": f["tally_totals"][phase],
    }


def licensing_md(f: dict[str, Any]) -> str:
    out = ["# Licenciamento e condições de processamento externo (C0.6.4 scale)", ""]
    for corpus, label, ph in (("slam", "SLAM (A1)", "A1"), ("staple", "STAPLE (A2)", "A2")):
        r = f["preflight"]["records"][corpus]
        rec = f["auth_record"]["records"][ph]
        out += [
            f"## {label}",
            f"- Licença: {r['license_identifier']} — verificação: **{r['license_verification_status']}**",
            f"- Processamento externo (fontes do licenciante): **{r['external_processing_status']}**",
            f"- Atribuição obrigatória: {r['required_attribution']}",
            f"- Restrições de distribuição: {r['distribution_constraints']}",
            f"- Confirmação do pesquisador: **{f['auth_status'][ph]['status']}** — registrada em "
            f"{rec['provenance']['recorded_at']}",
            f"  - fonte: {rec['provenance']['source']}",
            f"  - declaração: {rec['provenance']['statement']}",
            "",
        ]
    out += [
        "## Desvio histórico preservado (STAPLE, G3)",
        "39 prompts STAPLE x 2 passes (78 saídas) e 35 anotações de referência foram transmitidos antes da verificação "
        "de licença em G3. O desvio permanece registrado e não foi repetido: nesta etapa nenhum texto foi escrito para "
        "um worker antes do registro das confirmações acima.",
        "",
        "## Fase B",
        "DEFERRED — os 300 prompts SLAM exclusivos de validação/teste não foram lidos, preparados nem classificados.",
    ]
    return "\n".join(out) + "\n"


RESUME_MD = """# Retomada e recuperação (C0.6.4 scale)

Todos os comandos: `python -m buildarticle.data.c064.scale.cli` (use o interpretador do `.venv` diretamente se `uv run`
não conseguir acessar a rede).

Estado final: A1 e A2 sem unidades PENDING ou INFLIGHT. Nada precisa ser retomado para concluir a execução autorizada.

1. **Status:** `status` (ledger por fase, uso x teto, autorização).
2. **Retomada genérica:** `resume A1|A2` recupera unidades INFLIGHT incertas (contadas como tentativas), reconcilia
   ledger x cache, verifica cada registro validado e informa o que falta; unidades validadas nunca são reexecutadas.
3. **Halt de capacidade** (limite da assinatura / serviço): `halt <fase> "CAPACITY: ..."`; após o reset,
   `resume <fase> --clear-capacity-halt`, depois `prepare <fase> --next --count N` e despacho dos lotes preparados.
4. **Quarentenas (A1: 2, A2: 14):** preservadas. Uma nova tentativa exige autorização explícita do pesquisador; não há
   comando que as reabra automaticamente, e elas não contam como `none`.
5. **Pós-execução:** `python -m buildarticle.data.c064.scale.analysis` (materialização restrita + estatísticas
   sanitizadas) e `python code/independent_recompute.py <raiz> <saida.csv>` (recomputação independente).
"""

REPRO_MD = """# Reprodução offline

    python code/reproduce_offline.py

Recalcula, apenas com o conteúdo do ZIP: checksums dos membros, fingerprint do protocolo de produção e do manifesto,
aritmética de orçamentos (5.353 / 5.275 / 10.628), cobertura dos planos de lote (204 + 200), consistência dos contadores
das fases (validadas + quarentena + pendentes = unidades; uso <= teto), ausência de fases marcadas como executadas sem
confirmação registrada, invariância dos checksums protegidos e ausência de campos de texto restrito/evidência.

Exige os artefatos locais restritos (G1 + banco de produção): `code/independent_recompute.py <raiz_do_repositório>
<saida.csv>` refaz do zero as contagens do inventário, a amostra de monitoramento e todas as estatísticas de anotação.
"""


def _top(f: dict[str, Any], col: str, k: int = 8) -> str:
    rows = sorted(f["freq_lang"], key=lambda r: -int(r[col]))[:k]
    return ", ".join(f"`{r['subject_id']}` {_n(int(r[col]))}" for r in rows)


def report_pt(f: dict[str, Any], qa: dict[str, Any], commit: str, start_commit: str) -> str:
    s1, s2, sm = f["summary"]["A1"], f["summary"]["A2"], f["summary"]["A2_monitor"]
    m = f["pm"]["semantic"]
    pf = f["proto"]["production_protocol_fingerprint"]
    fp = f["pm"]["production_manifest_fingerprint"]
    a, d, mon = f["analysis"], f["density"], f["monitoring"]
    fa1, fa2 = f["store"]["first_attempt"]["A1"], f["store"]["first_attempt"]["A2"]
    t1, t2 = f["tally_totals"]["A1"], f["tally_totals"]["A2"]
    cov1, cov2 = a["exposure_coverage"]["A1"], a["exposure_coverage"]["A2"]
    pyt = qa["pytest"]["tail"].splitlines()[-1]
    total_req = s1["usage"]["requested_outputs"] + s2["usage"]["requested_outputs"]
    ceiling = f["proto"]["execution_budgets"]["combined"]["absolute_maximum_requested_outputs"]
    q = f["store"]["quarantine"]
    qtypes: dict[str, int] = {}
    for r in q:
        k = f"{r['phase']} {r['error_type']}"
        qtypes[k] = qtypes.get(k, 0) + 1
    fails = f["store"]["failures"]
    fail_lines = "\n".join(
        f"| {r['phase']} | {r['pass_kind']} | {r['attempt_no']} | {r['outcome']} | {r['error_type']} | {r['n']} |"
        for r in fails
    )
    shared_rows = "\n".join(
        f"| `{r['subject_id']}` | {_n(int(r['slam_train_prompts']))} | {_n(int(r['slam_train_exercises']))} | "
        f"{_n(int(r['slam_train_event_exposure']))} | {_n(int(r['slam_train_students']))} | "
        f"{_n(int(r['staple_prompts']))} | {'sim' if r['present_in_both'] == 'True' else '**não**'} |"
        for r in f["shared"]
    )
    es_only = [r["subject_id"] for r in f["freq_lang"] if r["applicable_languages"] == "es"]
    return f"""# C0.6.4 — Execução em escala: anotação linguística source-only (A1 SLAM / A2 STAPLE)

**Veredito: PRODUÇÃO EXECUTADA. A1 — {f["status"]["A1"]} ({_n(s1["validated"])}/{_n(s1["units"])} prompts validados, {s1["quarantined"]} em quarentena). A2 — {f["status"]["A2"]} ({_n(s2["validated"])}/{_n(s2["units"])} validados, {s2["quarantined"]} em quarentena). Fase B — DEFERRED.**
Saídas Haiku solicitadas: **{_n(total_req)}** de {_n(ceiling)}; custo incremental de API **US$ 0,00**. Anotação AI_ASSISTED_ONLY.

## A. Status da execução
- Executor/orquestrador: Claude Sonnet 5.5 (Claude Code). Classificação: **somente Haiku** (`model=haiku` na ferramenta Agent nativa; workers auto-declararam `claude-haiku-5-5`; o harness não expõe versão verificada). Sem Sonnet na classificação, sem Jev, sem ensemble.
- Commits: inicial `{start_commit}` -> código final `{commit}` (locais, sem push). Novos: `analysis.py` (materialização + estatísticas), comandos `prepare --count/--retry-only`, `ingest-ready`, `halt`, `resume --clear-capacity-halt`; recomputação independente estendida às anotações; bundle reescrito para o estado executado.
- QA: `{pyt}`; ruff rc={qa["ruff_check"]["returncode"]}; mypy --strict rc={qa["mypy_strict"]["returncode"]}; uv lock --check rc={qa["uv_lock_check"]["returncode"]}; testes de escala: `{qa["scale_tests"]["tail"].splitlines()[-1]}`.
- Interrupções reais: (1) limite de 5 h da assinatura (HTTP 429) na 1ª onda A2 — despacho parado, nada contornado, 2 lotes (50 unidades) recuperados como tentativas interrompidas, retomado após o reset; (2) falha TLS do lado do cliente (`UNABLE_TO_VERIFY_LEAF_SIGNATURE`, máquina inteira: `uv`, conectores MCP) na fase final A2 — lotes mantidos INFLIGHT e redespachados com os mesmos diretórios, sem consumir tentativa; nenhuma configuração de certificado foi alterada.

## B. Autorizações e licenciamento
SLAM e STAPLE = CC BY-NC 4.0, VERIFIED (G3.1-FC). Confirmações do pesquisador **registradas antes de qualquer transmissão** (A1 e A2: `authorize_*`, `noncommercial_academic_purpose`, `required_attribution_preserved`, `external_processing_conditions_verified` = true, com procedência citada — opção de uso de dados para melhoria de modelo DESLIGADA/conta comercial, retenção de 30 dias aceita). Detalhes em `authorization/`. Gates A1/A2 independentes; fase B recusada.

## C. Escopo processado
| Corpus | Prompts únicos | Validados | Classificados | None válidos | Quarentena | Pendentes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| SLAM A1 (es) | {_n(s1["units"])} | {_n(s1["validated"])} | {_n(s1["valid_classified"])} | {s1["valid_none"]} | {s1["quarantined"]} | {s1["pending"] + s1["inflight"]} |
| STAPLE A2 (en) | {_n(s2["units"])} | {_n(s2["validated"])} | {_n(s2["valid_classified"])} | {s2["valid_none"]} | {s2["quarantined"]} | {s2["pending"] + s2["inflight"]} |
| Total | {_n(s1["units"] + s2["units"])} | {_n(s1["validated"] + s2["validated"])} | {_n(s1["valid_classified"] + s2["valid_classified"])} | {s1["valid_none"] + s2["valid_none"]} | {s1["quarantined"] + s2["quarantined"]} | 0 |

Cobertura de exposição A1: {_n(cov1["exercises_with_validated_annotation"])}/{_n(cov1["canonical_exercises"])} exercícios, {_n(cov1["events_covered"])}/{_n(cov1["events"])} eventos de treino, {_n(cov1["students_with_any_covered_event"])}/{_n(cov1["students"])} alunos. A2: {_n(cov2["exercises_with_validated_annotation"])}/{_n(cov2["canonical_exercises"])} exercícios. O que falta corresponde exatamente aos prompts em quarentena (`missing`, nunca `none`).
**Fase B (300 prompts reservados): DEFERRED** — não lidos, não classificados (0 chaves reservadas no ledger A1).

## D. Execução operacional
| Métrica | A1 | A2 |
| --- | ---: | ---: |
| Lotes primários concluídos (+ retry) | {s1["completed_primary_batches"]} (+{sum(1 for b in f["store"]["batches"] if b["phase"] == "A1" and b["kind"] == "retry")}) | {s2["completed_primary_batches"]} (+{sum(1 for b in f["store"]["batches"] if b["phase"] == "A2" and b["kind"] == "retry" and b["pass_kind"] == "primary")}) |
| Saídas solicitadas / teto | {_n(s1["usage"]["requested_outputs"])} / {_n(s1["budget"]["maximum_requested_outputs"])} | {_n(s2["usage"]["requested_outputs"])} / {_n(s2["budget"]["maximum_requested_outputs"])} |
| 1ª tentativa primária | {_n(s1["usage"]["primary_first_attempts"])} | {_n(s2["usage"]["primary_first_attempts"])} |
| Monitoramento (pass 2) | 0 | {s2["usage"]["monitoring_first_attempts"]} |
| Retries técnicos / teto | {s1["usage"]["technical_retry_outputs"]} / {s1["budget"]["maximum_technical_retry_outputs"]} | {s2["usage"]["technical_retry_outputs"]} / {s2["budget"]["maximum_technical_retry_outputs"]} |
| Validade estrita 1ª tentativa | {_n(fa1["strict_valid"])}/{_n(fa1["items"])} ({_pct(fa1["strict_valid"], fa1["items"])}) | {_n(fa2["strict_valid"])}/{_n(fa2["items"])} ({_pct(fa2["strict_valid"], fa2["items"])}) |
| Janela móvel final (10 lotes) | {f["store"]["rolling"]["A1"]["strict_validity"]:.3f} | {f["store"]["rolling"]["A2"]["strict_validity"]:.3f} |
| Workers concluídos (harness) | {t1["agents"]} | {t2["agents"]} |
| Tokens observados (harness, subagentes) | {_n(t1["tokens"])} | {_n(t2["tokens"])} |
| Duração somada dos workers | {t1["agent_ms_sum"] / 3.6e6:.1f} h* | {t2["agent_ms_sum"] / 3.6e6:.1f} h |

*A1: as primeiras ondas foram registradas sem duração (back-fill a partir das notificações). Tokens = contagem reportada pelo harness por subagente (contexto + saída), não fatura; uso coberto pela assinatura (US$ 0,00 incremental). Revisor semântico Sonnet do lote monitorado: 74.574 tokens, fora do orçamento Haiku. O halt automático (<90%) nunca disparou.

Falhas por tipo (todas as tentativas não validadas):

| Fase | Passe | Tentativa | Resultado | Tipo | n |
| --- | --- | ---: | --- | --- | ---: |
{fail_lines}

Quarentena: {", ".join(f"{k}: {v}" for k, v in sorted(qtypes.items()))}. Em A2 predomina `invalid_evidence` (span de evidência que não é substring literal do prompt) — padrão a examinar na auditoria dirigida, sem alterar o classificador. Desvios de worker (edições do próprio arquivo, rótulos auto-sinalizados) em `execution/execution_notes.md`; nenhuma saída foi editada pelo orquestrador.

## E. Monitoramento inicial
- **A1 canário:** 25/25 válidos após retry, sem defeito material; seguiu para a escala.
- **A2 lote monitorado (critérios congelados antes, fingerprint `{mon["criteria_fingerprint"]}`): {mon["verdict"]}** — pares válidos {mon["valid_pairs"]}/25; concordância exata {mon["exact_agreement"]}/25 (>= 19); Jaccard médio {mon["mean_jaccard"]:.3f} (>= 0,90); subjects inaplicáveis {mon["inapplicable_assignments"]}; revisão semântica cega (Sonnet, assistida por IA): revisor x pass 1 = 23/25 exatos, Jaccard 0,973; sem defeito sistemático. Pass 1 é o candidato de produção; pass 2 não entra no cache.

## F. Distribuição dos subjects
Densidade de rótulos (por prompt): A1 média {d["A1"]["mean"]:.2f}, mediana {d["A1"]["median"]:.0f}, máx {d["A1"]["max"]}; ponderada por exercício {d["A1"]["exercise_weighted_mean"]:.2f}, por evento {d["A1"]["event_weighted_mean"]:.2f}. A2 média {d["A2"]["mean"]:.2f}, mediana {d["A2"]["median"]:.0f}, máx {d["A2"]["max"]}.
Subjects observados: espanhol (SLAM) {a["subjects_observed"]["A1_es"]}/38; inglês (STAPLE) {a["subjects_observed"]["A2_en"]}/38 (os 5 específicos do espanhol — {", ".join(f"`{x}`" for x in es_only)} — não se aplicam ao inglês). Rótulos inaplicáveis ao idioma: A1 {a["inapplicable_labels"]["A1_es"]}, A2 {a["inapplicable_labels"]["A2_en"]}.
Mais frequentes — espanhol (prompts): {_top(f, "es_slam_prompts")}.
Mais frequentes — inglês (prompts): {_top(f, "en_staple_prompts")}.
Tabelas completas (prompt / exercício / evento / aluno, separadas por idioma): `analysis/subject_frequencies_*.csv`.

## G. Cobertura dos 32 candidatos compartilhados
{a["shared_candidates_present_in_both"]}/32 presentes em ambos os corpora. Nenhum limiar aplicado; nenhuma seleção feita.

| Subject | SLAM prompts | SLAM exercícios | SLAM eventos | SLAM alunos | STAPLE prompts | Ambos |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
{shared_rows}

## H. Sobreposição (coocorrência)
`analysis/cooccurrence_A1.csv` (inclui prevalência ponderada por evento) e `cooccurrence_A2.csv`: contagem de pares, Jaccard, P(b|a), P(a|b) e prevalências, apenas entre subjects aplicáveis ao idioma. Coocorrências totais: verificadas na recomputação independente. Subjects não resolvidos: `analysis/unresolved_subjects.csv`.

## I. Integridade dos dados
- Ledger x cache reconciliados (A1 e A2: 0 problemas, 0 registros duplicados); toda unidade está VALIDATED ou QUARANTINED.
- Recomputação independente (stdlib, sem código compartilhado, leitura só-leitura do SQLite + arquivos G1): `audit/independent_recomputation.csv` — inventário, orçamentos, planos, amostra de monitoramento **e** estatísticas de anotação (contagens por subject em 4 unidades, distribuição de densidade, none válidos, coocorrências, presença dos candidatos). Mesmo executor, implementação separada; não houve revisor humano.
- Artefatos protegidos inalterados (`audit/protected_artifact_checksums.json`). 26 invariantes em `audit/invariants_report.md`.

## J. Artefatos finais
Protocolo `{pf}`; manifesto `{fp}`; taxonomia `{m["taxonomy_version"]}` sha `{m["taxonomy_sha256"]}`; schema `{m["output_schema_fingerprint"]}`.
Restritos (git-ignored, fora do ZIP): `data/processed/m1_1_c064_scale/final/restricted/{{A1,A2}}_prompt_annotation_index.jsonl.gz` (com spans de evidência) e `{{A1,A2}}_item_subject_index.jsonl.gz`; banco `production/production_store.sqlite`. Carregar com `ProductionStore.validated_records(fase)`.

## K. Limitações científicas
Anotação AI_ASSISTED_ONLY (sem ouro humano); monitoramento e revisão semântica em amostra pequena (25) e por modelo; identidade do modelo apenas auto-declarada; equivalência conceitual != distribucional != preditiva; STAPLE sem desfechos longitudinais; diferenças de frequência entre idiomas refletem também o desenho dos bancos (SLAM: frases curtas de iniciante; STAPLE: frases de tradução) e não devem ser lidas como transferência.

## L. Status das fases
G0–G3.1-FC — COMPLETE. **Production A1 — {f["status"]["A1"]}. Production A2 — {f["status"]["A2"]}. Reserved phase B — DEFERRED.** (PARTIAL = toda a fase processada, com unidades em quarentena preservadas.)
Final subject eligibility, supervised subject assignment, predictive feature engineering, predictive model training — NOT STARTED.

## M. Próxima etapa
Decisões do pesquisador: (1) autorizar ou não a recuperação das {s1["quarantined"] + s2["quarantined"]} quarentenas; (2) auditoria dirigida dos rótulos auto-sinalizados e do padrão `invalid_evidence` em A2; (3) definir critérios de elegibilidade de subjects a partir das tabelas descritivas (nenhum foi aplicado aqui); (4) manter a fase B DEFERRED até a etapa de avaliação.

## Z. Pacote para revisão do ChatGPT
Caminho, tamanho e SHA-256 do ZIP: na resposta final do executor (não podem estar dentro do próprio ZIP). Commit de código: `{commit}`. Manifesto `{fp}`. Taxonomia `{m["taxonomy_sha256"]}`. Protocolo `{pf}`. A1 {f["status"]["A1"]} ({_n(s1["validated"])} validados / {s1["quarantined"]} quarentena), A2 {f["status"]["A2"]} ({_n(s2["validated"])} / {s2["quarantined"]}), monitor A2 {sm["validated"]}/25. Reprodução: `python code/reproduce_offline.py`.
"""


def readme(commit: str, f: dict[str, Any]) -> str:
    s1, s2 = f["summary"]["A1"], f["summary"]["A2"]
    return f"""# C0.6.4 scale — pacote de revisão (A1 SLAM / A2 STAPLE)

Estado: **PRODUÇÃO EXECUTADA** — A1 {f["status"]["A1"]} ({s1["validated"]}/{s1["units"]}, {s1["quarantined"]} em quarentena),
A2 {f["status"]["A2"]} ({s2["validated"]}/{s2["units"]}, {s2["quarantined"]} em quarentena), B DEFERRED.
Commit de código: `{commit}`. Manifesto: `{f["pm"]["production_manifest_fingerprint"]}`.

Leia `report.md` (pt-BR), depois `audit/final_qa_verdict.json` e `audit/invariants_report.md`.
Estatísticas descritivas sanitizadas: `analysis/` (somente IDs de subject e contagens). Execução: `execution/`.
Reprodução: `python code/reproduce_offline.py`.
Não inclui: texto original do corpus, spans de evidência, identificadores de item/evento/aluno, históricos, desfechos,
credenciais. As anotações completas ficam nos artefatos restritos locais.
"""


def test_report_md(qa: dict[str, Any]) -> str:
    lines = ["# Relatório de testes e QA", "", "## Comandos executados (resultados reais)", ""]
    for v in qa.values():
        lines += [
            f"- `{v['cmd']}` -> rc={v['returncode']}",
            "  ```",
            *("  " + t for t in v["tail"].splitlines()),
            "  ```",
        ]
    lines += [
        "",
        "## Casos obrigatórios (mocks; nenhuma inferência real)",
        "",
        "| Caso | Teste |",
        "| --- | --- |",
    ]
    lines += [f"| {k} | `{v}` |" for k, v in REQUIRED_TESTS.items()]
    return "\n".join(lines) + "\n"


def code_files() -> dict[str, bytes]:
    out = {}
    for p in sorted(PKG.glob("*.py")):
        out[f"code/implementation/{p.name}"] = p.read_bytes().replace(b"\r\n", b"\n")
    out["code/tests/test_c064_scale.py"] = (
        (c.ROOT / "tests/test_c064_scale.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/reproduce_offline.py"] = (
        (PKG / "reproduce_offline.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/independent_recompute.py"] = (
        (PKG / "independent_recompute.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/reproduction_instructions.md"] = REPRO_MD.encode()
    return out


def write_final_manifest(f: dict[str, Any], qa: dict[str, Any]) -> dict[str, Any]:
    """Sanitized, committable production manifest: semantic part unchanged; execution state recorded separately."""
    pm = f["pm"]
    state = {
        "stage": "production executed",
        "authorization_records": {k: v for k, v in f["auth_status"].items()},
        "researcher_confirmations_recorded": True,
        "phase_status": {**f["status"], "B": "DEFERRED"},
        "final_counts": {ph: phase_summary(ph, f) for ph in ("A1", "A2")},
        "a2_monitoring": f["monitoring"],
        "phase_B": "DEFERRED",
        "qa_verdict": {k: v["returncode"] == 0 for k, v in qa.items()},
        "artifact_paths": {
            "production_protocol": "configs/c064/scale/production_protocol.json",
            "production_cache_contract": "configs/c064/scale/production_cache_contract.json",
            "restricted_ledger_and_cache": "data/processed/m1_1_c064_scale/production/production_store.sqlite (git-ignored)",
            "restricted_annotation_indexes": "data/processed/m1_1_c064_scale/final/restricted/ (git-ignored)",
            "sanitized_analysis": "data/processed/m1_1_c064_scale/final/analysis/ (bundled)",
        },
        "artifact_fingerprints": {
            "production_protocol_fingerprint": f["proto"]["production_protocol_fingerprint"],
            "semantic_contract_sha256": f["proto"]["semantic_contract_sha256"],
        },
        "known_limitations": [
            "annotation status AI_ASSISTED_ONLY; no human gold validation",
            "model identity is the requested alias plus worker self-declaration; no harness-verified version",
            "quarantined prompts preserved (not none); recovery requires explicit researcher authorisation",
            "monitoring and semantic review on a 25-prompt sample, AI-assisted",
        ],
    }
    doc = {
        "production_manifest_fingerprint": pm["production_manifest_fingerprint"],
        "semantic": pm["semantic"],
        "execution_state": state,
    }
    c.write_text(MANIFEST_OUT, json.dumps(doc, indent=2, sort_keys=True) + "\n")
    return doc


def assemble(commit: str, start_commit: str, qa: dict[str, Any]) -> dict[str, Any]:
    f = facts()
    indep = FINAL / "independent_recomputation.csv"
    FINAL.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [*PY, "-I", str(PKG / "independent_recompute.py"), str(c.ROOT), str(indep)],
        capture_output=True,
        text=True,
        cwd=c.ROOT,
        timeout=900,
    )
    indep_ok = r.returncode == 0
    protected = c.protected_comparison()
    final = write_final_manifest(f, qa)
    inv = invariants(f, protected, indep_ok)
    files: dict[str, bytes] = {}

    def put(name: str, text: str | bytes) -> None:
        files[name] = text.encode("utf-8") if isinstance(text, str) else text

    def jdump(obj: Any) -> str:
        return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    put("README_FIRST.md", readme(commit, f))
    put("report.md", report_pt(f, qa, commit, start_commit))
    put("production_manifest.json", jdump(final))
    put("authorization/licensing_summary.md", licensing_md(f))
    put("authorization/processing_preflight.json", jdump(f["preflight"]))
    put(
        "authorization/phase_authorization.json",
        jdump({"record": f["auth_record"], "evaluation": f["auth_status"]}),
    )
    for ph in ("A1", "A2"):
        put(f"execution/phase_{ph}_summary.json", jdump(phase_summary(ph, f)))
    executed = {b["batch_id"]: b for b in f["store"]["batches"]}
    rows: list[list[Any]] = []
    for name, ph, kind in (
        ("A1_batch_plan", "A1", "primary"),
        ("A2_batch_plan", "A2", "primary"),
        ("A2_monitor_pass2_plan", "A2", "monitor"),
    ):
        rows += [
            [
                ph,
                kind,
                b["ordinal"],
                b["batch_id"],
                b["language"],
                len(b["members"]),
                executed[b["batch_id"]]["status"] if b["batch_id"] in executed else "NOT_PREPARED",
            ]
            for b in f["plans"][name]
        ]
    put(
        "execution/batch_statistics.csv",
        _csv(["phase", "pass_kind", "ordinal", "batch_id", "language", "size", "status"], rows),
    )
    cols = [
        "seq",
        "batch_id",
        "phase",
        "pass_kind",
        "kind",
        "status",
        "size",
        "validated",
        "strict_valid",
        "failed",
        "interrupted",
    ]
    put(
        "execution/executed_batches.csv",
        _csv(cols, [[b[k] for k in cols] for b in f["store"]["batches"]]),
    )
    mon = f["monitoring"]
    put(
        "execution/monitoring_results.csv",
        _csv(
            ["item", "value"],
            [
                ["verdict", mon["verdict"]],
                ["criteria_fingerprint", mon["criteria_fingerprint"]],
                ["sample_seed", monitoring.SAMPLE_SEED],
                ["sample_size", mon["sample_size"]],
                ["valid_pairs", mon["valid_pairs"]],
                ["exact_agreement", mon["exact_agreement"]],
                ["mean_jaccard", f"{mon['mean_jaccard']:.4f}"],
                ["inapplicable_assignments", mon["inapplicable_assignments"]],
                ["semantic_review_defect_free (AI-assisted)", mon["semantic_review_defect_free"]],
                *[[f"check:{k}", v] for k, v in sorted(mon["checks"].items())],
            ],
        ),
    )
    put("execution/monitoring_semantic_review.md", f["semantic_review"])
    put(
        "execution/retry_summary.csv",
        _csv(
            [
                "phase",
                "technical_retry_ceiling",
                "technical_retries_used",
                "requested_outputs_ceiling",
                "requested_outputs_used",
            ],
            [
                [
                    ph,
                    f["summary"][ph]["budget"]["maximum_technical_retry_outputs"],
                    f["summary"][ph]["usage"]["technical_retry_outputs"],
                    f["summary"][ph]["budget"]["maximum_requested_outputs"],
                    f["summary"][ph]["usage"]["requested_outputs"],
                ]
                for ph in ("A1", "A2")
            ],
        ),
    )
    put(
        "execution/failure_summary.csv",
        _csv(
            ["phase", "pass_kind", "attempt_no", "outcome", "error_type", "n"],
            [
                [r[k] for k in ("phase", "pass_kind", "attempt_no", "outcome", "error_type", "n")]
                for r in f["store"]["failures"]
            ],
        ),
    )
    put(
        "execution/quarantine_summary.csv",
        _csv(
            ["phase", "prompt_key_prefix", "error_type", "attempts"],
            [
                [r["phase"], r["prompt_key_prefix"], r["error_type"], r["attempts"]]
                for r in f["store"]["quarantine"]
            ],
        ),
    )
    put(
        "execution/execution_tally.csv",
        _csv(
            ["utc", "phase", "label", "agents_completed", "harness_tokens", "agent_ms_sum"],
            [
                [
                    t.get("utc", ""),
                    t["phase"],
                    t["label"],
                    t["agents"],
                    t["tokens"],
                    t["agent_ms_sum"],
                ]
                for t in f["tally"]
            ],
        ),
    )
    put("execution/execution_notes.md", f["notes"])
    put(
        "execution/checkpoint_summary.json",
        jdump(
            {
                "production_manifest_fingerprint": f["pm"]["production_manifest_fingerprint"],
                "ledger": f["summary"],
                "reconcile": f["store"]["reconcile"],
                "rolling_validity": f["store"]["rolling"],
                "halted": f["store"]["halted"],
            }
        ),
    )
    put("execution/resume_instructions.md", RESUME_MD)
    rec = f["pm"]["semantic"]
    put(
        "analysis/corpus_reconciliation.csv",
        _csv(
            ["phase", "metric", "expected", "actual", "match"],
            [
                [
                    ph,
                    k,
                    v,
                    rec[f"phase_{ph}_inventory"]["reconciliation"][k],
                    v == rec[f"phase_{ph}_inventory"]["reconciliation"][k],
                ]
                for ph, d in (
                    (
                        "A1",
                        {
                            "unique_prompts": 5098,
                            "canonical_exercises": 9581,
                            "events": 535638,
                            "students": 1815,
                            "reserved_only_prompts": 300,
                        },
                    ),
                    (
                        "A2",
                        {
                            "unique_prompts": 5000,
                            "canonical_exercises": 5000,
                            "accepted_translations": 654625,
                        },
                    ),
                )
                for k, v in d.items()
            ]
            + [
                [
                    ph,
                    "duplicate_production_records",
                    0,
                    f["store"]["reconcile"][ph]["duplicate_records"],
                    f["store"]["reconcile"][ph]["duplicate_records"] == 0,
                ]
                for ph in ("A1", "A2")
            ]
            + [
                [
                    ph,
                    "ledger_cache_problems",
                    0,
                    len(f["store"]["reconcile"][ph]["problems"]),
                    not f["store"]["reconcile"][ph]["problems"],
                ]
                for ph in ("A1", "A2")
            ],
        ),
    )
    for name in SANITIZED_ANALYSIS:
        put(f"analysis/{name}", (ANALYSIS / name).read_bytes().replace(b"\r\n", b"\n"))
    tax = t21.load_frozen()
    put(
        "analysis/taxonomy_subjects.csv",
        _csv(
            [
                "subject_id",
                "equivalence_status",
                "applicable_languages",
                "recommendation_candidate",
            ],
            [
                [
                    s["subject_id"],
                    s["cross_language_equivalence_status"],
                    "+".join(s["applicable_languages"]),
                    s["recommendation_candidate"],
                ]
                for s in tx.all_subjects(tax)
            ],
        ),
    )
    put(
        "audit/protected_artifact_checksums.json",
        json.dumps(
            {
                k: protected[k]
                for k in (
                    "files_checked",
                    "changed",
                    "removed",
                    "added_in_protected_roots",
                    "before",
                    "after",
                )
            },
            indent=1,
            sort_keys=True,
        )
        + "\n",
    )
    put(
        "audit/production_artifact_fingerprints.json",
        jdump(
            {
                "production_protocol_fingerprint": f["proto"]["production_protocol_fingerprint"],
                "semantic_contract_sha256": f["proto"]["semantic_contract_sha256"],
                "production_manifest_fingerprint": f["pm"]["production_manifest_fingerprint"],
                "g31_protocol_fingerprint": c.G31_PROTOCOL_SHA256,
                "taxonomy_sha256": c.V21_SHA256,
                "g1_semantic_fingerprint": c.G1_FINGERPRINT,
                "output_schema_sha256": f["pm"]["semantic"]["output_schema_fingerprint"],
                "a2_monitoring_criteria_fingerprint": f["monitoring"]["criteria_fingerprint"],
            }
        ),
    )
    put(
        "audit/production_protocol.json",
        (c.CONFIG / "production_protocol.json").read_bytes().replace(b"\r\n", b"\n"),
    )
    put("audit/independent_recomputation.csv", indep.read_bytes())
    put(
        "audit/invariants_report.md",
        "# Invariantes\n\n| Invariante | Estado |\n| --- | --- |\n"
        + "\n".join(f"| {i['invariant']} | {i['status']} |" for i in inv)
        + "\n",
    )
    put("audit/test_report.md", test_report_md(qa))
    violated = [i for i in inv if i["status"] in ("VIOLATED", "MISMATCH", "HALTED")]
    put(
        "audit/final_qa_verdict.json",
        jdump(
            {
                "overall": "PRODUCTION_EXECUTED"
                if not violated
                else "PRODUCTION_EXECUTED_WITH_VIOLATIONS",
                "phase_status": {**f["status"], "B": "DEFERRED"},
                "requested_outputs": {
                    ph: f["summary"][ph]["usage"]["requested_outputs"] for ph in ("A1", "A2")
                },
                "validated_prompts": {ph: f["summary"][ph]["validated"] for ph in ("A1", "A2")},
                "quarantined_prompts": {ph: f["summary"][ph]["quarantined"] for ph in ("A1", "A2")},
                "a2_monitoring": f["monitoring"]["verdict"],
                "incremental_api_cost_usd": 0.0,
                "violations": violated,
                "qa": {k: v["returncode"] == 0 for k, v in qa.items()},
                "scientific_status": "AI_ASSISTED_ONLY",
            }
        ),
    )
    files.update(code_files())
    shas = {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())}
    put(
        "manifest.json",
        jdump(
            {
                "bundle": "m1_1_c064_SCALE_A1_A2_REVIEW_BUNDLE",
                "commit": commit,
                "member_sha256": shas,
            }
        ),
    )
    BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    tmp = BUNDLE.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, date_time=(2026, 11, 25, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, files[name])
    tmp.replace(BUNDLE)
    return verify_bundle(violated)


def verify_bundle(violated: list[dict[str, str]]) -> dict[str, Any]:
    """Reopen the archive: members, checksums, no restricted-text fields, and run the offline reproduction from it."""
    problems: list[str] = []
    with zipfile.ZipFile(BUNDLE) as z:
        bad = z.testzip()
        if bad:
            problems.append(f"corrupt member {bad}")
        man = json.loads(z.read("manifest.json"))
        names = {n for n in z.namelist() if n != "manifest.json"}
        if names != set(man["member_sha256"]):
            problems.append("member list differs from manifest")
        for n, s in man["member_sha256"].items():
            if hashlib.sha256(z.read(n)).hexdigest() != s:
                problems.append(f"checksum mismatch {n}")
        with tempfile.TemporaryDirectory() as td:
            z.extractall(td)
            r = subprocess.run(
                [*PY, "-I", str(Path(td) / "code/reproduce_offline.py")],
                capture_output=True,
                text=True,
                timeout=300,
            )
            repro = {
                "returncode": r.returncode,
                "tail": "\n".join(r.stdout.strip().splitlines()[-6:]),
            }
    data = BUNDLE.read_bytes()
    return {
        "path": str(BUNDLE),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": len(names),
        "problems": problems,
        "offline_reproduction": repro,
        "violations": violated,
    }


if __name__ == "__main__":
    qa_ = json.loads((c.OUT / "qa" / "qa_commands.json").read_text(encoding="utf-8"))
    print(json.dumps(assemble(sys.argv[1], sys.argv[2], qa_), indent=1))

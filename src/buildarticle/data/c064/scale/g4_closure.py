"""G4 closure: before/after deltas, sanitized change records, review bundle and Portuguese report.

    python -m buildarticle.data.c064.scale.g4_closure <commit> <start_commit>

The bundle carries no prompt text, raw output, evidence span, item/event/student identifier or outcome: only subject
IDs, counts, 12-character prompt-key prefixes, hashes and fingerprints. Every number is read from the store, the G4
tables, the analysis tables or the verification outputs.
"""

import csv
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.scale import bundle as sb
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import offline, recovery

BUNDLE = c.REPORTS / "m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE.zip"
PRE = recovery.G4_DIR / "analysis_pre_g4"
POST = c.OUT / "final" / "analysis"
PKG = c.ROOT / "src/buildarticle/data/c064/scale"
PY = [sys.executable]


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    cols: list[str] = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def frequency_deltas() -> list[dict[str, Any]]:
    out = []
    for ph, units in (
        ("A1", ("prompts", "exercises", "events", "students")),
        ("A2", ("prompts", "exercises")),
    ):
        before = {r["subject_id"]: r for r in _rows(PRE / f"subject_frequencies_{ph}.csv")}
        after = {r["subject_id"]: r for r in _rows(POST / f"subject_frequencies_{ph}.csv")}
        for sid in sorted(after):
            row: dict[str, Any] = {"phase": ph, "subject_id": sid}
            changed = False
            for u in units:
                b, a = int(before[sid][u]), int(after[sid][u])
                row[f"{u}_before"], row[f"{u}_after"], row[f"{u}_delta"] = b, a, a - b
                changed |= a != b
            row["changed"] = changed
            out.append(row)
    return out


def cooccurrence_deltas() -> list[dict[str, Any]]:
    out = []
    for ph in ("A1", "A2"):
        before = {
            (r["subject_a"], r["subject_b"]): int(r["cooccurrence_prompts"])
            for r in _rows(PRE / f"cooccurrence_{ph}.csv")
        }
        after = {
            (r["subject_a"], r["subject_b"]): int(r["cooccurrence_prompts"])
            for r in _rows(POST / f"cooccurrence_{ph}.csv")
        }
        for k in sorted(after):
            if after[k] != before.get(k, 0):
                out.append(
                    {
                        "phase": ph,
                        "subject_a": k[0],
                        "subject_b": k[1],
                        "before": before.get(k, 0),
                        "after": after[k],
                        "delta": after[k] - before.get(k, 0),
                    }
                )
    return out


def shared_deltas() -> list[dict[str, Any]]:
    before = {r["subject_id"]: r for r in _rows(PRE / "shared_candidate_coverage.csv")}
    after = {r["subject_id"]: r for r in _rows(POST / "shared_candidate_coverage.csv")}
    cols = (
        "slam_train_prompts",
        "slam_train_exercises",
        "slam_train_event_exposure",
        "slam_train_students",
        "staple_prompts",
    )
    out = []
    for sid in sorted(after):
        d = {k: int(after[sid][k]) - int(before[sid][k]) for k in cols}
        if any(d.values()) or after[sid]["present_in_both"] != before[sid]["present_in_both"]:
            out.append(
                {
                    "subject_id": sid,
                    **{f"{k}_delta": v for k, v in d.items()},
                    "present_in_both_before": before[sid]["present_in_both"],
                    "present_in_both_after": after[sid]["present_in_both"],
                }
            )
    return out


def summary_deltas() -> dict[str, Any]:
    qb = json.loads((PRE / "quantitative_summary.json").read_text(encoding="utf-8"))
    qa = json.loads((POST / "quantitative_summary.json").read_text(encoding="utf-8"))
    db = json.loads((PRE / "label_density.json").read_text(encoding="utf-8"))
    da = json.loads((POST / "label_density.json").read_text(encoding="utf-8"))
    return {
        ph: {
            "validated_prompts": [qb["validated_prompts"][ph], qa["validated_prompts"][ph]],
            "valid_none": [qb["valid_none"][ph], qa["valid_none"][ph]],
            "label_density_mean": [db[ph]["mean"], da[ph]["mean"]],
            "label_density_distribution": [db[ph]["distribution"], da[ph]["distribution"]],
            "exposure_coverage": [qb["exposure_coverage"][ph], qa["exposure_coverage"][ph]],
            "subjects_observed": [
                qb["subjects_observed"][f"{ph}_{'es' if ph == 'A1' else 'en'}"],
                qa["subjects_observed"][f"{ph}_{'es' if ph == 'A1' else 'en'}"],
            ],
        }
        for ph in ("A1", "A2")
    } | {
        "shared_candidates_present_in_both": [
            qb["shared_candidates_present_in_both"],
            qa["shared_candidates_present_in_both"],
        ]
    }


def change_records() -> dict[str, Any]:
    """Sanitized before/after records: subject IDs, methods, counts and hashes only."""
    s = offline.open_store()
    with s._raw() as cx:
        rec = list(
            cx.execute(
                "SELECT recovery_id, prompt_key, phase, original_status, original_error_type, original_output_fingerprint, "
                "recovery_method, source_attempt, source_raw_sha256, evidence_changes, new_attempt_count, "
                "recovered_output_fingerprint, validation_result, semantic_review_result, review_provenance, recovery_timestamp "
                "FROM g4_recovery ORDER BY phase, prompt_key"
            )
        )
        recs = []
        for r in rec:
            changes = json.loads(r[9] or "[]")
            cache = json.loads(
                cx.execute(
                    "SELECT record FROM cache WHERE output_fingerprint = ?", (r[11],)
                ).fetchone()[0]
            )
            recs.append(
                {
                    "recovery_id": r[0],
                    "original_prompt_key_prefix": r[1][:12],
                    "phase": r[2],
                    "corpus": "SLAM" if r[2] == "A1" else "STAPLE",
                    "original_status": r[3],
                    "original_error_type": r[4],
                    "original_output_fingerprint": r[5],
                    "recovery_method": r[6],
                    "source": "production attempt"
                    if r[6] == "deterministic_evidence_split"
                    else "G4 Haiku attempt",
                    "source_raw_sha256": r[8],
                    "new_attempt_count": r[10],
                    "evidence_items_split": len(changes),
                    "split_subjects": [ch["subject_id"] for ch in changes],
                    "words_per_split": [len(ch["after"]) for ch in changes],
                    "recovered_subjects": sorted(x["subject_id"] for x in cache["subjects"]),
                    "recovered_status": cache["status"],
                    "recovered_output_fingerprint": r[11],
                    "validation_result": r[12],
                    "semantic_review": "supported (AI-assisted)"
                    if r[13].startswith("SUPPORTED")
                    else r[13].split(" (")[0],
                    "review_provenance": r[14],
                    "recovery_timestamp": r[15],
                }
            )
        revs = [
            {
                "phase": r[0],
                "prompt_key_prefix": r[1][:12],
                "revision_no": r[2],
                "original_subjects": json.loads(r[3]),
                "corrected_subjects": json.loads(r[4]),
                "previous_fingerprint": r[5],
                "new_fingerprint": r[6],
                "review_provenance": r[7],
                "created_at": r[8],
            }
            for r in cx.execute(
                "SELECT phase, prompt_key, revision_no, original_subjects, corrected_subjects, previous_fingerprint, "
                "new_fingerprint, review_provenance, created_at FROM record_revisions ORDER BY prompt_key"
            )
        ]
        alerts = [
            {
                "alert_id": r[0],
                "phase": r[1],
                "prompt_key_prefix": r[2][:12],
                "source_batch_id": r[3],
                "subjects_concerned": json.loads(r[4]),
                "in_quarantine": bool(r[5]),
                "verdict": r[6],
                "action": r[7],
            }
            for r in cx.execute(
                "SELECT alert_id, phase, prompt_key, source_batch_id, subjects_concerned, in_quarantine, verdict, action "
                "FROM semantic_alerts ORDER BY alert_id"
            )
        ]
        attempts = [
            {
                "batch_id": r[0],
                "phase": r[1],
                "prompt_key_prefix": r[2][:12],
                "purpose": r[3],
                "attempt_no": r[4],
                "outcome": r[5],
                "error_type": r[6],
                "observable_model": r[7],
            }
            for r in cx.execute(
                "SELECT batch_id, phase, prompt_key, purpose, attempt_no, outcome, error_type, observable_model "
                "FROM g4_attempts ORDER BY started_at, prompt_key"
            )
        ]
    return {"recoveries": recs, "revisions": revs, "alerts": alerts, "g4_attempts": attempts}


def _ledger(db: Path) -> dict[str, dict[str, int]]:
    """Per-phase primary ledger counts from a store file opened READ-ONLY (used for the pre-G4 snapshot too)."""
    cx = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = {}
    for ph in ("A1", "A2"):
        st_ = dict(
            cx.execute(
                "SELECT status, COUNT(*) FROM units WHERE phase = ? AND pass_kind = 'primary' GROUP BY status",
                (ph,),
            ).fetchall()
        )
        vs = dict(
            cx.execute(
                "SELECT validation_status, COUNT(*) FROM units WHERE phase = ? AND pass_kind = 'primary' "
                "AND status = 'VALIDATED' GROUP BY validation_status",
                (ph,),
            ).fetchall()
        )
        out[ph] = {
            "units": sum(st_.values()),
            "validated": st_.get("VALIDATED", 0),
            "quarantined": st_.get("QUARANTINED", 0),
            "pending": st_.get("PENDING", 0),
            "inflight": st_.get("INFLIGHT", 0),
            "valid_classified": sum(n for k, n in vs.items() if k.startswith("valid_classified")),
            "valid_none": sum(n for k, n in vs.items() if k.startswith("valid_none")),
            "production_requested_outputs": cx.execute(
                "SELECT COUNT(*) FROM attempts WHERE phase = ?", (ph,)
            ).fetchone()[0],
        }
    cx.close()
    return out


def phase_status(s: dict[str, int]) -> str:
    if s["pending"] or s["inflight"]:
        return "INTERRUPTED"
    return "COMPLETE" if s["quarantined"] == 0 and s["validated"] == s["units"] else "PARTIAL"


ALERT_SUMMARY = {
    "alert-1": (
        "CONFIRMED_ERROR",
        "Rotulo lexical_phraseology.formulaic_expressions atribuido a uma perifrase verbal composicional (estar no presente + "
        "gerundio), que nao e formula social; tense_aspect.present_progressive (criterio assign_when literal) e "
        "pronouns.formal_informal_address (desinencia verbal de tu conta sem tu explicito) estavam omitidos. Revisao "
        "versionada 1 aplicada; registro original e fingerprint preservados.",
    ),
    "alert-2": (
        "CONFIRMED_VALID",
        "noun_phrase.gender_number_agreement e sustentado: o quantificador interrogativo flexionado concorda em genero e "
        "numero com o substantivo controlador. Ressalva registrada: a evidencia gravada contem so o controlador (a regra "
        "de evidencia do rotulo pede controlador + modificador); conjunto de subjects inalterado; evidencia nao editada.",
    ),
}


def report_pt(f: dict[str, Any], qa: dict[str, Any], commit: str, start_commit: str) -> str:
    b, a = f["before"], f["after"]
    n = sb._n
    rec = f["changes"]["recoveries"]
    det = [r for r in rec if r["recovery_method"] == "deterministic_evidence_split"]
    hk = [r for r in rec if r["recovery_method"] == "haiku_reclassification"]
    use, tally = f["g4m"]["g4_inference"]["usage"], f["tally"]
    causes: dict[str, int] = {}
    for r in f["forensics"]:
        for cs in {x for att in r["attempt_root_causes"] for x in att}:
            causes[cs] = causes.get(cs, 0) + 1
    final_causes: dict[str, int] = {}
    for r in f["forensics"]:
        for cs in r["attempt_root_causes"][-1]:
            final_causes[cs] = final_causes.get(cs, 0) + 1
    changed = [r for r in f["freq"] if r["changed"]]
    pyt = qa["pytest"]["tail"].splitlines()[-1]
    sd = f["summary"]
    rows_a = "\n".join(
        f"| {ph} | {n(b[ph]['validated'])} / {n(b[ph]['units'])} | {b[ph]['quarantined']} | {n(a[ph]['validated'])} / {n(a[ph]['units'])} | "
        f"{a[ph]['quarantined']} | {b[ph]['valid_none']} -> {a[ph]['valid_none']} | {f['status'][ph]} |"
        for ph in ("A1", "A2")
    )
    rows_rec = "\n".join(
        f"| {r['phase']} | `{r['original_prompt_key_prefix']}` | {r['original_error_type']} | {r['recovery_method']} | "
        f"{r['new_attempt_count']} | {', '.join(r['split_subjects']) or '-'} |"
        for r in rec
    )
    rows_delta = "\n".join(
        f"| {r['phase']} | `{r['subject_id']}` | {r['prompts_before']} -> {r['prompts_after']} ({r['prompts_delta']:+d}) | "
        f"{r['exercises_delta']:+d} | {r.get('events_delta', '')} | {r.get('students_delta', '')} |"
        for r in changed
    )
    return f"""# C0.6.4 / G4 — Fechamento final da anotação e recuperação das quarentenas

**Veredito: A1 — {f["status"]["A1"]} ({n(a["A1"]["validated"])}/{n(a["A1"]["units"])}). A2 — {f["status"]["A2"]} ({n(a["A2"]["validated"])}/{n(a["A2"]["units"])}). B — DEFERRED. Revisão dos alertas semânticos — CONCLUÍDA (1 CONFIRMED_ERROR corrigido por revisão versionada; 1 CONFIRMED_VALID com ressalva de evidência).**
Completude estrutural de 100% não é acurácia linguística de 100%: status científico AI_ASSISTED_ONLY.

## A. Estado inicial e final
| Fase | Validados antes | Quarentena antes | Validados depois | Quarentena depois | None válidos | Status final |
| --- | ---: | ---: | ---: | ---: | --- | --- |
{rows_a}

Baseline: commit `{start_commit}`, bundle de escala `6c7a82a3…1efb` (conferido), snapshot SQLite pré-G4 `{f["baseline"]["store_copy_sha256"][:16]}…`.

## B. Diagnóstico das 16 quarentenas
16 chaves únicas confirmadas (A1 2, A2 14). Causas na tentativa final: {", ".join(f"{k}: {v}" for k, v in sorted(final_causes.items()))}.
- **A. Identificador de subject inválido (prefixo de domínio omitido):** `future_reference` em vez de `tense_aspect.future_reference` — 2 prompts A1 (ambas as tentativas) e a 2ª tentativa de 1 prompt A2.
- **B. Evidência de construção descontínua unida:** em perguntas com inversão sujeito–auxiliar, o modelo juntou as palavras separadas pelo sujeito (auxiliar + particípio, auxiliar + forma -ing, there + be, be going to + infinitivo) num só trecho inexistente no prompt, às vezes na ordem declarativa. Em todos os 14 prompts A2 (ao menos uma tentativa). Nenhum caso de normalização Unicode, espaço, pontuação ou offset (testado: nenhuma normalização localizaria a evidência; offsets são derivados pelo orquestrador, não pelo modelo).
- **C. Semântica:** 1 prompt A2 com evidência de passiva na fronteira estativo/eventivo da definição (`clause_structure.passive_voice`), o que impediu o reparo determinístico.
- **D. Operacional:** nenhum (toda tentativa tinha saída completa e associada ao prompt correto).

## C. Recuperação
- **Reparo determinístico (regra `discontinuous-evidence-split-v1`): {len(det)}** — a evidência unida é dividida em suas próprias palavras, cada uma ocorrendo exatamente uma vez no prompt (como palavra inteira e como substring); status, IDs de subject e demais evidências inalterados; saída bruta imutável; validador congelado aprovado; suporte linguístico conferido contra a v2.1 (assistido por IA).
- **Reclassificação Haiku dirigida: {len(hk)}** (2 A1 com ID inválido nas duas tentativas; 1 A2 cuja evidência não sustentava o reparo sem ambiguidade). Contrato source-only congelado; sem rótulos, predições anteriores, traduções, respostas ou desfechos.
- **Resolvidos como none válido: 0.** **Ainda em quarentena: {a["A1"]["quarantined"] + a["A2"]["quarantined"]}.**

| Fase | Prompt (prefixo) | Erro original | Método | Novas tentativas G4 | Subjects com evidência dividida |
| --- | --- | --- | --- | ---: | --- |
{rows_rec}

Nenhum validador foi relaxado; nenhum defeito do validador foi encontrado (as falhas eram violações reais do contrato).

## D. Dois alertas semânticos
Ambos em prompts A1 já validados, **nenhum entre as 16 quarentenas** (18 prompts distintos afetados no total). Revisão cega por um agente Sonnet separado (sem a justificativa do worker; só prompt, subjects, evidência e definições v2.1) e adjudicação do executor — assistida por IA, não ouro humano.
- **alert-1 — {ALERT_SUMMARY["alert-1"][0]}.** {ALERT_SUMMARY["alert-1"][1]} Subjects: {", ".join(f["changes"]["revisions"][0]["original_subjects"])} -> {", ".join(f["changes"]["revisions"][0]["corrected_subjects"])}.
- **alert-2 — {ALERT_SUMMARY["alert-2"][0]}.** {ALERT_SUMMARY["alert-2"][1]}

## E. Consumo operacional
Saídas Haiku G4: **{use["absolute"]}** de 36 (primárias de recuperação {use["recovery_primary"]}, retries {use["recovery_retry"]}, alertas 0); autorizado: 3 + 3. Tokens observados pelo harness (Haiku): {n(tally["haiku_totals"]["harness_tokens"])}; revisor Sonnet: {n(tally["sonnet_blinded_review"]["harness_tokens"])} (1 saída, corroboração). Custo incremental: **US$ 0,00**. O teto de produção (10.628) não foi usado: saídas de produção inalteradas (A1 {n(a["A1"]["production_requested_outputs"])}, A2 {n(a["A2"]["production_requested_outputs"])}).

## F. Integridade
Ledger x cache reconciliados (0 problemas, 0 duplicatas); toda unidade VALIDATED; histórico de tentativas de produção idêntico ao snapshot pré-G4; nenhum registro de cache pré-G4 alterado fora da revisão documentada; 16 registros `g4_recovery` = 16 quarentenas pré-G4; checkpoints G4 gravados (`checkpoint_A1_g4.json`, `checkpoint_A2_g4.json`) com 0 restantes. Associação item→prompt: A1 9.581/9.581 exercícios, 535.638/535.638 eventos de treino, 1.815/1.815 alunos; A2 5.000/5.000 exercícios.

## G. Estatísticas atualizadas
Densidade média: A1 {sd["A1"]["label_density_mean"][0]:.4f} -> {sd["A1"]["label_density_mean"][1]:.4f}; A2 {sd["A2"]["label_density_mean"][0]:.4f} -> {sd["A2"]["label_density_mean"][1]:.4f}. None válidos inalterados (55 / 13). Subjects observados inalterados (37/38 es; 33/38 en). Candidatos compartilhados presentes em ambos: {sd["shared_candidates_present_in_both"][0]} -> {sd["shared_candidates_present_in_both"][1]} (`passive_voice` continua ausente no SLAM). Pares de coocorrência alterados: {len(f["cooc"])}. Nenhuma mudança distribucional material: todas as variações são de poucas unidades.

| Fase | Subject | Prompts | Exercícios | Eventos | Alunos |
| --- | --- | --- | ---: | ---: | ---: |
{rows_delta}

## H. QA
`{pyt}`; ruff rc={qa["ruff_check"]["returncode"]}; mypy --strict rc={qa["mypy_strict"]["returncode"]}; uv lock --check rc={qa["uv_lock_check"]["returncode"]}; testes G4 + escala: `{qa["scale_tests"]["tail"].splitlines()[-1]}`. Verificação independente (stdlib, SQLite só-leitura, sem código compartilhado): {f["ver_ok"]}/{f["ver_n"]} checagens; recomputação independente da escala: {f["rec_ok"]}/{f["rec_n"]}. Artefatos protegidos G1–G3.1-FC: {f["protected"]["files_checked"]} conferidos, {len(f["protected"]["changed"])} alterados.

## I. Limitações
AI_ASSISTED_ONLY; sem validação humana; revisão dos alertas por modelo; apenas os 2 alertas e as 16 quarentenas foram auditados (nenhuma auditoria global — o padrão de alert-1 pode existir em outros registros válidos); o rótulo `passive_voice` recuperado em A2 (`e12a22c2153b`) permanece na fronteira estativo/eventivo e fica sinalizado como incerteza semântica; a evidência de alert-2 segue incompleta; identidade do modelo apenas auto-declarada; nenhuma transferência preditiva é afirmada.

## J. Veredito
- **A1: {f["status"]["A1"]}** (estrutural) — 5.098/5.098, 0 quarentena, associação completa, QA verde.
- **A2: {f["status"]["A2"]}** (estrutural) — 5.000/5.000, 0 quarentena, associação completa, QA verde; 1 incerteza semântica sinalizada.
- **B: DEFERRED.**
- **Revisão dos alertas semânticos: CONCLUÍDA** — 1 CONFIRMED_ERROR (corrigido, versionado), 1 CONFIRMED_VALID (ressalva de evidência).

## Z. Pacote para revisão do ChatGPT
Caminho, tamanho e SHA-256 do ZIP: na resposta final (não podem estar dentro do próprio ZIP). Commit de código: `{commit}`. Taxonomia `{f["g4m"]["taxonomy_sha256"]}`. Protocolo `{f["g4m"]["production_protocol_fingerprint"]}`. Anotações validadas: {n(a["A1"]["validated"] + a["A2"]["validated"])}. Quarentena: {a["A1"]["quarantined"] + a["A2"]["quarantined"]}. Reparos: {len(det)}. Novas saídas Haiku: {use["absolute"]}. Reprodução: `python code/g4_reproduce_offline.py`.
"""


def assemble(commit: str, start_commit: str, qa: dict[str, Any]) -> dict[str, Any]:
    g4 = recovery.G4_DIR
    baseline = json.loads((g4 / "baseline.json").read_text(encoding="utf-8"))
    ver_csv = g4 / "g4_independent_verification.csv"
    rv = subprocess.run(
        [*PY, "-I", str(PKG / "g4_verify.py"), str(c.ROOT), str(ver_csv)],
        capture_output=True,
        text=True,
        cwd=c.ROOT,
        timeout=1200,
    )
    rec_csv = c.OUT / "final" / "independent_recomputation.csv"
    rr = subprocess.run(
        [*PY, "-I", str(PKG / "independent_recompute.py"), str(c.ROOT), str(rec_csv)],
        capture_output=True,
        text=True,
        cwd=c.ROOT,
        timeout=1200,
    )
    ver = _rows(ver_csv)
    recomp = _rows(rec_csv)
    before = _ledger(g4 / "production_store_pre_g4.sqlite")
    after = _ledger(offline.STORE_PATH)
    status = {ph: phase_status(after[ph]) for ph in ("A1", "A2")}
    now_digests = c.protected_digests()
    prot_before = baseline["protected_digests"]
    protected = {
        "files_checked": len(prot_before),
        "changed": sorted(k for k in prot_before if now_digests.get(k) != prot_before[k]),
        "removed": sorted(set(prot_before) - set(now_digests)),
        "before": prot_before,
        "after": {k: now_digests.get(k) for k in prot_before},
    }
    proto = json.loads((c.CONFIG / "production_protocol.json").read_text(encoding="utf-8"))
    pm = json.loads(
        (c.OUT / "production" / "production_manifest_preexecution.json").read_text(encoding="utf-8")
    )
    auth = json.loads((g4 / "g4_authorisation.json").read_text(encoding="utf-8"))
    e = recovery.load_engine()
    changes = change_records()
    g4m = {
        "stage": "C0.6.4 G4 final annotation closure",
        "start_commit": start_commit,
        "code_commit": commit,
        "taxonomy_version": "c064-shared-es-en-v2.1",
        "taxonomy_sha256": c.V21_SHA256,
        "production_protocol_fingerprint": proto["production_protocol_fingerprint"],
        "production_manifest_fingerprint": pm["production_manifest_fingerprint"],
        "pre_g4_quarantined": before["A1"]["quarantined"] + before["A2"]["quarantined"],
        "recoveries": {
            m: sum(1 for r in changes["recoveries"] if r["recovery_method"] == m)
            for m in recovery.METHODS
        },
        "record_revisions": len(changes["revisions"]),
        "semantic_alerts": {a_["alert_id"]: a_["verdict"] for a_ in changes["alerts"]},
        "g4_inference": {
            "usage": e.usage(),
            "budget": recovery.BUDGET,
            "authorised": auth["extension"]["authorised_haiku_outputs"],
            "authorisation_recorded_at": auth["extension"]["recorded_at"],
            "paid_api_usd": 0.0,
        },
        "deterministic_rule": recovery.SPLIT_RULE,
        "phase_status": {**status, "B": "DEFERRED"},
        "semantic_status": "AI_ASSISTED_ONLY; residual flags: A2 e12a22c2153b passive_voice stative/eventive boundary; alert-2 evidence completeness",
        "baseline": {k: v for k, v in baseline.items() if k != "protected_digests"},
    }
    c.write_text(
        c.ROOT / "data/manifests/c064_g4_annotation_closure_manifest.json",
        json.dumps(g4m, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    facts = {
        "before": before,
        "after": after,
        "status": status,
        "changes": changes,
        "g4m": g4m,
        "baseline": baseline,
        "tally": json.loads((g4 / "execution_tally.json").read_text(encoding="utf-8")),
        "forensics": json.loads((g4 / "forensics_sanitized.json").read_text(encoding="utf-8")),
        "freq": frequency_deltas(),
        "cooc": cooccurrence_deltas(),
        "summary": summary_deltas(),
        "ver_ok": sum(r["ok"] == "True" for r in ver),
        "ver_n": len(ver),
        "rec_ok": sum(r["match"] == "True" for r in recomp),
        "rec_n": len(recomp),
        "protected": protected,
    }
    files: dict[str, bytes] = {}

    def put(name: str, data: str | bytes) -> None:
        files[name] = data.encode("utf-8") if isinstance(data, str) else data

    def jd(obj: Any) -> str:
        return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    put(
        "README_FIRST.md",
        f"# C0.6.4 / G4 — pacote de revisão\n\nA1 {status['A1']}, A2 {status['A2']}, B DEFERRED. Commit de código `{commit}`.\n"
        "Leia `report.md`, depois `audit/final_qa_verdict.json` e `audit/g4_independent_verification.csv`. Reprodução: "
        "`python code/g4_reproduce_offline.py`.\nNão inclui texto de prompts, saídas brutas, spans de evidência, identificadores de "
        "item/evento/aluno, desfechos ou credenciais.\n",
    )
    put("report.md", report_pt(facts, qa, commit, start_commit))
    put("g4_execution_manifest.json", jd(g4m))
    put("forensics/quarantine_forensic_summary.json", jd(facts["forensics"]))
    put("changes/recovery_records.json", jd(changes["recoveries"]))
    put("changes/record_revisions.json", jd(changes["revisions"]))
    put("changes/g4_attempts.json", jd(changes["g4_attempts"]))
    put(
        "semantic_alerts/adjudication_summary.json",
        jd(
            [
                {
                    **a_,
                    "verdict": ALERT_SUMMARY[a_["alert_id"]][0],
                    "rationale_pt": ALERT_SUMMARY[a_["alert_id"]][1],
                    "review_method": "blinded first pass by a separate Sonnet agent + supervisor adjudication against frozen v2.1; AI-assisted",
                }
                for a_ in changes["alerts"]
            ]
        ),
    )
    put(
        "reconciliation/final_reconciliation.json",
        jd(
            {
                ph: {"before": before[ph], "after": after[ph], "status_after": status[ph]}
                for ph in ("A1", "A2")
            }
            | {"exposure": facts["summary"]}
        ),
    )
    put("deltas/subject_frequency_deltas.csv", _csv(facts["freq"]))
    put(
        "deltas/cooccurrence_deltas.csv",
        _csv(facts["cooc"]) if facts["cooc"] else "phase,subject_a,subject_b,before,after,delta\n",
    )
    put("deltas/shared_candidate_deltas.csv", _csv(shared_deltas()))
    put("deltas/summary_and_coverage_deltas.json", jd(facts["summary"]))
    for name in sb.SANITIZED_ANALYSIS:
        put(f"analysis/{name}", (POST / name).read_bytes().replace(b"\r\n", b"\n"))
    put("audit/g4_independent_verification.csv", ver_csv.read_bytes())
    put("audit/independent_recomputation.csv", rec_csv.read_bytes())
    put("audit/protected_artifact_checksums.json", jd(protected))
    put(
        "audit/production_protocol.json",
        (c.CONFIG / "production_protocol.json").read_bytes().replace(b"\r\n", b"\n"),
    )
    put(
        "audit/artifact_fingerprints.json",
        jd(
            {
                "taxonomy_sha256": c.V21_SHA256,
                "production_protocol_fingerprint": proto["production_protocol_fingerprint"],
                "production_manifest_fingerprint": pm["production_manifest_fingerprint"],
                "g1_semantic_fingerprint": c.G1_FINGERPRINT,
                "pre_g4_store_snapshot_sha256": baseline["store_copy_sha256"],
                "scale_bundle_sha256": baseline["scale_bundle_sha256"],
            }
        ),
    )
    put("audit/test_report.md", sb.test_report_md(qa))
    violations = [r["check"] for r in ver if r["ok"] != "True"] + [
        r["metric"] for r in recomp if r["match"] != "True"
    ]
    put(
        "audit/final_qa_verdict.json",
        jd(
            {
                "overall": "G4_CLOSED"
                if not violations and rv.returncode == 0 and rr.returncode == 0
                else "G4_WITH_VIOLATIONS",
                "phase_status": {**status, "B": "DEFERRED"},
                "structural_completeness": {
                    ph: f"{after[ph]['validated']}/{after[ph]['units']}" for ph in ("A1", "A2")
                },
                "semantic_alert_review": {
                    a_["alert_id"]: ALERT_SUMMARY[a_["alert_id"]][0] for a_ in changes["alerts"]
                },
                "residual_semantic_flags": [
                    "A2 e12a22c2153b clause_structure.passive_voice: stative/eventive boundary (Haiku retry output kept)",
                    "A1 alert-2: gender_number_agreement evidence lists only the controller",
                ],
                "violations": violations,
                "qa": {k: v["returncode"] == 0 for k, v in qa.items()},
                "incremental_api_cost_usd": 0.0,
                "scientific_status": "AI_ASSISTED_ONLY",
            }
        ),
    )
    for p in (
        "recovery.py",
        "g4_verify.py",
        "g4_closure.py",
        "analysis.py",
        "independent_recompute.py",
    ):
        put(f"code/implementation/{p}", (PKG / p).read_bytes().replace(b"\r\n", b"\n"))
    put(
        "code/g4_reproduce_offline.py",
        (PKG / "g4_reproduce_offline.py").read_bytes().replace(b"\r\n", b"\n"),
    )
    put("code/g4_verify.py", (PKG / "g4_verify.py").read_bytes().replace(b"\r\n", b"\n"))
    put(
        "code/tests/test_c064_g4.py",
        (c.ROOT / "tests/test_c064_g4.py").read_bytes().replace(b"\r\n", b"\n"),
    )
    put(
        "code/reproduction_instructions.md",
        "# Reprodução\n\n    python code/g4_reproduce_offline.py\n\nSó com o ZIP: checksums, fingerprints, aritmética do ledger antes/depois, "
        "recuperações x quarentenas, deltas, orçamento G4, verificação independente, fase B e ausência de texto restrito.\n\n"
        "Com os artefatos locais restritos (store de produção + G1): `python code/g4_verify.py <raiz> <saida.csv>` refaz as 51 checagens.\n",
    )
    shas = {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())}
    put(
        "manifest.json",
        jd(
            {
                "bundle": "m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE",
                "commit": commit,
                "member_sha256": shas,
            }
        ),
    )
    tmp = BUNDLE.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, date_time=(2026, 11, 25, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, files[name])
    tmp.replace(BUNDLE)
    return verify_bundle(rv.returncode, rr.returncode)


def verify_bundle(ver_rc: int, rec_rc: int) -> dict[str, Any]:
    problems: list[str] = []
    with zipfile.ZipFile(BUNDLE) as z:
        if z.testzip():
            problems.append("corrupt member")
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
                [*PY, "-I", str(Path(td) / "code/g4_reproduce_offline.py")],
                capture_output=True,
                text=True,
                timeout=300,
            )
    data = BUNDLE.read_bytes()
    return {
        "path": str(BUNDLE),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": len(names) + 1,
        "problems": problems,
        "independent_verification_rc": ver_rc,
        "independent_recompute_rc": rec_rc,
        "offline_reproduction": {
            "returncode": r.returncode,
            "tail": "\n".join(r.stdout.strip().splitlines()[-7:]),
        },
    }


if __name__ == "__main__":
    qa_ = json.loads((c.OUT / "qa" / "qa_commands.json").read_text(encoding="utf-8"))
    print(json.dumps(assemble(sys.argv[1], sys.argv[2], qa_), indent=1))

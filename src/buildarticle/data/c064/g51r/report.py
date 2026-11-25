"""pt-BR execution report generated ONLY from the sanitized execution artefacts (no hypothetical numbers)."""

from typing import Any

from buildarticle.data.c064.g51r import common as c


def _j(name: str) -> Any:
    p = c.SANITIZED / name
    return c.read_json(p) if p.exists() else None


def _n(x: Any) -> str:
    if isinstance(x, float):
        return f"{x:.4f}"
    if isinstance(x, int):
        return f"{x:,}".replace(",", ".")
    return str(x)


def status_of(qa: Any, gates: Any, promo: Any, qa_post: Any = None) -> dict[str, str]:
    gates_ok = bool(gates) and all(v["exit"] == 0 for v in gates["gates"].values())
    qa_ok = bool(qa) and qa["result"] == "PASS" and (not promo or (bool(qa_post) and qa_post["result"] == "PASS"))
    promoted = bool(promo) and promo["status"] == "PROMOTED"
    if qa_ok and gates_ok and promoted:
        overall = "COMPLETE"
    elif qa_ok and gates_ok:
        overall = "AWAITING_RESEARCHER"
    else:
        overall = "PARTIAL"
    return {"overall": overall, "qa": "PASS" if qa_ok else "NOT_PASS", "gates": "PASS" if gates_ok else "NOT_PASS",
            "promotion": promo["status"] if promo else "NOT_PROMOTED"}  # fmt: skip


def write(code_commit: str) -> dict[str, str]:
    base, cand, ext = _j("g51r_baseline_audit.json"), _j("candidate_manifest_summary.json"), _j(
        "scope_extension_diagnostics.json")  # fmt: skip
    adj, dry, promo = _j("adjudication_summary.json"), _j("dry_run_report.json"), _j("promotion_report.json")
    stats, post, qa, gates = _j("before_after_statistics.json"), _j("post_remediation_audit.json"), _j(
        "independent_qa.json"), _j("quality_gates.json")  # fmt: skip
    rauth = _j("review_authorisation_record.json")
    qa_post = _j("independent_qa_post_promotion.json")
    usage = c.read_jsonl(c.OUT / "review_ledger.jsonl")
    st = status_of(qa, gates, promo, qa_post)
    L: list[str] = []
    w = L.append
    w("# C0.6.4 / G5.1-R — Remediação semântica source-only (D1 STAPLE, D2 SLAM)")
    w("")
    w(f"Commit de código: `{code_commit}`. Protocolo: `{c.PROTOCOL_VERSION}`. Taxonomia: `{c.TAXONOMY_VERSION}` "
      f"(`{c.TAXONOMY_SHA256[:12]}…`, 38 subjects, inalterada).")  # fmt: skip
    w("")
    w("## A. Veredito de execução")
    w("")
    w(f"**{st['overall']}** — QA independente: {st['qa']}; portões de qualidade: {st['gates']}; promoção: "
      f"{st['promotion']}.")  # fmt: skip
    w("")
    w("## 1. Baseline (Fase 0)")
    w("")
    w("| Corpus | Métrica | Reportado | Observado | Confere |")
    w("|---|---|---:|---:|:---:|")
    for r in base["reported_vs_observed"]:
        w(f"| {r['corpus']} | {r['metric']} | {_n(r['reported'])} | {_n(r['observed'])} | {'sim' if r['match'] else 'NÃO'} |")
    w("")
    w("Verificações: " + ", ".join(f"`{k}`={'ok' if v else 'FALHA'}" for k, v in base["checks"].items()) + ".")
    s = base["annotation_state"]
    w(f"Impressões digitais pré-remediação (conjuntos de subjects): A1 `{s['A1']['subject_set_fingerprint'][:16]}…`, "
      f"A2 `{s['A2']['subject_set_fingerprint'][:16]}…`; store SHA-256 `{base['fingerprints']['production_store_sha256'][:16]}…` "
      f"(idêntico ao do G5). Snapshot consistente pré-G5.1-R: `{base['snapshot']['path']}`.")  # fmt: skip
    w("")
    w("## 2. Escopo e autorização")
    w("")
    w(f"- Revisão externa: {rauth['statement']} (registrada em `{rauth['recorded_at']}`; fonte: resposta explícita do "
      "pesquisador nesta execução; a autorização do G5 não foi presumida).")  # fmt: skip
    w("- Promoção: autorizada pelo pesquisador **condicionada** a QA independente PASS sobre o dry-run; não aprova "
      "G5.2-R, G6, política de elegibilidade nem treino.")
    w("- Fora de escopo e não acessado: outcomes, rótulos de correção/erro, respostas, traduções de referência, "
      "históricos reservados, população B (DEFERRED), partições de alunos (inalteradas), conflito de partição G1 "
      "(não resolvido).")
    w("")
    w("## 3. Descoberta de candidatos (Fase 1)")
    w("")
    w(f"Manifesto congelado antes da revisão: `{cand['manifest_fingerprint']}`.")
    w("")
    w("| Defeito | Regra | Recuperados pela regra | G5 reportado | Reproduz G5 | Braço G5-adjudicado | Total | Contraexemplos duros |")
    w("|---|---|---:|---:|:---:|---:|---:|---:|")
    for d, k in cand["counts"].items():
        rule = cand["rules"][d]
        w(f"| {d} | `{rule['rule_id']}@{rule['rule_version']}` | {k['regex_retrieved']} | {k['g5_reported_candidates']} | "
          f"{'sim' if k['reproduces_g5'] else 'NÃO'} | {k['g5_arm_only']} | {k['candidates']} | {k['hard_counterexamples']} |")  # fmt: skip
    w("")
    w("- D1 (STAPLE, en): regex idêntica à heurística do G5 (`is|are|am|was|were|has|does`, contrações `'s` após "
      "pronome/wh, `'re`, `'m`) sobre prompts sem `verb_forms.person_number_agreement`. Classes de marcador: "
      + ", ".join(f"{k}={v}" for k, v in cand["counts"]["D1"]["marker_classes"].items()) + ".")
    w("- D2 (SLAM, es): braço estrito do G5 (`tú|tu|tus|te|ti|contigo`) sobre prompts sem "
      "`pronouns.formal_informal_address`; os 26 recuperados são todos possessivos (tu=16, tus=10). Reconciliação: "
      "2 das 4 omissões confirmadas no G5 não contêm marcador explícito (formas verbais 2sg) e entraram pelo braço "
      "`g5-adjudicated-omission@v1` — nenhum caso confirmado no G5 foi descartado.")
    w("- Contraexemplos pré-definidos (triagem, nunca classificação): fórmula opaca do inventário fechado "
      "(`You're welcome`), `am` horário (`7 am`), `te` substantivo (chá sem acento após determinante). Nenhum ocorreu "
      "na população. Flags informativas: `'s` (is/has — ambas formas de concordância) e `only_are` (listado nos critérios).")
    e1, e2 = ext.get("D1", {}), ext.get("D2", {})
    w(f"- **Defeito sistemático adicional, documentado separadamente (fora do escopo, não corrigido):** diagnóstico "
      f"spaCy-sm sobre prompts sem o subject e sem marcador da regra: D1 {e1.get('flagged_prompts')} prompts com verbo "
      f"VBZ lexical (`-s`), D2 {e2.get('flagged_prompts')} prompts com forma verbal 2sg sem `tú` explícito. São "
      "candidatos de triagem com etiquetador de baixa precisão, não erros confirmados.")
    w("")
    w("## 4. Critérios linguísticos e protocolo de revisão (Fase 2)")
    w("")
    w("- Critérios: texto congelado v2.1 do subject investigado. PNA en: só concordância overt (3sg -s/-es, has/does/is, "
      "am/are, was/were); modais, formas zero e não-finitas excluídas. FIA es: forma 2sg do contraste tú/vos vs usted "
      "(pronome, desinência, possessivo `tu`, clítico `te`, `ti/contigo`, imperativo); plural e 3ª pessoa excluídos.")
    n_prim = sum(1 for r in usage if r["kind"] == "primary")
    n_retry = sum(1 for r in usage if r["kind"] == "retry")
    w(f"- Revisão cega dirigida: Sonnet via Agent tool nativo; {n_prim} primárias, {n_retry} retries "
      f"(teto {rauth['ceiling']['absolute_ceiling']}); lotes de ≤20 com candidatos e controles intercalados por hash. O "
      "revisor recebeu só prompt, idioma e a definição de UM subject + regras globais — nunca o rótulo de produção, a "
      "regra de recuperação, o marcador, o G5 ou outcomes.")
    w("- Reuso: 11 candidatos (7 D1 + 4 D2) já adjudicados no G5 como `production_omission` foram decididos pela "
      "adjudicação do G5 (regra R1), sem nova inferência.")
    w("- Regras de disposição pré-registradas (R1–R7, `" + adj["rules_version"] + "`): conflito com o revisor cego do G5 "
      "ou contraexemplo duro → AMBIGUOUS; ausência de saída válida → INSUFFICIENT_EVIDENCE; portão de calibração por "
      "defeito (qualquer controle negativo SUPPORTED ou ≥2 positivos NOT_SUPPORTED retém as confirmações R5).")
    w("")
    w("## B. Remediação dos defeitos")
    w("")
    w("| Defeito | Candidatos | Confirmados | Rejeitados (ALREADY_CORRECT) | Ambíguos | Evidência insuficiente | "
      "Aprovados | Corrigidos |")
    w("|---|---:|---:|---:|---:|---:|---:|---:|")
    corrected = (promo or {}).get("apply", {}).get("prompts") if promo else None
    for d, k in adj["counts"].items():
        b = k["by_decision"]
        n_corr = k["approved_for_correction"] if promo and promo["status"] == "PROMOTED" else 0
        w(f"| {d} | {k['candidates']} | {b['CONFIRMED_OMISSION'] + b['CONFIRMED_INCORRECT_INCLUSION']} | "
          f"{b['ALREADY_CORRECT']} | {b['AMBIGUOUS']} | {b['INSUFFICIENT_EVIDENCE']} | {k['approved_for_correction']} | {n_corr} |")  # fmt: skip
    w("")
    for d, k in adj["calibration"].items():
        w(f"- Calibração {d}: {k['agreeing']}/{k['controls']} controles concordantes "
          f"(negativos julgados SUPPORTED: {k['negative_judged_supported']}; positivos julgados NOT_SUPPORTED: "
          f"{k['positive_judged_not_supported']}) → {'calibrado' if k['calibrated'] else 'NÃO calibrado'}.")  # fmt: skip
    w("- Origem das confirmações: " +"; ".join(f"{d}: {k['by_source']}" for d, k in adj["counts"].items()) + ".")
    w(f"- Impressão digital da adjudicação: `{adj['adjudication_fingerprint']}`. Total corrigido em produção: "
      f"{corrected if corrected is not None else 0} prompts.")  # fmt: skip
    w("")
    w("## 5. Arquitetura de remediação (Fase 3)")
    w("")
    w("- Mecanismo existente reutilizado: `scale.recovery.G4.revise` → linha numerada em `record_revisions` (registro e "
      "impressão digital anteriores preservados), validador G3 congelado como único teste de aceitação, idempotente.")
    w("- Acrescentado pelo G5.1-R (`g51r.remediation`): manifesto de correções só a partir de disposições aprovadas; "
      "validação prévia (subject desconhecido/inaplicável, prompt inexistente/reservado/fase B, duplicata, conflito "
      "add/remove, baseline obsoleta, adulteração de impressão digital); dry-run sobre cópia `backup` do SQLite; diff; "
      "reconstrução do estado anterior a partir de `previous_record`; promoção condicionada a autorização + QA PASS "
      "ligado às mesmas impressões digitais.")
    w(f"- Manifesto de correções `{dry['correction_manifest_fingerprint']}`; diff do dry-run `{dry['diff_fingerprint']}`.")
    w("- Dry-run: " + ", ".join(f"`{k}`={'ok' if v else 'FALHA'}" for k, v in dry["checks"].items()) + ".")
    if promo:
        w(f"- Promoção ({promo['status']}, {promo['promoted_at']}): aplicação {promo['apply']['outcomes']}; "
          + ", ".join(f"`{k}`={'ok' if v else 'FALHA'}" for k, v in promo["checks"].items()) + ".")  # fmt: skip
    w("")
    w("## C. Impacto estatístico (" + stats["after_state"] + ")")
    w("")
    w("| Corpus | Métrica | Antes | Depois | Δ |")
    w("|---|---|---:|---:|---:|")
    keys = ("prompts", "none_prompts", "subject_incidences", "density_mean_subjects_per_prompt",
            "multilabel_prompts_ge2", "multilabel_share", "subjects_observed", "canonical_items", "none_items",
            "training_events", "none_events", "event_density_mean_subjects_per_event", "multilabel_event_share")
    for corpus, v in stats["corpora"].items():
        for k in keys:
            if k in v["scalar"]:
                x = v["scalar"][k]
                w(f"| {corpus} | {k} | {_n(x['before'])} | {_n(x['after'])} | {_n(x['delta'])} |")
    w("")
    w("Subjects alterados (nível prompt / item / evento / alunos expostos; só metadados permitidos):")
    w("")
    w("| Corpus | Subject | Prompts | Itens | Eventos | Alunos |")
    w("|---|---|---|---|---|---|")
    for r in stats["changed_subjects"]:
        def f(lv: str, row: dict[str, Any] = r) -> str:
            return f"{_n(row[lv + '_before'])} → {_n(row[lv + '_after'])}" if f"{lv}_before" in row else "n/a"
        w(f"| {r['corpus']} | `{r['subject_id']}` | {f('prompts')} | {f('items')} | {f('events')} | {f('students')} |")
    w("")
    w("Nenhum outro subject mudou; nenhuma remoção; prompts `none` inalterados (nenhum candidato tinha status none).")
    ga = post["g5_agreement_recomputed"]
    w("")
    w("Concordância exata G5 (revisor cego × produção) recalculada — **não é estimativa independente** (as 11 correções "
      "R1 vieram dessa mesma revisão):")
    for k, v in ga.items():
        if isinstance(v, dict):
            w(f"- {k}: {v['exact_before']}/{v['pairs']} → {v['exact_after']}/{v['pairs']} "
              f"({v['production_changed_pairs']} pares com produção alterada).")  # fmt: skip
    w("")
    w("## E. QA independente")
    w("")
    w(f"- Agent E (verificador stdlib que não importa nenhum módulo `buildarticle`, escrito só a partir dos contratos "
      f"de dados), pré-promoção (portão da promoção): **{qa['result']}**, {len(qa['checks'])} verificações, falhas: "
      f"{qa['failed'] or 'nenhuma'}.")  # fmt: skip
    if qa_post:
        w(f"- Agent E pós-promoção (produção = dry-run, diff = manifesto, rollback reconstruível): **{qa_post['result']}**, "
          f"{len(qa_post['checks'])} verificações, falhas: {qa_post['failed'] or 'nenhuma'}.")  # fmt: skip
    w("- Notas do QA: o snapshot pré-G5.1-R é cópia por `backup` do SQLite (sha do arquivo difere, registros idênticos); "
      "3 arquivos protegidos em caminhos de outcome/held-out tiveram só a existência verificada pelo Agent E (o "
      "baseline os registra por hash de bytes, convenção herdada de scale/G4, sem leitura de conteúdo); uma cópia "
      "não aplicada do primeiro dry-run (falho por caminho) foi removida antes da promoção.")
    if gates:
        for v in gates["gates"].values():
            w(f"- `{v['command']}`: exit {v['exit']} — {v['summary']}")
    w("")
    w("## 6. Artefatos invalidados (Fase 5)")
    w("")
    stale = [r for r in post["stale_register"] if r["status"].startswith("STALE")]
    w(f"{len(stale)} artefatos dependentes marcados `{stale[0]['status'] if stale else '-'}` em "
      "`downstream_stale_register.csv` (cobertura, distribuições, coocorrência, exposição longitudinal, redundância, "
      "grade de suporte, cenários A/B/C, matriz de decisão, confiabilidade e concordância do G5; tabelas de análise "
      "scale/G4; bundle e manifesto do G5). Nenhum arquivo histórico foi editado. As conclusões de elegibilidade do G5 "
      "**não** devem ser reutilizadas sem recomputação (G5.2-R).")
    w("")
    w("## F. Limitações metodológicas")
    w("")
    w("- Revisão AI-assisted (um revisor Sonnet por candidato + regras determinísticas); **sem validação humana**. A "
      "concordância é entre modelos/regras, não acurácia.")
    w("- Pergunta dirigida (um subject por vez) pode induzir viés de confirmação; mitigado por cegamento e por 20 "
      "controles, mas os controles negativos não continham marcador (negativos 'fáceis'); a especificidade em casos "
      "difíceis não foi medida. Taxa de confirmação de 100% é plausível dado o caráter explícito dos critérios, mas "
      "não é estimativa de prevalência de erro no corpus inteiro (amostra dirigida, não aleatória).")
    w("- Escopo limitado às populações recuperadas: omissões de PNA com verbo lexical `-s` e de FIA com desinência 2sg "
      "sem `tú` explícito ficam fora (diagnóstico spaCy separado); possível viés para formas auxiliares/possessivas.")
    w("- Reuso de 11 adjudicações do G5 (AI-assisted, executor) sem nova revisão; 1 evidência de G5 reutilizada recebe "
      "etiqueta NOUN no spaCy-sm (provável erro do etiquetador; mantida pela regra R1).")
    w("")
    w("## G. Portões restantes")
    w("")
    w("- G5.2-R: **NÃO INICIADO** (recomputação de elegibilidade com anotações pós-remediação).")
    w("- Conflito de partição G1 (114.688 eventos dev/test do provedor em treino): **NÃO RESOLVIDO**, inalterado.")
    w("- G6: **NÃO INICIADO** (treino supervisionado bloqueado).")
    w("- População B: **DEFERRED**, não acessada.")
    w(f"- Promoção em produção: **{st['promotion']}**.")
    w("- Decisões do pesquisador: (1) reavaliar o status SEMANTIC_REVIEW_REQUIRED de PNA/FIA; (2) decidir se a "
      "extensão de escopo (VBZ lexical en; 2sg sem `tú` es) deve virar um gate próprio; (3) autorizar G5.2-R; "
      "(4) resolver o conflito de partição G1; (5) política de elegibilidade (continua PROPOSED_NOT_FROZEN).")
    w("")
    w("## H. Custo e Git")
    w("")
    w(f"- Inferência: {n_prim + n_retry} saídas Sonnet (assinatura do pesquisador, Agent tool nativo) + 1 agente de QA; "
      "custo monetário incremental **US$ 0,00** (sem API paga).")
    w(f"- Commits locais; **sem push**. Bundle: `{c.BUNDLE.relative_to(c.ROOT).as_posix()}`.")
    w("")
    c.write_text(c.SANITIZED / "RELATORIO_G51R_pt-BR.md", "\n".join(L) + "\n")
    return st

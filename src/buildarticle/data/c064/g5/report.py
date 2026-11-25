"""Final G5 report in Brazilian Portuguese, generated only from the sanitized tables (no corpus text)."""

import csv
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import common as c

S = c.SANITIZED


def _rd(name: str) -> list[dict[str, str]]:
    with (S / name).open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _j(name: str) -> Any:
    return json.loads((S / name).read_text(encoding="utf-8"))


def pct(x: Any, d: int = 1) -> str:
    if x in (None, "NA", ""):
        return "NA"
    return f"{float(x) * 100:.{d}f}%".replace(".", ",")


def num(x: Any) -> str:
    if x in (None, "NA", ""):
        return "NA"
    return f"{int(float(x)):,}".replace(",", ".")


def flt(x: Any, d: int = 3) -> str:
    if x in (None, "NA", ""):
        return "NA"
    return f"{float(x):.{d}f}".replace(".", ",")


def ci(t: Any) -> str:
    if not t or t[0] is None:
        return "NA"
    return f"[{pct(t[0])}; {pct(t[1])}]"


def ci_dec(t: Any) -> str:
    if not t or t[0] is None:
        return "NA"
    return f"[{flt(t[0])}; {flt(t[1])}]"


def short(s: str) -> str:
    return s.split(".", 1)[1]


def build(meta: dict[str, Any]) -> str:
    base = _j("baseline_integrity.json")
    fp, inv, pa = base["fingerprints"], base["inventory"], base["partition_audit"]
    samp = _j("sampling_manifest.json")
    sem = _j("semantic_audit_aggregates.json")
    strata = {(x["corpus"], x["stratum"]): x for x in sem["strata"]}
    notes = _j("review_execution_notes.json")
    div = _rd("semantic_divergences_sanitized.csv")
    pat = _rd("semantic_pattern_exposure.csv")
    cov = _rd("subject_coverage.csv")
    covd = {r["subject_id"]: r for r in cov}
    dist = _j("distribution_summary.json")
    ex = {r["subject_id"]: r for r in _rd("student_subject_exposure_summary.csv")}
    tp = {r["subject_id"]: r for r in _rd("temporal_support.csv")}
    cc = {r["subject_id"]: r for r in _rd("exposure_concentration.csv")}
    hz = {r["subject_id"]: r for r in _rd("horizon_exposure_support.csv")}
    lmeta = _j("longitudinal_meta.json")
    flags = _rd("redundancy_flags.csv")
    spec = _j("incidence_spectrum.json")
    att = {r["subject_id"]: r for r in _rd("multilabel_attribution_risk.csv")}
    xc = _rd("cross_corpus_compatibility.csv")
    xcc = _j("cross_corpus_cooccurrence_comparison.json")
    scen = _j("proposed_eligibility_scenarios.json")
    sens = _rd("sensitivity_analysis.csv")
    dm = _rd("subject_decision_matrix.csv")
    ver = _j("independent_verification_summary.json")
    qa = meta.get("qa", {})
    L: list[str] = []
    w = L.append

    sA = strata[("SLAM", "A_probabilistic")]
    tA = strata[("STAPLE", "A_probabilistic")]
    status = meta["status"]
    w("# C0.6.4 / G5 — Confiabilidade, Cobertura e Elegibilidade de Subjects\n")
    w(f"Status geral: **{status['overall']}**. Política de subjects: **PROPOSED_NOT_FROZEN**. Status científico das "
      "anotações: AI_ASSISTED_ONLY. Fase B: DEFERRED. Nenhum modelo preditivo treinado, nenhum outcome lido.\n")

    # ------------------------------------------------------------------ A
    w("## A. Sumário executivo\n")
    sc = scen["scenarios"]
    w(f"- G5 concluído como **{status['overall']}** ({'; '.join(f'{k}: {v}' for k, v in status['subphases'].items())}).")
    w(f"- Linha de base G4 verificada: inventário idêntico ao esperado ({'sim' if inv['all_match'] else 'NÃO'}); "
      f"bundle G4 SHA-256 confere; taxonomia, protocolo e manifesto de produção recomputados.")
    w(f"- Revisão semântica cega (Sonnet, 324 prompts únicos, 0 retries, 0 falhas): concordância exata de conjunto "
      f"na amostra probabilística = {pct(sA['exact_set_agreement'])} SLAM {ci(sA['exact_set_agreement_ci95_wilson'])} e "
      f"{pct(tA['exact_set_agreement'])} STAPLE {ci(tA['exact_set_agreement_ci95_wilson'])}; Jaccard médio "
      f"{flt(sA['mean_jaccard'])} {ci_dec(sA['mean_jaccard_ci95_bootstrap'])} e {flt(tA['mean_jaccard'])} "
      f"{ci_dec(tA['mean_jaccard_ci95_bootstrap'])}. É concordância entre dois sistemas de IA, não acurácia.")
    w("- Dois defeitos sistemáticos confirmados pela adjudicação (assistida por IA): omissão de "
      "`person_number_agreement` em formas auxiliares do inglês (STAPLE) e omissão de `formal_informal_address` "
      "com possessivo/desinência de tú (SLAM). Ambos marcados SEMANTIC_REVIEW_REQUIRED; nenhuma correção aplicada.")
    w(f"- Discrepância de partição G1 confirmada: {num(pa['training_events_from_provider_dev_or_test'])} eventos de "
      "treino vêm dos arquivos dev/test do provedor. Treino supervisionado fica BLOQUEADO até decisão do pesquisador.")
    w("- Suporte longitudinal muito desigual: subjects de tempo verbal (past_simple, present_perfect, "
      "future_reference, past_imperfective) alcançam poucos alunos e são concentrados; `person_number_agreement` "
      "(es) contém quase todos os subjects verbais (redundância estrutural) e quase nenhum subject é rótulo único "
      "de um evento (risco de atribuição multilabel alto).")
    w(f"- Cenários propostos: permissivo {len(sc['A_permissive']['shared_candidates'])} compartilhados / "
      f"{len(sc['A_permissive']['training_candidates'])} de treino; intermediário "
      f"{len(sc['B_intermediate']['shared_candidates'])} / {len(sc['B_intermediate']['training_candidates'])}; "
      f"conservador {len(sc['C_conservative']['shared_candidates'])} / {len(sc['C_conservative']['training_candidates'])}. "
      "Recomendado: **intermediário**, como proposta não congelada.\n")

    # ------------------------------------------------------------------ B
    w("## B. Linha de base e integridade\n")
    w("| Item | Valor verificado |\n|---|---|")
    w(f"| HEAD no início | `{fp['head_commit'][:12]}` (commits G4 {c.G4_MANIFEST_COMMIT} e {c.G4_CODE_COMMIT} presentes: "
      f"{fp['g4_manifest_commit_present'] and fp['g4_code_commit_present']}) |")
    w(f"| Taxonomia | {c.TAXONOMY_VERSION}, SHA-256 `{c.TAXONOMY_SHA256}` (recomputado) |")
    w(f"| Protocolo de produção | `{fp['production_protocol_fingerprint']}` |")
    w(f"| Manifesto de produção | `{fp['production_manifest_fingerprint_recomputed']}` (recomputado = campo) |")
    w(f"| Bundle G4 | `{fp['g4_bundle_sha256']}` ({num(fp['g4_bundle_bytes'])} bytes) |")
    w(f"| Store de produção (só leitura) | `{fp['production_store_sha256'][:16]}…` (inalterado ao fim, verificação independente) |")
    a1, a2, tx = inv["actual"]["A1"], inv["actual"]["A2"], inv["actual"]["taxonomy"]
    w("\n| Inventário | Esperado | Verificado |\n|---|---|---|")
    for k, lab in (("validated_prompts", "A1 prompts válidos"), ("canonical_exercises", "A1 exercícios canônicos"),
                   ("training_events", "A1 eventos de treino"), ("training_students", "A1 alunos de treino"),
                   ("valid_none", "A1 none válidos"), ("quarantined", "A1 quarentenas")):
        w(f"| {lab} | {num(c.EXPECTED['A1'][k])} | {num(a1[k])} |")
    for k, lab in (("validated_prompts", "A2 prompts válidos"), ("canonical_exercises", "A2 exercícios canônicos"),
                   ("valid_none", "A2 none válidos"), ("quarantined", "A2 quarentenas")):
        w(f"| {lab} | {num(c.EXPECTED['A2'][k])} | {num(a2[k])} |")
    for k, lab in (("subjects_total", "IDs de subject"), ("conceptually_shared", "conceitualmente compartilhados"),
                   ("provisional_shared_candidates", "candidatos compartilhados provisórios"),
                   ("candidates_observed_in_both", "candidatos observados em ambos"), ("language_specific", "específicos do espanhol")):
        w(f"| {lab} | {c.EXPECTED['taxonomy'][k]} | {tx[k]} |")
    w(f"\nCandidato ausente em algum corpus: {', '.join(inv['candidates_absent_somewhere'])}. "
      "`attributive_adjective` está na taxonomia e fora dos 32 candidatos (verificado). Casos G4 conhecidos: "
      f"{inv['known_g4_cases']['count']} prompts distintos (13 reparos determinísticos, 3 reclassificações Haiku, 2 alertas). "
      "Anotação efetiva = registro de cache (a revisão versionada do alert-1 já aplicada; histórico preservado em "
      "`record_revisions`).\n")
    w("Fronteiras de dados: projeção allowlist dos eventos de treino (" + ", ".join(base["boundaries"]["event_projection_columns"]) +
      "); arquivos de outcome, validação e teste recusados por guarda de caminho; store aberto com `mode=ro`; "
      "nenhuma resposta, tradução de referência, histórico reservado ou anotação da fase B acessada; nenhum histórico "
      "STAPLE construído.\n")
    w("### B.1 Discrepância de partição G1 (achado metodológico)\n")
    w(f"- Eventos de treino por partição do provedor: {', '.join(f'{k} {num(v)}' for k, v in pa['training_events_by_provider_partition'].items())}. "
      f"Alegação histórica de 114.688 eventos: **{'confirmada' if pa['historical_claim_114688_verified'] else 'NÃO confirmada'}**.")
    w(f"- Todos os {num(pa['training_students_with_any_provider_dev_or_test_event'])} alunos de treino têm eventos em "
      "dev/test do provedor; em 0 alunos a ordem train→dev→test do provedor é violada: as partições do provedor são "
      "fatias cronológicas finais dos mesmos alunos.")
    w("- ADR-0014 (decisão 1): todas as partições oficiais de um aluno seguem o aluno; a partição oficial é metadado. "
      "Contrato G1 (Notion §9): não reclassificar como treino alunos/partições reservadas do provedor; reportar bloqueio "
      "em conflito. Os dois documentos divergem no nível de evento.")
    w("- Tratamento no G5: split inalterado; estatísticas descritivas no universo congelado (535.638 eventos) com visão "
      "de sensibilidade `original_split == train` (420.950 eventos) na tabela de exposição. "
      "**Bloqueio explícito: treino supervisionado BLOCKED até o pesquisador decidir a interpretação.**\n")

    # ------------------------------------------------------------------ C
    w("## C. Confiabilidade semântica\n")
    w(f"Plano amostral congelado antes de qualquer envio (fingerprint `{samp['sampling_manifest_fingerprint']}`, seed "
      f"{samp['seed']}). Amostra A: 100 prompts por corpus, uniforme sem reposição (probabilidade de inclusão "
      f"{flt(samp['samples']['A1']['A_probabilistic']['inclusion_probability'], 5)} SLAM e "
      f"{flt(samp['samples']['A2']['A_probabilistic']['inclusion_probability'], 5)} STAPLE), none válidos incluídos na população. "
      f"Amostra B dirigida: {samp['samples']['A1']['B_targeted']['n']} SLAM e {samp['samples']['A2']['B_targeted']['n']} "
      "STAPLE (riscos positivos + candidatos não anotados por heurística local documentada, raros, none, densidade "
      "extrema, construções descontínuas, evidência ambígua; disjunta de A e C). Amostra C: 18 casos G4 (4 SLAM, 14 STAPLE). "
      f"Pedidos únicos: {samp['unique_review_requests']}.\n")
    w("Lacunas da amostra B (não preenchidas artificialmente): nenhum candidato não anotado de `present_progressive` em SLAM "
      "(as 126 correspondências da heurística já estavam anotadas); nenhum positivo de `passive_voice` em SLAM; "
      "`formal_informal_address` e `gender_number_agreement` não se aplicam ao inglês.\n")
    w(f"Autorização: pedida explicitamente nesta execução e registrada (revisor alias sonnet, finalidade G5, ≤ 338 + 338, "
      f"US$ 0). Consumo: {notes['requested_outputs']['primary']} revisões primárias, {notes['requested_outputs']['retry']} "
      f"retries, total {notes['requested_outputs']['total']} de 676 (teto). Tokens reportados pelos workers: "
      f"{num(notes['worker_reported_tokens_total'])}. Identidade: auto-declarada `claude-sonnet-5-5`, não verificada pelo harness; "
      "mesma família de provedor do classificador Haiku (não é um fornecedor independente). Desvio de processo: "
      f"{notes['protocol_deviation']['batches_with_one_post_write_edit']} de 17 workers fizeram uma edição pós-escrita "
      "do próprio arquivo (10 reparos de JSON/esquema, 1 remoção de entrada ambígua); nenhuma saída adicional foi pedida.\n")
    w("### C.1 Amostra probabilística (base para estimativas por corpus)\n")
    w("| Métrica (concordância IA×IA) | SLAM (n=100) | STAPLE (n=100) |\n|---|---|---|")
    w(f"| Concordância exata de conjunto | {pct(sA['exact_set_agreement'])} {ci(sA['exact_set_agreement_ci95_wilson'])} | {pct(tA['exact_set_agreement'])} {ci(tA['exact_set_agreement_ci95_wilson'])} |")
    w(f"| Jaccard médio (bootstrap por prompt, 2.000) | {flt(sA['mean_jaccard'])} {ci_dec(sA['mean_jaccard_ci95_bootstrap'])} | {flt(tA['mean_jaccard'])} {ci_dec(tA['mean_jaccard_ci95_bootstrap'])} |")
    w(f"| Concordância positiva micro | {flt(sA['micro_positive_agreement'])} | {flt(tA['micro_positive_agreement'])} |")
    w(f"| Concordância positiva macro (subjects com suporte) | {flt(sA['macro_positive_agreement'])} ({sA['macro_subjects_with_support']}) | {flt(tA['macro_positive_agreement'])} ({tA['macro_subjects_with_support']}) |")
    w(f"| Rótulos de produção confirmados pelo revisor | {sA['labels_in_both']}/{sA['production_labels']} {ci(sA['production_labels_confirmed_ci95_wilson'])} | {tA['labels_in_both']}/{tA['production_labels']} {ci(tA['production_labels_confirmed_ci95_wilson'])} |")
    w(f"| Rótulos do revisor presentes na produção | {sA['labels_in_both']}/{sA['reviewer_labels']} {ci(sA['reviewer_relative_coverage_ci95_wilson'])} | {tA['labels_in_both']}/{tA['reviewer_labels']} {ci(tA['reviewer_relative_coverage_ci95_wilson'])} |")
    w(f"| Omissões / inclusões relativas ao revisor | {sA['reviewer_relative_omissions']} / {sA['reviewer_relative_inclusions']} | {tA['reviewer_relative_omissions']} / {tA['reviewer_relative_inclusions']} |")
    w(f"| Prompts com ambiguidade sinalizada | {pct(sA['ambiguity_rate'])} {ci(sA['ambiguity_rate_ci95_wilson'])} | {pct(tA['ambiguity_rate'])} {ci(tA['ambiguity_rate_ci95_wilson'])} |")
    w(f"| none: produção / revisor / ambos | {sA['production_none']} / {sA['reviewer_none']} / {sA['none_agreement']} | {tA['production_none']} / {tA['reviewer_none']} / {tA['none_agreement']} |")
    w("\nOs intervalos de proporções no nível de rótulo ignoram o agrupamento por prompt (otimistas); os do nível de prompt "
      "(exata, Jaccard) reamostram prompts.\n")
    w("### C.2 Estratos dirigido e de casos conhecidos (diagnósticos; sem estimativa de corpus)\n")
    w("| Corpus | Estrato | n | Exata | Jaccard médio | Divergências |\n|---|---|---|---|---|---|")
    for corp in ("SLAM", "STAPLE"):
        for st in ("B_targeted", "C_known_g4"):
            a = strata[(corp, st)]
            w(f"| {corp} | {st} | {a['n_prompts']} | {pct(a['exact_set_agreement'])} | {flt(a['mean_jaccard'])} | "
              f"{sum(a['divergences_deterministic'].values())} |")
    from collections import Counter

    adj = Counter(r["adjudication"] for r in div)
    w(f"\n### C.3 Adjudicação das {len(div)} divergências (executor, assistida por IA; não é ouro humano)\n")
    w("| Categoria | n |\n|---|---|")
    for k, v in sorted(adj.items(), key=lambda x: -x[1]):
        w(f"| {k} | {v} |")
    w("\nPadrões:\n")
    w("- **Omissão sistemática (STAPLE, en): `verb_forms.person_number_agreement`** não marcado quando a forma "
      "concordante é auxiliar (is/was/has/'s de progressivo, passiva, perfeito, going-to, existencial): 7 de 7 divergências "
      "deste subject, todas omissões; a definição congelada lista is/was/has e exclui apenas modais, infinitivos e particípios.")
    w("- **Omissão (SLAM, es): `pronouns.formal_informal_address`** com possessivo de tú, desinência verbal de tú ou "
      "imperativo de tú: 4 omissões; a definição congelada lista essas formas (p. ex. tienes, tu casa) como evidência explícita.")
    w("- `formulaic_expressions`: 1 inclusão indevida em SLAM (por favor dentro de frase, excluído pela definição), "
      "mesmo tipo do alert-1 do G4; 2 casos de fronteira em STAPLE. Sinal fraco, mas recorrente.")
    w("- 17 ambiguidades de fronteira (presente/pretérito homógrafos na 1ª pl., preposições locativas vs. de "
      "pertença/meio, quantificadores fora da lista, passiva estativa/eventiva) — refinamento de taxonomia, não erro.")
    w("- Exposição potencial dos padrões no corpus inteiro (heurística, limite superior, não erros confirmados):")
    for p in pat:
        extra = f"; só marcadores explícitos tu/tus/te/ti/contigo: {p['strict_marker_only_without_subject']}" if p["strict_marker_only_without_subject"] not in ("NA", "") else ""
        w(f"  - {p['pattern']}: {num(p['matching_without_subject'])} de {num(p['corpus_prompts'])} prompts "
          f"({pct(p['matching_without_subject_share_of_corpus'])}){extra}.")
    w("\nCorreções propostas (separadas, PROPOSED_NOT_APPLIED): `proposed_corrections_sanitized.csv`. Recomenda-se um "
      "gate de correção separado e autorizado, priorizando os dois padrões sistemáticos; nenhuma correção em massa no G5.\n")
    w("Limitações: revisor e classificador são modelos do mesmo provedor e compartilham as mesmas definições, o que "
      "pode inflar a concordância; ambos falham da mesma forma em casos que nenhum percebe; o executor que adjudicou "
      "também é um modelo de IA.\n")

    # ------------------------------------------------------------------ D
    w("## D. Cobertura dos 38 subjects\n")
    for corp, key in (("SLAM_prompt", "SLAM (prompt)"), ("SLAM_event", "SLAM (evento)"), ("STAPLE_prompt", "STAPLE (prompt)")):
        dd = dist[f"label_density_{corp}"]
        w(f"- Densidade de rótulos {key}: média {flt(dd['mean'], 2)}, mediana {flt(dd['q50'], 1)}, p90 {flt(dd['q90'], 1)}, "
          f"máx {flt(dd['q100'], 0)}; none {num(dd['valid_none'])}; rótulo único {pct(dd['single_label_share'])}; "
          f"multilabel {pct(dd['multilabel_share'])} (denominador {dd['denominator']}).")
    fs, ft = dist["subject_frequency_SLAM"], dist["subject_frequency_STAPLE"]
    w(f"- Concentração de frequência: Gini {flt(fs['gini_over_applicable_subjects'], 2)} (SLAM, 38 aplicáveis, 37 observados) "
      f"e {flt(ft['gini_over_applicable_subjects'], 2)} (STAPLE, 33 aplicáveis, 33 observados); top-5 subjects = "
      f"{pct(fs['top5_incidence_share'])} e {pct(ft['top5_incidence_share'])} das incidências (soma multilabel, não prompts únicos).")
    rep = dist["subjects_whose_importance_shifts_with_repetition"]["subjects"]
    up = [f"{short(x['subject_id'])} ×{flt(x['event_to_prompt_ratio'], 2)}" for x in rep if x["event_to_prompt_ratio"] >= 1.5]
    w(f"- Repetição de exercícios: prevalência por evento ≥ 1,5× a por prompt em {', '.join(up)}; {len(rep) - len(up)} "
      "subjects ficam ≤ 1/1,5× (aparecem em prompts pouco praticados, típicos de tempos verbais e orações complexas).\n")
    w("| Subject | Status SLAM | Prompts | Exerc. | Eventos | Alunos | Exclusivos (prompt) | Status STAPLE | Prompts STAPLE |\n|---|---|---|---|---|---|---|---|---|")
    for r in cov:
        w(f"| {r['subject_id']} | {r['slam_status']} | {num(r['slam_prompts'])} ({pct(r['slam_prompt_prevalence'])}) | "
          f"{num(r['slam_exercises'])} | {num(r['slam_events'])} ({pct(r['slam_event_prevalence'])}) | {num(r['slam_students'])} | "
          f"{num(r['slam_exclusive_prompts'])} | {r['staple_status']} | "
          f"{num(r['staple_prompts']) if r['applicable_en'] == 'true' else '—'} |")
    w("\nDenominadores: SLAM 5.098 prompts, 9.581 exercícios, 535.638 eventos, 1.815 alunos; STAPLE 5.000 prompts = "
      "5.000 exercícios (traduções aceitas não contam como exercícios). NOT_APPLICABLE ≠ zero observado.\n")

    # ------------------------------------------------------------------ E
    w("## E. Suporte longitudinal\n")
    ch = lmeta["chronology"]
    sd = lmeta["student_distribution"]
    w(f"- Ordem temporal: `original_event_order` do provedor; `days` nunca decresce ao longo dela ({ch['days_decreasing_along_order']} "
      f"violações); empates consecutivos de `days`: {num(ch['consecutive_equal_days_ties'])} ({pct(ch['tie_share_of_events'])} dos eventos), "
      "mantidos na ordem do arquivo; precisão de até 3 casas decimais de dia; 0 ausências; dia ativo = floor(days), sem data civil.")
    w(f"- Eventos por aluno: mediana {flt(sd['events_per_student']['q50'], 0)}, p10 {flt(sd['events_per_student']['q10'], 0)}, "
      f"p90 {flt(sd['events_per_student']['q90'], 0)}; exercícios distintos por aluno: mediana "
      f"{flt(sd['distinct_exercises_per_student']['q50'], 0)} (1.815 alunos).")
    w("- n[u,c] é contagem de exposição (não acertos, não domínio, não observações supervisionadas independentes).\n")
    w("| Subject | Alunos ≥1 | ≥2 | ≥5 | ≥10 | ≥20 | ≥3 dias | Mediana (expostos) | N_eff | Top10% | H10 c/ histórico |\n|---|---|---|---|---|---|---|---|---|---|---|")
    for s in [r["subject_id"] for r in cov]:
        e = ex[s]
        w(f"| {short(s)} | {num(e['students_ge_1_exposures'])} | {num(e['students_ge_2_exposures'])} | {num(e['students_ge_5_exposures'])} | "
          f"{num(e['students_ge_10_exposures'])} | {num(e['students_ge_20_exposures'])} | {num(tp[s]['students_ge_3_active_days'])} | "
          f"{flt(e['exposed_q50'], 0)} | {flt(cc[s]['n_eff_concentration'], 0)} | {pct(cc[s]['top10pct_students_share'], 0)} | "
          f"{num(hz[s]['H10_students_with_prior_and_future_exposure_position'])} |")
    lim = lmeta["large_count_limited_diversity"]
    w(f"\nSubjects com muitas exposições e pouca diversidade de alunos (≥ 1.000 exposições e top-10% ≥ 50% ou N_eff/expostos < 0,25): "
      f"{', '.join(short(x['subject_id']) for x in lim)}. N_eff é um índice de concentração, não tamanho amostral inferencial.")
    w("H = 1/5/10: contam-se apenas oportunidades futuras de exposição (posições cronológicas com exposição ao subject "
      "nas H posições seguintes; 'com histórico' exige exposição anterior). Não são alvos avaliáveis nem disponibilidade "
      "de outcome; nada sobre balanço de classes.\n")

    # ------------------------------------------------------------------ F
    w("## F. Redundância e risco de atribuição\n")
    slam_flags = [f for f in flags if f["level"] == "SLAM_prompt"]
    w(f"- Flags exploratórios (Jaccard ≥ 0,8/0,9, contenção ≥ 0,9/0,95): {len(flags)} pares no total (todos os níveis); "
      f"{len(slam_flags)} no nível de prompt SLAM. Colunas idênticas observadas: nenhuma (rank da matriz de incidência = "
      + ", ".join(f"{x['level']} {x['rank']}/{x['observed_columns']} observadas" for x in spec) + ").")
    w("- Contenção estrutural dominante: no espanhol quase todo subject verbal está contido em `person_number_agreement` "
      "(present_simple → Jaccard 0,80, contenção 1,00; copula_selection 0,999; subject_pronouns 0,993); "
      "`preposition_article_contraction` ⊂ `articles` (1,00); `copula_selection` ⊂ `present_simple` (0,97). "
      "No STAPLE: passive_voice ⊂ person_number_agreement (0,90) e conditional_hypothetical ⊂ subject_pronouns (0,94).")
    hi = [short(s) for s, r in att.items() if r["risk"] == "HIGH"]
    w(f"- Risco de atribuição multilabel ALTO (< 1% dos eventos com o subject como único rótulo) em {len(hi)} de 38 subjects: "
      f"{', '.join(hi)}. Um outcome de exercício com vários subjects não revela independentemente a competência em cada um; "
      "o G5 não duplica outcomes, não pondera igualmente, não escolhe o mais raro/frequente — a atribuição supervisionada é "
      "um gate metodológico separado.")
    w("- O rank completo da matriz de incidência não prova identificabilidade dos parâmetros do modelo logístico P.\n")

    # ------------------------------------------------------------------ G
    w("## G. Compatibilidade entre corpora\n")
    both = [r for r in xc if r["observed_in_both"] == "true"]
    w(f"- Observados em ambos: {len(both)} dos 33 subjects aplicáveis às duas línguas; candidatos compartilhados observados "
      f"em ambos: {sum(1 for r in both if r['shared_recommendation_candidate'] == 'true')}/32 (ausente: passive_voice em SLAM).")
    w(f"- Correlação de Pearson entre phi SLAM e phi STAPLE (pares definidos em ambos, n={xcc['pairs_defined_in_both']}): "
      f"{flt(xcc['pearson_phi_slam_vs_staple'], 2)}; pares com |Δphi| ≥ 0,3: {len(xcc['pairs_abs_phi_difference_ge_0_3'])}.")
    big = sorted((r for r in xc if r["staple_to_slam_prevalence_ratio"] not in ("NA", "")), key=lambda r: -float(r["staple_to_slam_prevalence_ratio"]))
    w("- Maiores razões de prevalência STAPLE/SLAM: " + ", ".join(f"{short(r['subject_id'])} ×{flt(r['staple_to_slam_prevalence_ratio'], 1)}" for r in big[:6]) +
      "; menores: " + ", ".join(f"{short(r['subject_id'])} ×{flt(r['staple_to_slam_prevalence_ratio'], 2)}" for r in big[-4:]) + ".")
    w("- Sem junção artificial entre corpora, sem históricos STAPLE, sem alegação de equivalência de dificuldade ou de "
      "transferência preditiva SLAM→STAPLE.\n")
    pv = covd["clause_structure.passive_voice"]
    pi = _j("passive_voice_investigation.json")
    w("### G.1 Investigação especial: passive_voice\n")
    w(f"1. Aplicabilidade linguística: es e en ({pv['cross_language_equivalence_status']}). 2. Frequência observada pós-G4: SLAM "
      f"{num(pv['slam_prompts'])} prompts / {num(pv['slam_events'])} eventos; STAPLE {num(pv['staple_prompts'])} prompts "
      f"({pct(pv['staple_prompt_prevalence'])}). 3. Omissão potencial: {pi['slam_unannotated_heuristic_matches']} prompts SLAM "
      f"batem a heurística ser + particípio sem anotação; dos {pi['slam_heuristic_candidates_reviewed']} revisados na amostra "
      f"dirigida, o revisor cego marcou passiva em {pi['slam_heuristic_candidates_reviewer_positive']} e ambiguidade em "
      f"{pi['slam_heuristic_candidates_reviewer_ambiguous']}. Em STAPLE, {pi['staple_reviewed_with_passive_either_side']} prompts "
      f"revisados com passiva em algum lado: {pi['staple_agreed']} concordantes, {pi['staple_production_only']} só na produção, "
      f"{pi['staple_reviewer_only']} só no revisor, {pi['staple_flagged_ambiguous']} sinalizados ambíguos (inclui o caso G4 "
      "estativo/eventivo, ainda sinalizado). 4. Suporte empírico de treino: zero; não pode ser candidato a treino "
      f"supervisionado só pela disponibilidade no STAPLE. 5. Banco: {num(pv['staple_exercises'])} exercícios STAPLE "
      "(BANK_ONLY nos três cenários). Permanece na taxonomia.\n")

    # ------------------------------------------------------------------ H
    w("## H. Cenários de elegibilidade\n")
    w("Grade de sensibilidade: alunos ≥ 25/50/100/200 × exposições por aluno ≥ 2/5/10 × dias ativos ≥ 2/3/5 × exercícios "
      f"STAPLE ≥ 10/25/50/100 = {len(sens)} combinações; monotonicidade verificada "
      f"({scen['monotonicity']['comparisons']} comparações, {scen['monotonicity']['violations']} violações). Cobertura por "
      "união sobre unidades únicas.\n")
    w("| Cenário | Limiares (alunos/exp./dias/STAPLE) | Gate semântico | Treino | CANDIDATE_SHARED | SLAM_ONLY | BANK_ONLY | REVIEW | INSUFF. | Cobertura de eventos (treino) | Cobertura STAPLE (compart.) |\n|---|---|---|---|---|---|---|---|---|---|---|")
    for n, v in sc.items():
        t = v["thresholds"]
        cnt = v["counts"]["shared_operational"]
        w(f"| {n} | {t['min_students']}/{t['min_exposures_per_student']}/{t['min_active_days']}/{t['min_staple_exercises']} | "
          f"{t['semantic_gate']}{'; ' + t['concentration_gate'] if t['concentration_gate'] else ''} | {len(v['training_candidates'])} | "
          f"{cnt.get('CANDIDATE_SHARED', 0)} | {cnt.get('CANDIDATE_SLAM_ONLY', 0)} | {cnt.get('BANK_ONLY', 0)} | "
          f"{cnt.get('SEMANTIC_REVIEW_REQUIRED', 0)} | {cnt.get('INSUFFICIENT_SUPPORT', 0)} | {pct(v['training_coverage']['event_coverage'])} | "
          f"{pct(v['shared_coverage']['staple_exercise_coverage'])} |")
    w("\nObservação: a cobertura de eventos por união fica perto de 93,5% em quase toda a grade (o teto é 93,6%, pois "
      "6,4% dos eventos são none), porque subjects de alta prevalência cobrem quase tudo; o que muda é o número e a "
      "diversidade de subjects. O degrau mais forte da grade é dias ativos ≥ 5 (com 100 alunos e ≥ 5 exposições: 27 → 21 "
      "subjects de treino).\n")
    for n, v in sc.items():
        w(f"- **{n}** — {v['rationale']}. Compartilhados: {', '.join(short(s) for s in v['shared_candidates']) or '—'}. "
          f"Só SLAM: {', '.join(short(s) for s in v['slam_only_candidates']) or '—'}. Só banco: {', '.join(short(s) for s in v['bank_only']) or '—'}. "
          f"Revisão semântica: {', '.join(short(s) for s in v['semantic_review_required']) or '—'}.")
    w("")

    # ------------------------------------------------------------------ I
    w("## I. Política recomendada (proposta, não congelada)\n")
    b = sc["B_intermediate"]
    w(f"Recomenda-se o **cenário intermediário** como base de discussão: {len(b['shared_candidates'])} subjects "
      f"CANDIDATE_SHARED, {len(b['slam_only_candidates'])} CANDIDATE_SLAM_ONLY, {len(b['bank_only'])} BANK_ONLY, "
      f"{b['counts']['shared_operational'].get('SEMANTIC_REVIEW_REQUIRED', 0)} SEMANTIC_REVIEW_REQUIRED (operacional) e "
      f"{b['counts']['shared_operational'].get('INSUFFICIENT_SUPPORT', 0)} INSUFFICIENT_SUPPORT. Razões: (i) fica no platô "
      "da grade, antes do degrau de dias ≥ 5; (ii) exige contato repetido em mais de uma sessão para ≥ 5,5% dos alunos; "
      "(iii) bloqueia os dois defeitos sistemáticos confirmados sem punir subjects por um caso isolado; (iv) mantém os "
      "subjects raros e específicos do espanhol visíveis com status explícito, sem exclusão automática nem fusão. "
      "O permissivo aceita subjects com suporte concentrado em poucos alunos (tempos verbais) e o conservador descarta "
      "subjects por preocupações de revisão baseadas em um único caso.\n")
    w("Condições: (1) resolver o bloqueio de partição G1; (2) decidir o método de atribuição multilabel; (3) verificar "
      "suporte de outcomes por subject em etapa própria; (4) corrigir ou aceitar formalmente os dois padrões sistemáticos; "
      "(5) aprovação explícita do pesquisador. Até lá: PROPOSED_NOT_FROZEN.\n")
    w("Matriz de decisão completa (38 subjects, eixos independentes, status por finalidade e cenário): "
      "`subject_decision_matrix.csv`. Resumo do cenário recomendado:\n")
    w("| Subject | Treino | Avaliação | Banco | Operacional |\n|---|---|---|---|---|")
    for r in dm:
        w(f"| {r['subject_id']} | {r['B_intermediate_supervised_training']} | {r['B_intermediate_predictive_evaluation']} | "
          f"{r['B_intermediate_recommendation_bank']} | {r['B_intermediate_shared_operational']} |")
    w("")

    # ------------------------------------------------------------------ J
    w("## J. Bloqueios metodológicos\n")
    for i, x in enumerate(meta["blockers"], 1):
        w(f"{i}. **{x['id']}** ({x['severity']}): {x['description']} — {x['resolution']}")
    w("")

    # ------------------------------------------------------------------ K
    w("## K. QA e reprodutibilidade\n")
    w(f"- Verificação independente (stdlib + SQLite só-leitura, lógica reescrita): {ver['passed']}/{ver['checks']} checagens "
      f"aprovadas ({', '.join(f'{k} {v}' for k, v in ver['by_group'].items())}).")
    w("- Não verificado independentemente: " + "; ".join(ver["not_independently_verified"]) + ".")
    for k in ("pytest", "ruff", "mypy", "uv_lock"):
        if k in qa:
            w(f"- {k}: {qa[k]}")
    w("- Testes G5 dedicados: tests/test_c064_g5.py (amostragem, Jaccard vazio, NA, aplicabilidade, fronteiras de dados, "
      "cobertura, eventos únicos, multilabel, concentração, zeros, empates, horizonte, coocorrência, colunas idênticas, "
      "monotonicidade, cobertura por união, autorização e orçamento de revisão, integridade).")
    w("- Reprodução offline: `python reproduce_offline.py` no bundle recomputa métricas de concordância, coberturas, "
      "contagens de cenários e checksums a partir dos agregados sanitizados; a recomputação a partir de dados brutos exige "
      "os artefatos restritos locais.\n")

    # ------------------------------------------------------------------ L
    w("## L. Decisões do pesquisador\n")
    for i, q in enumerate(meta["decisions"], 1):
        w(f"{i}. {q}")
    w("")
    w("## Z. PACOTE PARA REVISÃO DO CHATGPT\n")
    w(f"- ZIP: `{c.BUNDLE}` (tamanho, SHA-256 e número de membros ficam no manifesto `data/manifests/c064_g5_subject_eligibility_manifest.json` "
      "e no relatório final da execução, pois um arquivo não pode conter o próprio hash).")
    w(f"- Commit local do código: `{meta['code_commit']}`.")
    w(f"- Taxonomia: `{c.TAXONOMY_SHA256}`. Protocolo de produção: `{c.PRODUCTION_PROTOCOL_FP}`.")
    w(f"- Configuração G5: `{c.config_fingerprint()}`. Manifesto amostral: `{samp['sampling_manifest_fingerprint']}`.")
    w(f"- Consumo da revisão semântica: {notes['requested_outputs']['total']} saídas (324 primárias, 0 retries) de 676; US$ 0,00.")
    w("- Reprodução offline: ver `QA/offline_reproduction.json` e o relatório final.")
    w("- Limitações: AI_ASSISTED_ONLY; concordância IA×IA (mesma família de modelo) não é acurácia; adjudicação por IA; "
      "identidade de modelo auto-declarada; nenhum outcome inspecionado (suporte de outcome desconhecido); bloqueio de "
      "partição G1; risco de atribuição multilabel; política PROPOSED_NOT_FROZEN.")
    return "\n".join(L) + "\n"


BLOCKERS = [
    {"id": "G1_PARTITION_INTERPRETATION", "severity": "bloqueia treino supervisionado",
     "description": "114.688 eventos de treino (21,4%) vêm de dev/test do provedor; ADR-0014 os trata como treino, o contrato G1 proíbe reclassificar partições reservadas do provedor",
     "resolution": "pesquisador decide: manter ADR-0014 (535.638 eventos), restringir a original_split == train (420.950) ou tratar a cauda temporal separadamente; o split não foi alterado"},
    {"id": "MULTILABEL_ATTRIBUTION", "severity": "bloqueia atribuição supervisionada",
     "description": "a maioria dos subjects quase nunca é rótulo único de um evento; um outcome não identifica a competência em cada subject",
     "resolution": "gate metodológico próprio para escolher o método de atribuição (sem duplicação de outcomes)"},
    {"id": "SYSTEMATIC_ANNOTATION_DEFECTS", "severity": "bloqueia candidatura dos subjects afetados",
     "description": "omissão de person_number_agreement em auxiliares (STAPLE en) e de formal_informal_address com formas de tú (SLAM es)",
     "resolution": "gate de correção versionado e autorizado (G4.revise) ou aceitação documentada da limitação"},
    {"id": "OUTCOME_SUPPORT_UNVERIFIED", "severity": "condiciona elegibilidade",
     "description": "o G5 não leu outcomes; suporte de exposição não garante balanço de classes nem alvos avaliáveis",
     "resolution": "verificação de suporte de outcome por subject em etapa autorizada, sem otimizar limiares por outcome"},
    {"id": "PASSIVE_VOICE_NO_SLAM_SUPPORT", "severity": "limita o subject",
     "description": "0 prompts SLAM; 70 STAPLE",
     "resolution": "BANK_ONLY; não promover a treino sem suporte SLAM"},
]
DECISIONS = [
    "Aprovar (ou alterar) o cenário intermediário como política provisória — ou escolher outro cenário/limiares.",
    "Resolver a interpretação das partições do provedor (ADR-0014 vs. contrato G1) para o universo de treino.",
    "Autorizar um gate de correção para os dois padrões sistemáticos (person_number_agreement en; formal_informal_address es) ou aceitar a limitação.",
    "Escolher o método de atribuição multilabel para a etapa supervisionada.",
    "Decidir se subjects concentrados em poucos alunos (tempos verbais, present_perfect, future_reference) entram no treino.",
    "Confirmar o tratamento de passive_voice (BANK_ONLY) e de attributive_adjective (fora dos candidatos compartilhados).",
    "Decidir se a redundância estrutural com person_number_agreement (es) exige reagrupamento ou apenas sinalização.",
    "Decidir se o protocolo opcional de revisão humana deve ser executado antes do congelamento.",
    "Autorizar (ou não) a verificação de suporte de outcome por subject na próxima etapa.",
]


def write(code_commit: str, status: dict[str, Any], qa: dict[str, str], path: Path | None = None) -> Path:
    text = build({"code_commit": code_commit, "status": status, "qa": qa, "blockers": BLOCKERS, "decisions": DECISIONS})
    out = path or (S / "RELATORIO_G5_pt-BR.md")
    c.write_text(out, text)
    c.write_json(S / "methodological_blockers.json", {"blockers": BLOCKERS, "researcher_decisions": DECISIONS})
    return out

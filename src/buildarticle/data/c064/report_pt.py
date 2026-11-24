"""Final G0 report in Brazilian Portuguese, rendered from the audit tables and QA files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import docs_decision as dd
from buildarticle.data.c064 import master as ms
from buildarticle.data.c064.docs_build import md_table


def n(v: Any) -> str:
    return f"{int(v):,}".replace(",", ".")


def pct(v: float, d: int = 1) -> str:
    return f"{100 * v:.{d}f}%".replace(".", ",")


def _j(path: Path) -> dict[str, Any]:
    out: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return out


def render(out: Path, git_state: str) -> str:
    s = _j(out / "analysis/slam_census_summary.json")
    qa = _j(out / "audit/final_qa_verdict.json")
    orch = _j(out / "orchestration/agent_execution_manifest.json")
    census = {r["direction_id"]: r for r in ms.read_csv(out / "slam/direction_census.csv")}
    master = ms.master_rows(out)
    ranks = ms.read_csv(out / "analysis/candidate_rankings.csv")
    f = dd.facts(out)
    prov = ms.read_csv(out / "slam/prompt_provenance_by_direction.csv")
    hist = ms.read_csv(out / "longitudinal/history_distributions.csv")
    comp = ms.read_csv(out / "staple/slam_staple_compatibility.csv")
    bank = ms.read_csv(out / "staple/alternative_bank_feasibility.csv")
    staple = [r for r in ms.read_csv(out / "staple/staple_direction_summary.csv") if r["partition"] == "ALL"]
    sem = ms.read_csv(out / "provenance/track_semantics.csv")
    funnel = ms.read_csv(out / "slam/eligibility_funnel.csv")
    scen = [r for r in ms.read_csv(out / "longitudinal/minimum_history_scenarios.csv") if r["project_split"] == "all"]
    pt = s["per_track"]
    raw_total = sum(t["raw_blocks"] for t in pt.values())
    tok_total = sum(t["raw_token_lines"] for t in pt.values())
    el_total = sum(t["eligible_events"] for t in pt.values())
    listen_total = sum(int(census[d]["raw_records"]) for d in census if d.startswith("audio_"))
    obs = sum(int(r["unique_events"]) for r in prov if r["provenance_state"] == "observed_original")
    mis = sum(int(r["unique_events"]) for r in prov if r["provenance_state"] == "missing")

    def h(d: str, metric: str, col: str) -> str:
        return next(r[col] for r in hist if r["direction_id"] == d and r["project_split"] == "all" and r["metric"] == metric)

    sem_rows = [
        {"trilha": r["track"], "modalidade": r["exercise_modality"], "idioma estudado": r["language_studied"],
         "idioma conhecido (prompt)": r["language_known_or_interface_documented"],
         "enunciado real": r["actual_prompt_language"], "resposta real": r["actual_response_language"],
         "direção": r["direction_id"], "verificada por texto": r["direction_verified_by_text"]}
        for r in sem
    ]
    prov_rows = [
        {"direção": r["direction_id"], "trilha": r["track"], "modalidade": r["exercise_modality"],
         "estado": r["provenance_state"], "eventos únicos": r["unique_events"],
         "enunciados únicos": r["unique_prompt_texts_in_cell"]}
        for r in prov if int(r["unique_events"]) > 0
    ]
    state_rows = [
        {"estado": "observed_original", "eventos": obs},
        {"estado": "faithful_reconstruction", "eventos": 0},
        {"estado": "generated_translation", "eventos": 0},
        {"estado": "inferred_or_unverified", "eventos": 0},
        {"estado": "missing", "eventos": mis},
    ]
    mrows = [
        {"direção": m["actual_linguistic_direction"].split(" (")[0], "trilha": m["track_population"].split(" ")[0],
         "eventos brutos": m["raw_exercise_events"], "eventos elegíveis": m["eligible_exercise_events"],
         "taxa": pct(float(m["eligibility_rate"]), 0), "alunos elegíveis": m["eligible_students"],
         "exercícios canônicos": m["unique_canonical_exercises"], "enunciados autênticos únicos": m["unique_authentic_prompts"],
         "mediana eventos/aluno": m["median_events_per_student"], "mediana dias/aluno": m["median_observed_days_per_student"],
         "STAPLE compatível": m["compatible_staple_exercises"]}
        for m in master
    ]
    fun_rows: dict[str, dict[str, Any]] = {}
    for r in funnel:
        fun_rows.setdefault(f"{r['direction_id']} ({r['track']})", {})[r["stage"]] = r["events_remaining"]
    fun_tbl = [{"direção (trilha)": k, "registros brutos": v["total_raw_records"],
                "identidade do evento": v["passed_event_identity"], "direção": v["passed_direction"],
                "enunciado autêntico": v["passed_authentic_prompt"], "modalidade": v["passed_modality"],
                "cronologia": v["passed_chronology"], "outcome+aluno": v["passed_outcome_identity"],
                "elegíveis": v["final_eligible_events"]} for k, v in fun_rows.items()]
    dist_rows = [
        {"direção": d, "n alunos": h(d, "eligible_events_per_student", "n"),
         "eventos/aluno p25-mediana-p75-p90-máx": " / ".join(f"{float(h(d, 'eligible_events_per_student', c)):.0f}" for c in ("p25", "median", "p75", "p90", "max")),
         "dias observados/aluno p25-mediana-p75-p90-máx": " / ".join(f"{float(h(d, 'observed_days_per_student', c)):.0f}" for c in ("p25", "median", "p75", "p90", "max")),
         "mediana da extensão (dias)": f"{float(h(d, 'elapsed_history_days', 'median')):.1f}",
         "mediana do 1º dia elegível": h(d, "first_eligible_relative_day", "median"),
         "mediana enunciados únicos/aluno": h(d, "unique_prompts_per_student", "median")}
        for d in dd.TEXT
    ]
    scen_rows = [
        {"direção": r["direction_id"], "cenário": r["scenario"], "alunos mantidos": f"{r['students_retained']} ({r['student_retention_pct']}%)",
         "eventos mantidos": f"{r['events_retained']} ({r['event_retention_pct']}%)"}
        for r in scen
    ]
    comp_rows = [
        {"SLAM": r["slam_direction"], "STAPLE": r["staple_direction"], "direção exata": r["exact_direction_match"],
         "mesmo idioma do enunciado": r["same_prompt_language"], "mesmo idioma da resposta": r["same_response_language"],
         "exercícios compatíveis": r["compatible_exercise_count"]}
        for r in comp if r["slam_direction"] in dd.TEXT
    ]
    staple_rows = [
        {"par": r["pair"], "enunciados (exercícios canônicos)": r["canonical_exercises"],
         "traduções aceitas": r["accepted_translation_count"], "sem referência": r["missing_reference_count"]}
        for r in staple
    ]
    rank_rows = [
        {"critério": r["criterion"], "posição": r["rank"], "direção": r["direction"], "valor": r["value"], "nota": r["note"]}
        for r in ranks if r["rank"] != "n/a"
    ]
    impl_rows = [
        {"direção": d, "enunciados únicos a classificar (G2)": f[d]["unique_prompts"],
         "content keys do alvo de referência (C0.6.x)": f[d]["content_keys"],
         "exercícios canônicos": f[d]["canonical_items"]}
        for d in dd.TEXT
    ]
    agents = orch["agents"]
    ag_rows = [
        {"agente": a["agent"], "executor": a["executor"], "modelo (auto-relatado)": a.get("model_self_reported", "n/a"),
         "invocações": a["invocations"], "tokens do subagente": a.get("subagent_tokens", "n/a"), "estado": a["status"]}
        for a in agents
    ]
    return f"""# C0.6.4 / G0 — Auditoria de direção e elegibilidade: relatório final

## A. Status da execução

* **Git**: {git_state}. Nenhum push. O trabalho de G0 foi feito sobre o commit `8507625` (C0.6.3); os artefatos de auditoria são novos e foram commitados localmente após o QA.
* **Orquestração**: {orch['mechanism']}
{md_table(ag_rows)}
* **Datasets inspecionados**: SLAM 2018 (arquivos `20190204`, changelog 4.0; trilhas en_es, es_en, fr_en; **es_en sem arquivo de treino**) e STAPLE 2020 (en_hu, en_ja, en_ko, en_pt, en_vi; 60 arquivos, 40 conteúdos distintos).
* **Status da auditoria**: G0 **{qa['g0_status']}**. QA independente (A5): veredito **{qa['verdict']}** — {qa['metrics_agree']} de {qa['metrics_checked']} métricas concordam.
* **Testes**: {qa['tests_summary']}
* **Bloqueios**: {qa['blockers']}
* **Custo / chamadas**: 0 chamadas de rede ou de modelo de classificação, US$ 0, nenhum cache histórico modificado.

## B. Estrutura real dos datasets

* **Granularidade do SLAM**: {n(raw_total)} blocos (= tentativas de exercício) e {n(tok_total)} linhas de token. Um token **não** é um exercício: cada exercício tem 1–14 tokens e o `Y_error` é o máximo dos rótulos de token (contrato existente, não alterado).
* **Semântica das trilhas** (nome = idioma estudado + idioma do enunciado; **não** é idioma nativo — o campo `countries` é só país):
{md_table(sem_rows)}
* **Direções reais**: es>en (trilha en_es: 757.363 eventos de texto), en>es (es_en) e en>fr (fr_en). Cada direção ocorre em **uma única** trilha. `reverse_translate` (digitar) e `reverse_tap` (montar com peças) vão do idioma conhecido ao estudado; `listen` é transcrição de áudio no idioma estudado (sem enunciado textual; {n(listen_total)} eventos).
* **Contexto de aprendizagem ≠ direção**: a trilha en_es é de aprendizes de inglês cuja direção de exercício é espanhol→inglês; o nome da trilha foi usado só como hipótese, confirmada por contagem de palavras funcionais (`provenance/language_evidence.csv`).
* **Desfecho**: `Y_error` do exercício = max dos rótulos dos tokens (`parser.py:77-81`); ver `provenance/outcome_semantics.md` (efeito de comprimento, tokens não independentes).
* **STAPLE**: tarefa inglês→{{hu, ja, ko, pt, vi}}; um exercício canônico = um enunciado com dezenas a centenas de traduções aceitas ponderadas; sem alunos, datas ou outcomes. **Nenhum** par é es nem fr (idiomas verificados no texto).

## C. Proveniência dos enunciados

Os enunciados vêm da linha bruta `# prompt:` do SLAM (changelog 4.0: *"we now include the prompt that the student saw"*). O pipeline apenas copia o texto (`parser.py:235-241,369` → `pipeline.py:345` → `mapping.py:126-160` → `canonicalization.py:51`); nada foi traduzido ou gerado. C0.6/C0.6.3 rotularam a **referência-alvo** (tokens da resposta), não o enunciado.

{md_table(state_rows)}
{md_table(prov_rows)}
* Todo evento `reverse_*` (100%) tem enunciado observado; todo `listen` (100%) não tem enunciado textual — não existe áudio nem texto. `faithful_reconstruction`, `generated_translation` e `inferred_or_unverified` = 0 por construção (nenhum campo foi usado para reconstruir ou traduzir um enunciado).
* Exemplos reais com linhagem de campos: `provenance/provenance_examples.jsonl` (usuário redigido). Ex.: trilha en_es, linha 5 do arquivo `dev`: `# prompt:Hola, buenas tardes.` (idioma es) e tokens `Hello good afternoon` (idioma en) — a referência **não** é o enunciado.
* **Limitação residual**: a autenticidade do enunciado repousa na declaração do changelog do provedor; os arquivos não permitem prová-la de forma independente.
* **O classificador só-enunciado é viável com os dados disponíveis?** **Sim**, para as três direções textuais (Resultado A da especificação). Não é viável para `listen`.

## D. Censo quantitativo do SLAM

Total: {n(raw_total)} blocos → {n(el_total)} elegíveis ({pct(el_total / raw_total)}); a perda é inteira da escuta ({n(listen_total)}).
{md_table(mrows)}
* **Por trilha × modalidade × split original**: `slam/direction_track_modality_split.csv` (e por split de projeto em `..._project_split.csv`).
* **Reconciliação com números históricos**: eventos classificáveis por trilha×partição e o conjunto de hashes canônicos SLAM (27.558) são **idênticos** aos do mapa C0 (1.184.199 eventos, 0 divergências de hash); 27.558 + 5.000 (STAPLE en_pt) = 32.558. Os 22.484 *content keys* = {n(sum(int(f[d]['content_keys']) for d in dd.TEXT))} (SLAM, recomputado) + 5.000 (STAPLE). Os totais históricos são, portanto, reproduzidos exatamente; as diferenças entre eventos (1,18 mi), hashes canônicos (27.558), content keys (17.484) e enunciados únicos (4,5–5,4 mil por direção) são de **unidade de identidade**, não de dados faltantes ou de filtro.
* Um aviso metodológico: o hash canônico usa o enunciado **do evento**, não o modal do item; 252 itens têm mais de uma variante de enunciado.

## E. Funil de elegibilidade

{md_table(fun_tbl)}
Nenhuma outra exclusão ocorre: 0 eventos duplicados, 0 violações cronológicas, 0 outcomes estruturalmente inválidos, 0 alunos sem split. Os motivos (não exclusivos) são `missing_prompt` e `unsupported_modality`, que se **sobrepõem** em 100% da escuta (`slam/exclusion_reasons.csv`). Perdas por enunciado ausente ou não autenticado: apenas a escuta.

## F. Qualidade longitudinal

Unidade: dias relativos desde o início do aluno (sem datas absolutas); "dia observado" = `floor(days)` distinto.
{md_table(dist_rows)}
Cenários descritivos (não são limiares aprovados; todos os splits):
{md_table(scen_rows)}
* es>en e en>fr preservam trajetórias úteis (mediana de ~220–250 eventos e ~10–11 dias). **en>es** tem histórico curto (mediana {h('en>es', 'eligible_events_per_student', 'median')} eventos, {h('en>es', 'observed_days_per_student', 'median')} dias) e **começa no meio do curso** (arquivo de treino ausente; todos os alunos `history_complete=false`; mediana do primeiro dia elegível {h('en>es', 'first_eligible_relative_day', 'median')}).
* Heterogeneidade dentro de cada direção (modalidade, sessão `lesson`/`practice`/`test`, clientes, países): `longitudinal/track_population_comparison.csv`; não foi decidido se podem ser agregadas.
* Integridade de split: cada aluno em um único split, 0 eventos movidos, ordem cronológica preservada, `n_exercises` do split = contagem do censo para os 6.448 alunos; nenhum valor de outcome de validação/teste foi inspecionado.

## G. Compatibilidade com STAPLE

{md_table(staple_rows)}
{md_table(comp_rows)}
* **Não há correspondência exata**: o STAPLE só tem inglês→(hu, ja, ko, pt, vi). en>es e en>fr compartilham apenas o idioma do enunciado (resposta diferente ⇒ direção ordenada diferente). 0 exercícios compatíveis em todas as direções; es>en não compartilha nem o idioma do enunciado.
* **Banco alternativo (só viabilidade)**: usar os itens do próprio SLAM é plausível ({", ".join(f"{b['slam_direction']}: {n(b['distinct_exercises_with_authentic_prompt'])} enunciados" for b in bank)}), mas há uma única sequência de referência por item (sem conjunto de respostas aceitas), a maioria dos enunciados aparece em mais de um split de alunos ({", ".join(f"{b['slam_direction']}: {n(b['prompts_seen_by_students_in_more_than_one_project_split'])} de {n(b['distinct_exercises_with_authentic_prompt'])}" for b in bank)}), o que implica risco de exposição e vazamento e exigiria protocolo científico diferente. Nenhuma tradução foi gerada nem banco construído.
* **Resultado D aplica-se somente ao STAPLE**: nenhuma direção candidata tem simultaneamente enunciados autênticos e um banco STAPLE compatível.

## H. Comparação das direções candidatas

{md_table(rank_rows)}
1. **Maior volume bruto**: es>en (en_es) — 757.363 eventos de texto (1.054.368 contando escuta).
2. **Maior volume elegível**: es>en — 757.363.
3. **Maior população elegível**: en>es — 2.642 alunos (es>en: 2.593; en>fr: 1.213).
4. **Mais enunciados autênticos únicos**: es>en — 5.398.
5. **Históricos longitudinais mais fortes**: es>en (mediana 252 eventos / 11 dias), seguida de en>fr (222 / 10); en>es é fraca (30 / 3, meio de curso).
6. **Banco STAPLE compatível**: nenhuma.
7. **Direções viáveis na arquitetura só-enunciado**: es>en, en>es e en>fr (enunciados observados); `listen` inviável. A viabilidade do banco depende de decisão do pesquisador.

As respostas apontam direções diferentes (volume/prompts/histórico → es>en; alunos → en>es); não foi calculado score composto.

## I. Implicações para a C0.6.4

{md_table(impl_rows)}
A carga de classificação (G2) seria o número de enunciados únicos da direção escolhida (4,4–5,4 mil), menor que a carga baseada na referência-alvo; enunciados idênticos associados a exercícios diferentes poderiam compartilhar rótulos sem fundir exercícios (grupos auditados em `slam/prompt_deduplication_audit.csv`). Perde-se o fenômeno exclusivo do idioma-alvo da resposta. Não foi implementada arquitetura, alterada taxonomia nem resolvidas categorias universais/sobrepostas.

## J. Auditoria independente (A5)

{qa['a5_summary']}
Discrepâncias não resolvidas: {qa['unresolved']}. Riscos de integridade e limites de reprodutibilidade: `audit/discrepancies.md`, `audit/invariants_report.md`, `analysis/limitations.md`. A reprodução a partir das tabelas do bundle (`code/reproduce_offline.py`) é independente do corpus; recontar o corpus exige `datasets/` e o repositório.

## K. Informação necessária para a decisão G1

**Fatos verificados**: contagens acima; direções verificadas por texto; enunciados observados; STAPLE sem es/fr; reconciliação exata com a identidade histórica; integridade de split.
**Interpretações metodológicas**: o changelog garante que o prompt é o que o aluno viu; o contexto de aprendizagem não equivale à língua nativa; agregar lesson/practice/test e as duas modalidades de texto ainda é uma questão aberta.
**Incertezas**: aceitabilidade de um banco SLAM-interno; utilidade de históricos curtos e de meio de curso (en>es); licença do STAPLE (não consta localmente).
**Decisões reservadas ao pesquisador (G1)**: direção ordenada, trilha/população, modalidades e tipos de sessão, limiares de histórico, fonte do banco.

## L. Status dos gates

```text
G0 — {qa['g0_status']}
G1 — AWAITING RESEARCHER DECISION
G2 — NOT STARTED
G3 — NOT STARTED
```
M1, C1 e C2 não foram promovidos.

## Z. Pacote para revisão do ChatGPT

* ZIP: `data/reports/m1_1_c064_G0_DIRECTION_AUDIT_BUNDLE.zip` (caminho absoluto, tamanho exato e SHA-256 — que não podem estar dentro do próprio ZIP — constam da mensagem final de entrega e de `data/processed/m1_1_c064/bundle_verification.json`).
* Conteúdo: `README_FIRST.md`, `report.md`, `manifest.json`, `experiment_manifest.json`, `provenance/`, `slam/`, `longitudinal/`, `staple/`, `analysis/`, `orchestration/`, `audit/`, `code/` (código-fonte da auditoria, testes e `reproduce_offline.py`).
* Reprodutibilidade: (1) recomputar os resumos a partir das tabelas do pacote — possível sem os dados originais; (2) recontar o corpus — exige o repositório e `datasets/` (não incluídos). Ver `code/reproduction_instructions.md`.
* Limitações pendentes: `analysis/limitations.md` (autenticidade do enunciado depende do changelog do provedor; verificação de idioma por léxico; es_en sem treino; itens/enunciados compartilhados entre splits; licença do STAPLE desconhecida localmente).
"""

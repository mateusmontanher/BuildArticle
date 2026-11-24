# C0.6.4 / G0 — Auditoria de direção e elegibilidade: relatório final

## A. Status da execução

* **Git**: branch main, commit local de G0 após o QA (sem push); base 8507625. Nenhum push. O trabalho de G0 foi feito sobre o commit `8507625` (C0.6.3); os artefatos de auditoria são novos e foram commitados localmente após o QA.
* **Orquestração**: Native `Agent` tool (Claude Code subagents, run in background). The T3 Code MCP server `t3-code` was configured but failed to connect (InvalidHTTPResponse fetching http://127.0.0.1:3773), so `delegate_task`/T3 orchestration was unavailable and was not used. No model id or orchestration API was invented.

| agente | executor | modelo (auto-relatado) | invocações | tokens do subagente | estado |
|---|---|---|---|---|---|
| A1 Dataset Provenance & Schema | supervisor (not delegated) | n/a | 0 | n/a | complete |
| A2 SLAM Direction & Quantity Census | supervisor (not delegated) | n/a | 0 | n/a | complete |
| A3 Longitudinal History Audit | supervisor (not delegated) | n/a | 0 | n/a | complete |
| A4 STAPLE & Exercise Bank Compatibility | native Agent, subagent_type general-purpose, background | not verified (requested sonnet) | 1 | 145,354 | complete (inventory by agent; compatibility matrix and alternative bank by supervisor from A4 outputs) |
| A5 Independent Verification & QA | native Agent, subagent_type general-purpose, background | not verified (requested sonnet) | 1 | 392,405 | complete: PASS_WITH_NOTES |

* **Datasets inspecionados**: SLAM 2018 (arquivos `20190204`, changelog 4.0; trilhas en_es, es_en, fr_en; **es_en sem arquivo de treino**) e STAPLE 2020 (en_hu, en_ja, en_ko, en_pt, en_vi; 60 arquivos, 40 conteúdos distintos).
* **Status da auditoria**: G0 **COMPLETE**. QA independente (A5): veredito **PASS_WITH_NOTES** — 59 de 59 métricas concordam.
* **Testes**: ruff, mypy --strict (252 files) e lockfile OK; pytest 1160 passed (39 do C0.6.4); regeneração determinística confirmada
* **Bloqueios**: nenhum
* **Custo / chamadas**: 0 chamadas de rede ou de modelo de classificação, US$ 0, nenhum cache histórico modificado.

## B. Estrutura real dos datasets

* **Granularidade do SLAM**: 1.655.671 blocos (= tentativas de exercício) e 5.167.711 linhas de token. Um token **não** é um exercício: cada exercício tem 1–14 tokens e o `Y_error` é o máximo dos rótulos de token (contrato existente, não alterado).
* **Semântica das trilhas** (nome = idioma estudado + idioma do enunciado; **não** é idioma nativo — o campo `countries` é só país):

| trilha | modalidade | idioma estudado | idioma conhecido (prompt) | enunciado real | resposta real | direção | verificada por texto |
|---|---|---|---|---|---|---|---|
| en_es | reverse_translate | en | es | es | en | es>en | True |
| en_es | reverse_tap | en | es | es | en | es>en | True |
| en_es | listen | en | es | audio_en | en | audio_en>en | True |
| es_en | reverse_translate | es | en | en | es | en>es | True |
| es_en | reverse_tap | es | en | en | es | en>es | True |
| es_en | listen | es | en | audio_es | es | audio_es>es | True |
| fr_en | reverse_translate | fr | en | en | fr | en>fr | True |
| fr_en | reverse_tap | fr | en | en | fr | en>fr | True |
| fr_en | listen | fr | en | audio_fr | fr | audio_fr>fr | True |

* **Direções reais**: es>en (trilha en_es: 757.363 eventos de texto), en>es (es_en) e en>fr (fr_en). Cada direção ocorre em **uma única** trilha. `reverse_translate` (digitar) e `reverse_tap` (montar com peças) vão do idioma conhecido ao estudado; `listen` é transcrição de áudio no idioma estudado (sem enunciado textual; 471.472 eventos).
* **Contexto de aprendizagem ≠ direção**: a trilha en_es é de aprendizes de inglês cuja direção de exercício é espanhol→inglês; o nome da trilha foi usado só como hipótese, confirmada por contagem de palavras funcionais (`provenance/language_evidence.csv`).
* **Desfecho**: `Y_error` do exercício = max dos rótulos dos tokens (`parser.py:77-81`); ver `provenance/outcome_semantics.md` (efeito de comprimento, tokens não independentes).
* **STAPLE**: tarefa inglês→{hu, ja, ko, pt, vi}; um exercício canônico = um enunciado com dezenas a centenas de traduções aceitas ponderadas; sem alunos, datas ou outcomes. **Nenhum** par é es nem fr (idiomas verificados no texto).

## C. Proveniência dos enunciados

Os enunciados vêm da linha bruta `# prompt:` do SLAM (changelog 4.0: *"we now include the prompt that the student saw"*). O pipeline apenas copia o texto (`parser.py:235-241,369` → `pipeline.py:345` → `mapping.py:126-160` → `canonicalization.py:51`); nada foi traduzido ou gerado. C0.6/C0.6.3 rotularam a **referência-alvo** (tokens da resposta), não o enunciado.


| estado | eventos |
|---|---|
| observed_original | 1,184,199 |
| faithful_reconstruction | 0 |
| generated_translation | 0 |
| inferred_or_unverified | 0 |
| missing | 471,472 |


| direção | trilha | modalidade | estado | eventos únicos | enunciados únicos |
|---|---|---|---|---|---|
| audio_en>en | en_es | listen | missing | 297,005 | 0 |
| audio_es>es | es_en | listen | missing | 86,036 | 0 |
| audio_fr>fr | fr_en | listen | missing | 88,431 | 0 |
| en>es | es_en | reverse_tap | observed_original | 45,109 | 3,196 |
| en>es | es_en | reverse_translate | observed_original | 58,003 | 4,082 |
| en>fr | fr_en | reverse_tap | observed_original | 170,309 | 3,460 |
| en>fr | fr_en | reverse_translate | observed_original | 153,415 | 4,112 |
| es>en | en_es | reverse_tap | observed_original | 334,351 | 3,608 |
| es>en | en_es | reverse_translate | observed_original | 423,012 | 5,239 |

* Todo evento `reverse_*` (100%) tem enunciado observado; todo `listen` (100%) não tem enunciado textual — não existe áudio nem texto. `faithful_reconstruction`, `generated_translation` e `inferred_or_unverified` = 0 por construção (nenhum campo foi usado para reconstruir ou traduzir um enunciado).
* Exemplos reais com linhagem de campos: `provenance/provenance_examples.jsonl` (usuário redigido). Ex.: trilha en_es, linha 5 do arquivo `dev`: `# prompt:Hola, buenas tardes.` (idioma es) e tokens `Hello good afternoon` (idioma en) — a referência **não** é o enunciado.
* **Limitação residual**: a autenticidade do enunciado repousa na declaração do changelog do provedor; os arquivos não permitem prová-la de forma independente.
* **O classificador só-enunciado é viável com os dados disponíveis?** **Sim**, para as três direções textuais (Resultado A da especificação). Não é viável para `listen`.

## D. Censo quantitativo do SLAM

Total: 1.655.671 blocos → 1.184.199 elegíveis (71,5%); a perda é inteira da escuta (471.472).

| direção | trilha | eventos brutos | eventos elegíveis | taxa | alunos elegíveis | exercícios canônicos | enunciados autênticos únicos | mediana eventos/aluno | mediana dias/aluno | STAPLE compatível |
|---|---|---|---|---|---|---|---|---|---|---|
| audio_en>en | en_es | 297,005 | 0 | 0% | 0 | 0 | 0 | not_applicable | not_applicable | 0 |
| audio_es>es | es_en | 86,036 | 0 | 0% | 0 | 0 | 0 | not_applicable | not_applicable | 0 |
| audio_fr>fr | fr_en | 88,431 | 0 | 0% | 0 | 0 | 0 | not_applicable | not_applicable | 0 |
| en>es | es_en | 103,112 | 103,112 | 100% | 2,642 | 8,313 | 4,461 | 30 | 3 | 0 |
| en>fr | fr_en | 323,724 | 323,724 | 100% | 1,213 | 8,825 | 4,589 | 222 | 10 | 0 |
| es>en | en_es | 757,363 | 757,363 | 100% | 2,593 | 10,420 | 5,398 | 252 | 11 | 0 |

* **Por trilha × modalidade × split original**: `slam/direction_track_modality_split.csv` (e por split de projeto em `..._project_split.csv`).
* **Reconciliação com números históricos**: eventos classificáveis por trilha×partição e o conjunto de hashes canônicos SLAM (27.558) são **idênticos** aos do mapa C0 (1.184.199 eventos, 0 divergências de hash); 27.558 + 5.000 (STAPLE en_pt) = 32.558. Os 22.484 *content keys* = 17.484 (SLAM, recomputado) + 5.000 (STAPLE). Os totais históricos são, portanto, reproduzidos exatamente; as diferenças entre eventos (1,18 mi), hashes canônicos (27.558), content keys (17.484) e enunciados únicos (4,5–5,4 mil por direção) são de **unidade de identidade**, não de dados faltantes ou de filtro.
* Um aviso metodológico: o hash canônico usa o enunciado **do evento**, não o modal do item; 252 itens têm mais de uma variante de enunciado.

## E. Funil de elegibilidade


| direção (trilha) | registros brutos | identidade do evento | direção | enunciado autêntico | modalidade | cronologia | outcome+aluno | elegíveis |
|---|---|---|---|---|---|---|---|---|
| audio_en>en (en_es) | 297,005 | 297,005 | 297,005 | 0 | 0 | 0 | 0 | 0 |
| audio_es>es (es_en) | 86,036 | 86,036 | 86,036 | 0 | 0 | 0 | 0 | 0 |
| audio_fr>fr (fr_en) | 88,431 | 88,431 | 88,431 | 0 | 0 | 0 | 0 | 0 |
| en>es (es_en) | 103,112 | 103,112 | 103,112 | 103,112 | 103,112 | 103,112 | 103,112 | 103,112 |
| en>fr (fr_en) | 323,724 | 323,724 | 323,724 | 323,724 | 323,724 | 323,724 | 323,724 | 323,724 |
| es>en (en_es) | 757,363 | 757,363 | 757,363 | 757,363 | 757,363 | 757,363 | 757,363 | 757,363 |

Nenhuma outra exclusão ocorre: 0 eventos duplicados, 0 violações cronológicas, 0 outcomes estruturalmente inválidos, 0 alunos sem split. Os motivos (não exclusivos) são `missing_prompt` e `unsupported_modality`, que se **sobrepõem** em 100% da escuta (`slam/exclusion_reasons.csv`). Perdas por enunciado ausente ou não autenticado: apenas a escuta.

## F. Qualidade longitudinal

Unidade: dias relativos desde o início do aluno (sem datas absolutas); "dia observado" = `floor(days)` distinto.

| direção | n alunos | eventos/aluno p25-mediana-p75-p90-máx | dias observados/aluno p25-mediana-p75-p90-máx | mediana da extensão (dias) | mediana do 1º dia elegível | mediana enunciados únicos/aluno |
|---|---|---|---|---|---|---|
| es>en | 2,593 | 193 / 252 / 343 / 489 / 1818 | 7 / 11 / 16 / 21 / 30 | 15.6 | 0.016 | 231 |
| en>es | 2,642 | 21 / 30 / 46 / 73 / 420 | 2 / 3 / 5 / 6 / 13 | 3.5 | 9.451 | 29 |
| en>fr | 1,213 | 171 / 222 / 312 / 451 / 2107 | 6 / 10 / 15 / 20 / 30 | 14.1 | 0.005 | 187 |

Cenários descritivos (não são limiares aprovados; todos os splits):

| direção | cenário | alunos mantidos | eventos mantidos |
|---|---|---|---|
| es>en | min_events>=5 | 2593 (100.0%) | 757363 (100.0%) |
| es>en | min_events>=10 | 2593 (100.0%) | 757363 (100.0%) |
| es>en | min_events>=20 | 2593 (100.0%) | 757363 (100.0%) |
| es>en | min_events>=50 | 2589 (99.846%) | 757190 (99.977%) |
| es>en | min_events>=100 | 2515 (96.992%) | 751335 (99.204%) |
| es>en | min_observed_days>=2 | 2588 (99.807%) | 756544 (99.892%) |
| es>en | min_observed_days>=5 | 2358 (90.937%) | 712497 (94.076%) |
| es>en | min_observed_days>=10 | 1564 (60.316%) | 527331 (69.627%) |
| en>es | min_events>=5 | 2633 (99.659%) | 103085 (99.974%) |
| en>es | min_events>=10 | 2542 (96.215%) | 102400 (99.309%) |
| en>es | min_events>=20 | 2063 (78.085%) | 95230 (92.356%) |
| en>es | min_events>=50 | 572 (21.65%) | 48487 (47.024%) |
| en>es | min_events>=100 | 123 (4.656%) | 18325 (17.772%) |
| en>es | min_observed_days>=2 | 2431 (92.014%) | 98447 (95.476%) |
| en>es | min_observed_days>=5 | 724 (27.403%) | 43713 (42.394%) |
| en>es | min_observed_days>=10 | 12 (0.454%) | 1062 (1.03%) |
| en>fr | min_events>=5 | 1213 (100.0%) | 323724 (100.0%) |
| en>fr | min_events>=10 | 1213 (100.0%) | 323724 (100.0%) |
| en>fr | min_events>=20 | 1213 (100.0%) | 323724 (100.0%) |
| en>fr | min_events>=50 | 1194 (98.434%) | 322913 (99.749%) |
| en>fr | min_events>=100 | 1149 (94.724%) | 319621 (98.733%) |
| en>fr | min_observed_days>=2 | 1212 (99.918%) | 323591 (99.959%) |
| en>fr | min_observed_days>=5 | 1042 (85.903%) | 293895 (90.786%) |
| en>fr | min_observed_days>=10 | 667 (54.988%) | 217922 (67.317%) |

* es>en e en>fr preservam trajetórias úteis (mediana de ~220–250 eventos e ~10–11 dias). **en>es** tem histórico curto (mediana 30.0 eventos, 3.0 dias) e **começa no meio do curso** (arquivo de treino ausente; todos os alunos `history_complete=false`; mediana do primeiro dia elegível 9.451).
* Heterogeneidade dentro de cada direção (modalidade, sessão `lesson`/`practice`/`test`, clientes, países): `longitudinal/track_population_comparison.csv`; não foi decidido se podem ser agregadas.
* Integridade de split: cada aluno em um único split, 0 eventos movidos, ordem cronológica preservada, `n_exercises` do split = contagem do censo para os 6.448 alunos; nenhum valor de outcome de validação/teste foi inspecionado.

## G. Compatibilidade com STAPLE


| par | enunciados (exercícios canônicos) | traduções aceitas | sem referência |
|---|---|---|---|
| en_hu | 5,000 | 312,667 | 0 |
| en_ja | 3,500 | 1,193,853 | 0 |
| en_ko | 3,500 | 991,240 | 0 |
| en_pt | 5,000 | 654,625 | 0 |
| en_vi | 4,500 | 252,599 | 0 |


| SLAM | STAPLE | direção exata | mesmo idioma do enunciado | mesmo idioma da resposta | exercícios compatíveis |
|---|---|---|---|---|---|
| en>es | en>hu | false | true | false | 0 |
| en>es | en>ja | false | true | false | 0 |
| en>es | en>ko | false | true | false | 0 |
| en>es | en>pt | false | true | false | 0 |
| en>es | en>vi | false | true | false | 0 |
| en>fr | en>hu | false | true | false | 0 |
| en>fr | en>ja | false | true | false | 0 |
| en>fr | en>ko | false | true | false | 0 |
| en>fr | en>pt | false | true | false | 0 |
| en>fr | en>vi | false | true | false | 0 |
| es>en | en>hu | false | false | false | 0 |
| es>en | en>ja | false | false | false | 0 |
| es>en | en>ko | false | false | false | 0 |
| es>en | en>pt | false | false | false | 0 |
| es>en | en>vi | false | false | false | 0 |

* **Não há correspondência exata**: o STAPLE só tem inglês→(hu, ja, ko, pt, vi). en>es e en>fr compartilham apenas o idioma do enunciado (resposta diferente ⇒ direção ordenada diferente). 0 exercícios compatíveis em todas as direções; es>en não compartilha nem o idioma do enunciado.
* **Banco alternativo (só viabilidade)**: usar os itens do próprio SLAM é plausível (en>es: 4.461 enunciados, en>fr: 4.589 enunciados, es>en: 5.398 enunciados), mas há uma única sequência de referência por item (sem conjunto de respostas aceitas), a maioria dos enunciados aparece em mais de um split de alunos (en>es: 2.869 de 4.461, en>fr: 3.185 de 4.589, es>en: 3.971 de 5.398), o que implica risco de exposição e vazamento e exigiria protocolo científico diferente. Nenhuma tradução foi gerada nem banco construído.
* **Resultado D aplica-se somente ao STAPLE**: nenhuma direção candidata tem simultaneamente enunciados autênticos e um banco STAPLE compatível.

## H. Comparação das direções candidatas


| critério | posição | direção | valor | nota |
|---|---|---|---|---|
| 1_eligible_event_volume (PRIMARY) | 1 | es>en | 757,363 |  |
| 1_eligible_event_volume (PRIMARY) | 2 | en>fr | 323,724 |  |
| 1_eligible_event_volume (PRIMARY) | 3 | en>es | 103,112 |  |
| 2_eligible_students | 1 | en>es | 2,642 |  |
| 2_eligible_students | 2 | es>en | 2,593 |  |
| 2_eligible_students | 3 | en>fr | 1,213 |  |
| 3_unique_authentic_prompts | 1 | es>en | 5,398 |  |
| 3_unique_authentic_prompts | 2 | en>fr | 4,589 |  |
| 3_unique_authentic_prompts | 3 | en>es | 4,461 |  |
| 4a_longitudinal_median_eligible_events_per_student | 1 | es>en | 252 |  |
| 4a_longitudinal_median_eligible_events_per_student | 2 | en>fr | 222 |  |
| 4a_longitudinal_median_eligible_events_per_student | 3 | en>es | 30 |  |
| 4b_longitudinal_median_observed_days_per_student | 1 | es>en | 11 |  |
| 4b_longitudinal_median_observed_days_per_student | 2 | en>fr | 10 |  |
| 4b_longitudinal_median_observed_days_per_student | 3 | en>es | 3 |  |
| 5a_exercise_bank_compatible_staple_exercises | 1 | en>es | 0 | tie (all values equal) |
| 5a_exercise_bank_compatible_staple_exercises | 2 | en>fr | 0 | tie (all values equal) |
| 5a_exercise_bank_compatible_staple_exercises | 3 | es>en | 0 | tie (all values equal) |
| 5b_alternative_slam_bank_distinct_authentic_prompts | 1 | es>en | 5,398 |  |
| 5b_alternative_slam_bank_distinct_authentic_prompts | 2 | en>fr | 4,589 |  |
| 5b_alternative_slam_bank_distinct_authentic_prompts | 3 | en>es | 4,461 |  |

1. **Maior volume bruto**: es>en (en_es) — 757.363 eventos de texto (1.054.368 contando escuta).
2. **Maior volume elegível**: es>en — 757.363.
3. **Maior população elegível**: en>es — 2.642 alunos (es>en: 2.593; en>fr: 1.213).
4. **Mais enunciados autênticos únicos**: es>en — 5.398.
5. **Históricos longitudinais mais fortes**: es>en (mediana 252 eventos / 11 dias), seguida de en>fr (222 / 10); en>es é fraca (30 / 3, meio de curso).
6. **Banco STAPLE compatível**: nenhuma.
7. **Direções viáveis na arquitetura só-enunciado**: es>en, en>es e en>fr (enunciados observados); `listen` inviável. A viabilidade do banco depende de decisão do pesquisador.

As respostas apontam direções diferentes (volume/prompts/histórico → es>en; alunos → en>es); não foi calculado score composto.

## I. Implicações para a C0.6.4


| direção | enunciados únicos a classificar (G2) | content keys do alvo de referência (C0.6.x) | exercícios canônicos |
|---|---|---|---|
| es>en | 5,398 | 6,676 | 10,420 |
| en>es | 4,461 | 5,303 | 8,313 |
| en>fr | 4,589 | 5,505 | 8,825 |

A carga de classificação (G2) seria o número de enunciados únicos da direção escolhida (4,4–5,4 mil), menor que a carga baseada na referência-alvo; enunciados idênticos associados a exercícios diferentes poderiam compartilhar rótulos sem fundir exercícios (grupos auditados em `slam/prompt_deduplication_audit.csv`). Perde-se o fenômeno exclusivo do idioma-alvo da resposta. Não foi implementada arquitetura, alterada taxonomia nem resolvidas categorias universais/sobrepostas.

## J. Auditoria independente (A5)

O agente A5 reimplementou a contagem do zero (sem ler os módulos do supervisor) e comparou 59 grupos de métricas / 67.617 células: **0 discordâncias**; veredito `PASS_WITH_NOTES`. As diferenças de primeira passagem estavam todas no código do próprio A5 e foram resolvidas por um segundo método. As notas O1–O9 (resumo desatualizado, definições de `unique_canonical_items`/`unique_content_keys`, arquivos rastreados modificados, lista de mutação, histórico de es_en incompleto, etc.) foram tratadas ou divulgadas (`audit/discrepancies.md`).
Discrepâncias não resolvidas: nenhuma discrepância numérica; 1 grupo (`prompt_keys_with_more_than_one_reference`) e 2 zeros definicionais não foram recomputados pelo A5. Riscos de integridade e limites de reprodutibilidade: `audit/discrepancies.md`, `audit/invariants_report.md`, `analysis/limitations.md`. A reprodução a partir das tabelas do bundle (`code/reproduce_offline.py`) é independente do corpus; recontar o corpus exige `datasets/` e o repositório.

## K. Informação necessária para a decisão G1

**Fatos verificados**: contagens acima; direções verificadas por texto; enunciados observados; STAPLE sem es/fr; reconciliação exata com a identidade histórica; integridade de split.
**Interpretações metodológicas**: o changelog garante que o prompt é o que o aluno viu; o contexto de aprendizagem não equivale à língua nativa; agregar lesson/practice/test e as duas modalidades de texto ainda é uma questão aberta.
**Incertezas**: aceitabilidade de um banco SLAM-interno; utilidade de históricos curtos e de meio de curso (en>es); licença do STAPLE (não consta localmente).
**Decisões reservadas ao pesquisador (G1)**: direção ordenada, trilha/população, modalidades e tipos de sessão, limiares de histórico, fonte do banco.

## L. Status dos gates

```text
G0 — COMPLETE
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

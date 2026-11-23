# C0.6 — Rotulagem pedagógica direta por LLM (Haiku 5.5 sob supervisão do Sonnet 5.5)

**Status: PARCIAL, rótulos PROVISÓRIOS, sem gold humano.** Protocolos `c0.6-haiku-direct-v1` e `c0.6-haiku-direct-v2`, taxonomia `pedagogical-hierarchical-c0.5.2-v1` **inalterada** (11 domínios, 38 subdomínios, provisória). Jev V1–V4, caches, ledgers e relatórios anteriores não foram tocados (o banco de identidade só foi aberto em modo leitura; fila e resultados vivem em `data/processed/m1_1_c06/c06-queue.sqlite3`).

## 1. O que foi executado (e o que não foi)

| Passe | Protocolo | Itens | Execuções Haiku | Proveniência |
|---|---|---|---|---|
| `pilot-primary` | v1 | 201 (8 shards + 1 repetição de P105) | 9 | `haiku_primary` |
| `pilot-review` | v1 (instruções idênticas) | 40 difíceis, pré-selecionados | 2 | `haiku_independent_review` |
| `pilot-v2` | v2 | 65 (50 STAPLE + 15 SLAM difíceis) | 3 | `haiku_primary` |
| `pilot-v2-retest` | v2 | os mesmos 65, shards redistribuídos | 4 (3 + 1 repetição de 4 itens) | `haiku_independent_review` |
| `full-v2-pass1` | v2 | **200 chaves de conteúdo** (shards 0000–0003 de 450) | 4 | `haiku_primary` |

Total: **22 execuções Haiku**, 0 falhas permanentes, 0 limites de quota/taxa observados. `sonnet_adjudication`: **nenhum registro de rótulo foi escrito**; a adjudicação do Sonnet foi qualitativa (seção 6) e está documentada, não persistida como rótulo. `human_gold`: **não existe** e o código recusa escrevê-lo.

**Limitação de orquestração.** O servidor MCP `t3-code` (`http://127.0.0.1:3773`) falhou ao conectar (`InvalidHTTPResponse`) e `orchestrator_capabilities`/`delegate_task` não existiram nesta sessão. Usei o `Agent` nativo (`subagent_type=general-purpose`, `model=haiku`, `effort=high`, em primeiro plano). O ID de modelo **não pôde ser confirmado pelo harness**: cada worker se auto-reportou `claude-haiku-5-5`; o esforço `high` foi passado como parâmetro, sem verificação independente de que foi aplicado. Não houve substituição silenciosa de modelo; é a única evidência disponível.

**Cegueira a V3/V4.** Workers receberam só `item_id`, idiomas, modalidade, enunciado e uma referência (SLAM: tokens ordenados; STAPLE: uma tradução designada pela mesma regra do V4). Os rótulos V3/V4 ficaram em arquivo separado, e os workers foram instruídos a não abri-lo. Isto é uma barreira **processual**, não técnica; a evidência é que cada worker fez exatamente 4 chamadas de ferramenta (3 leituras + 1 escrita; 5 quando houve reescrita por truncamento) — compatível com não ter aberto outros arquivos. Nenhum spaCy, resultado, Y ou dado de aluno foi enviado.

## 2. Protocolo e esquema

Instruções congeladas: `configs/c06/worker-instructions-v1.md` e `-v2.md`; visão da taxonomia: `data/processed/m1_1_c06/taxonomy-worker-view.md` (gerada do JSON versionado). Saída: um JSON por linha com `classification_status` ∈ {`classified`, `ambiguous_requires_review`, `out_of_taxonomy`, `insufficient_source_evidence`}, `all_tags[]` (`subject_id` = ID de subdomínio real, `evidence_role`, `evidence_text` **verbatim** do enunciado/referência, `pedagogical_justification`, `evidence_strength` qualitativa), `candidate_subject_ids`, `uncertainties`, `out_of_taxonomy_candidate`. **Nunca** há confiança numérica (campo desconhecido = registro inválido).

Validação estrita em `c06.protocol.validate_record`: ID existente, evidência encontrada no papel declarado, coerência status↔conteúdo, sem duplicatas. Itens inválidos não são “consertados”: voltam para `failed_retryable` e são repetidos (máx. 2 tentativas). Ocorrências: 1/201 (v1) e 4/65 (v2, prefixo de domínio omitido), todas resolvidas na 2ª tentativa.

**v1 → v2 (por quê).** O v1 (com `weak`, sem teto) super-rotulou: STAPLE 4,52 tags/item (máx. 9), 17% das tags `weak`. O v2 acrescenta o teste do **erro concreto exigido** (“que forma/ordem/escolha errada um aprendiz sem essa competência poderia produzir nesta frase?”), foco em alvos de aprendizagem, máx. 5 tags, só `strong`/`moderate`, e “texto idêntico ⇒ rótulos idênticos”. O v2 foi desenhado **depois** de ver o v1 nos mesmos 201 itens ⇒ os resultados do v2 no piloto são *in-sample* para a calibração do prompt.

## 3. Resultados no piloto de 201 itens (concordância/cobertura/estabilidade — NÃO acurácia)

Amostra congelada C0.5.3 (`selection_sha256 eff00765…`): **sobre-representa falhas do V3**; as taxas brutas não são populacionais.

| Métrica | V3 | V4 | Haiku v1 |
|---|---|---|---|
| Classificados | 129/201 | 129/201 | **184/201** |
| Ambíguos | 56 | 63 | 1 |
| Fora da taxonomia | 16 | 9 | 14 |
| Insuficiente | 0 | 0 | 2 |
| Itens multilabel | 47 | 40 | 120 |
| Tags/item classificado | 1,51 | 1,40 | 2,63 (SLAM 1,93; STAPLE 4,52) |
| STAPLE classificados | 48/50 | 43/50 | 50/50 |

Haiku v1 × V3 (129 itens classificados em ambos): conjunto de subdomínios idêntico em **36** (28%); Jaccard médio **0,535**; ao menos 1 subdomínio em comum em 119. × V4: 39 idênticos, Jaccard 0,540. Dos 16 `out_of_taxonomy` do V3, o Haiku v1 classificou 9 e manteve 7 fora. Dos 56 ambíguos do V3: 46 classificados, 7 fora da taxonomia, 2 insuficientes, 1 ambíguo. **Ganho de cobertura não é evidência de correção.**

### Estabilidade (o achado mais importante)

| Medida | Resultado |
|---|---|
| Textos idênticos com hashes distintos (16 pares; modalidade difere): status+tags idênticos | Haiku v1 **9/16**; V3 14/16; V4 12/16 |
| Teste-reteste v1 (40 difíceis): mesmo status / conjunto idêntico / Jaccard | 39/40 · 14/40 (35%) · 0,741 (micro 0,70) |
| Teste-reteste v2 (65): mesmo status / conjunto idêntico / Jaccard | 63/65 · 23/65 (35%) · 0,604 (micro 0,546) |
| Teste-reteste v2 nos mesmos 40 difíceis | 38/40 · 13/40 · 0,524 |
| Itens v2 com ≥1 tag presente nos dois passes | 52/65 |

O **status** é estável (97–98%); o **conjunto exato de tags não** (um terço idêntico). O v2 não melhorou a reprodutibilidade (tem menos tags, então cada divergência pesa mais); melhorou a super-rotulagem.

### v1 × v2 nos 65 itens

Tags/item: STAPLE 4,52 → **1,86** (máx. 9 → 4); `weak` 35 → 0; Jaccard v1×v2 0,447. Concordância com V3/V4 (**não** é acurácia): Jaccard 0,35/0,37 (v1) → 0,41/0,43 (v2); conjuntos idênticos 2/4 → 8/10.

### Primeiro lote de produção (v2, passe único, fora da amostra de calibração)

200 chaves de conteúdo = **287 hashes canônicos**: 189 classificadas (94,5%), 9 fora da taxonomia (4,5%), 2 ambíguas (1%), 0 inválidas; tags/item 1,73 (SLAM 1,60; STAPLE 2,06); máx. 4. Candidatos de lacuna recorrentes (propostas, **não aprovadas**): “adjetivo predicativo após cópula” (3×), coordenação nominal/adjetival (3×), expressões temporais relativas, alomorfia a/an (fora de escopo por ortografia), advérbios de grau.

## 4. Revisão linguística e pedagógica (Sonnet; exemplos reais)

Formato: `id direção: prompt ⇒ referência | tags | disputa`. Abreviações: H1 = Haiku v1, H2 = v2, H2r = v2 reteste; subdomínios sem prefixo de domínio.

1. **P095** en>pt: *michael swam so quickly!* ⇒ *micael nadava bastante depressa!* | H1/rev/H2: `past_imperfective`; H2r: ambíguo; V3 `past_simple`; V4 ambíguo | O alvo usa imperfeito apesar do passado simples na fonte; o Haiku olha o alvo (provável melhoria sobre V3). Instável no reteste.
2. **P108** en>pt: *they speak chinese.* ⇒ *elas estão a falar chinês.* | H1 `present_progressive, person_number_agreement, subject_pronouns`; H2/H2r `present_progressive`; V3 `subject_pronouns, present_simple`; V4 ambíguo | Fonte no presente simples, alvo (pt-PT) com *estar a + infinitivo*: a competência exercida no alvo é progressivo. Haiku coerente, V3 julgou pela fonte.
3. **P109** en>pt: *they're looking at photos.* ⇒ *elas enxergam as fotografias.* | H1 5 tags; rev `articles, gender_number_agreement, person_number_agreement`; H2/H2r **ambíguo**; V3 `subject_pronouns, present_progressive`; V4 ambíguo | Fonte progressiva e alvo no presente simples: a abstenção do v2 é defensável; as tags do v1 mostram viés de presença.
4. **P119** en>pt: *you do not have the right to open this box.* ⇒ *não possuis direito de abrir essa caixa.* | H1 **9 tags**; H2/H2r `sentential_negation, formal_informal_address, verb_governed`; V3 `sentential_negation, formal_informal_address` | Melhor exemplo de super-rotulagem corrigida; o v2 coincide com o V3 e adiciona regência (*direito de*) com erro concreto plausível.
5. **P100** en>pt: *my mother is from england.* ⇒ *a minha mãe vem da inglaterra.* | H1 6 tags; rev 7; H2 `preposition_article_contraction`; H2r `+possessives`; V3 `possessives, place_time_direction, preposition_article_contraction` | Contração *de+a* é o alvo claro; possessivo é ruído/limite.
6. **P135** en>pt: *the senators are here today.* ⇒ *as senadoras estão aqui hoje.* | H1 5 tags; H2 `copula_auxiliary_selection`; **H2r `gender_number_agreement, copula_auxiliary_selection`**; V3 `plural_formation`; V4 `gender_number_agreement, person_number_agreement` | Disputa genuína: o gênero feminino (*senadoras*) é escolha real que a fonte inglesa não marca; o v2 a perdeu num dos passes. Exatamente o caso que a camada “estável × disputada” separa (estável = cópula *estar*).
7. **P122** en>pt: *thanks so much.* ⇒ *brigada de verdade.* | todos `formulaic_expressions` (V3/V4 também) | **Referência corrompida** (provável truncamento de *obrigada*): nenhum modelo sinalizou, e o v2 racionalizou “idiom fixo”. Risco de dados, não de rótulo.
8. **P111** en>pt: *my parents have stayed with us since friday.* ⇒ *meus pais estão com a gente desde sexta-feira.* | H1 5 tags sem tempo; H2 `place_time_direction`; V3 `present_perfect` | O mapeamento perfect→presente com *desde* é um alvo real que Haiku (v1 e v2) perdeu; o V3 acertou aqui.
9. **P093** en>pt: *sure, you can come to our party.* ⇒ *certamente, tu podes aparecer em nossa festa.* | H1 7 tags; H2 `modal_verbs, formal_informal_address, verb_governed`; V3 `modal_verbs, place_time_direction, preposition_article_contraction, formal_informal_address` | Escolha *tu/você* (`podes`) capturada por todos; v1 inflado.
10. **P003 / P022** es>en: *¿Sí o no?* ⇒ *Yes or no* (hashes distintos) | H1 `out_of_taxonomy` vs `insufficient_source_evidence`; V3/V4 ambíguo nos dois | Mesmo texto, dois rótulos: instabilidade pura entre workers/shards (e é o que a propagação por chave de conteúdo elimina).
11. **P149 / P151** en>fr: *Yes or no?* ⇒ *Oui ou non* | H1 `formulaic_expressions` vs `out_of_taxonomy`; V3/V4 ambíguo | Idem.
12. **P182 / P170** en>fr: *I eat.* ⇒ *Je mange* | H1 `present_simple, person_number_agreement`; V3 `person_number_agreement`; V4 `subject_pronouns` | V4 refletiu feature do spaCy (sujeito); o Haiku lista o tempo+concordância, defensáveis com o alvo.
13. **P185** en>fr: *I am sorry!* ⇒ *Je suis désolée* | H1 `person_number_agreement, gender_number_agreement`; V3 `formulaic_expressions`; V4 `formulaic_expressions, person_number_agreement` | O Haiku capta a concordância de gênero em *désolée* (real); omite a fórmula.
14. **P196/P197** en>fr: *Which one?* ⇒ *Lequel / Laquelle* | H1 `wh_questions` (P196 `strong`, P197 `weak`); P197 também H2/H2r `wh_questions`; V3 `out_of_taxonomy` nos dois | O V3 rejeitava; o Haiku encaixa em `questions.wh_questions` e escolhe o gênero (*lequel/laquelle*) — plausível, mas o gênero não foi rotulado.
15. **C000010** es>en: *El palacio es verde.* ⇒ *The palace is green* | H2 `out_of_taxonomy` (“adjetivo predicativo após cópula”); idem C000027/C000040 | Lacuna real da taxonomia (V3 também rejeitava); candidato a subdomínio futuro.
16. **C000016** es>en: *Nunca he comido tomate.* ⇒ *I have never eaten tomato* | H2 `present_perfect (strong), subject_pronouns` | Correto: pro-drop força o sujeito explícito em inglês.
17. **C000061** en>es: *She starts tomorrow.* ⇒ *Ella comienza mañana* | H2 **ambíguo** (presente para futuro agendado não cabe em `present_simple` nem `future_reference` pelas regras) | Abstenção justificada pelos limites da taxonomia.
18. **C000031 / C000002** en>es: *The rice is white.* ⇒ *El arroz es blanco*; *They are girls.* ⇒ *Ellas son niñas* | H2 `copula_auxiliary_selection (strong)` | Escolha *ser/estar* — exercida no alvo espanhol; o mesmo esquema deu `out_of_taxonomy` a *es>en* (cópula sem escolha no alvo inglês). Coerente com direção.

**Referências ruidosas observadas (STAPLE):** P122 (*brigada de verdade*), C000021 (*elas estão duas pessoas bastante diferentes*), C000013 (*estou a procura de*, sem acento). A normalização/curadoria do banco precisa ser considerada antes de confiar em qualquer rotulador.

## 5. Limitações e riscos (explícitos)

- **Sem gold humano.** Concordância com V3/V4 **não** é precisão/recall; nenhum F1 foi calculado nem deve ser citado.
- Reprodutibilidade de conjunto de tags é baixa (≈1/3 idêntico). Tags isoladas devem ser tratadas como **disputadas**.
- O v2 foi calibrado no piloto; o lote de produção só confirma cobertura/volume de tags, não correção.
- Cobertura do v2 no STAPLE (≈100% classificado) pode refletir **otimismo** (o Haiku raramente se abstém: 1% de ambíguos), não competência.
- Barreira de cegueira processual; modelo/esforço sem confirmação do harness; STAPLE avaliado só com a referência designada.
- Lacunas de taxonomia (vocabulário, cópula+adjetivo, coordenação, expressões temporais) ficam **fora** do catálogo; propostas apenas em `out_of_taxonomy_candidate`.

## 6. Procedimento de adjudicação (Sonnet) — aplicado e a aplicar

Gatilhos: registro inválido; ID/evidência inexistente; contradição; item com tags `disputed` (presentes em só 1 de 2 passes); status divergente entre passes; tag de subdomínio com frequência suspeita (ex.: `verb_forms.person_number_agreement` = 41% dos itens no v1); presença confundida com aplicabilidade; amostras de subdomínios e idiomas raros; referências suspeitas de corrupção. Passos: (1) reabrir enunciado, referência, definição/exclusões do subdomínio na taxonomia congelada — nunca escolher “quem deu mais tags”; (2) aplicar o teste do erro concreto; (3) em construção disputada, consultar referência linguística; (4) registrar decisão com `provenance=sonnet_adjudication` **apenas** quando o Sonnet produzir um rótulo; (5) nunca escrever `human_gold`. Aplicado aqui a 14 itens STAPLE com v1/v2/V3/V4 lado a lado e a 70 itens frescos do lote de produção; achados nas seções 3–5.

## 7. Progresso rumo ao corpus completo

| | Hashes canônicos | Chaves de conteúdo |
|---|---|---|
| Escopo (C0) | **32.558** (SLAM 27.558 + STAPLE en_pt 5.000) | **22.484** (SLAM 17.484 + STAPLE 5.000) |
| Classificados no lote de produção v2 (passe 1) | **287** (0,88%) | **200** (0,89%) |
| Pendentes na fila `full-v2-pass1` | ≈32.271 | **22.284** (446 shards de 50) |
| Ambíguos / falhos (produção) | 2 chaves / 0 | — |
| Rotulados exploratoriamente no piloto (v1, 201 hashes; 1 chave também no lote) | 201 | 185 |
| Já em cache Jev (V3 355, V4 201, flat 68) | preservados | — |

Cobertura do lote por trilha (hashes classificados/total): `en_es` 86/10.420, `fr_en` 149/17.138, `en_pt` (STAPLE) 52/5.000. Escuta (471.472 tentativas) e as demais trilhas STAPLE seguem fora do escopo. **Rótulos do lote são `single_pass_provisional`**; para virarem `stable_multi_pass` precisam de um 2º passe independente.

## 8. Veredito científico

**Medido:** cobertura bem maior que V3/V4 (91,5% vs 64,2% na amostra enviesada; 94,5% no lote aleatório); super-rotulagem do v1 corrigida pelo v2 (STAPLE 4,5 → 1,9 tags/item); status estável (97%); conjunto de tags pouco reprodutível (~35% idêntico, Jaccard 0,52–0,74); mais instável que o V3 em textos duplicados (9/16 vs 14/16); 0 falhas de infraestrutura; custo ≈ 2,7 mil tokens de subagente por chave em shards de 50.

**Interpretação incerta:** se os rótulos do Haiku são pedagogicamente melhores que os do Jev (vários exemplos sugerem que sim para alvo-vs-fonte e para o V4 “espelhando spaCy”, mas outros mostram perdas como P111/P135); se a abstenção rara é virtude ou viés.

**Recomendação:** **usável como preparação de dados *provisória***, não como verdade. Para o corpus completo: protocolo **v2 + dois passes independentes**, rótulos de camada `stable` como principais e `disputed` como candidatos, propagação por chave de conteúdo, taxonomia inalterada, e **antes de qualquer alegação** anotação humana cega dos 65 itens (`blind_human_review.csv`) mais uma amostra dos 200 do lote. Não usar tags para decidir nada em dados de teste final.

## 9. Retomada

Fila e checkpoint em `data/processed/m1_1_c06/` (`c06-queue.sqlite3`, `checkpoint-full-v2-pass1.json`). Estado dos itens persiste por passe. Para continuar: `python -m buildarticle.data.c06.cli materialize --shard 0004` → `claim --pass full-v2-pass1 --shard 0004` → worker Haiku (instruções v2) escreve `full-output/full-shard-0004.output.jsonl` → `ingest … --protocol c0.6-haiku-direct-v2 --usage-json subagent_tokens=N,duration_ms=M` → `export-full --passes full-v2-pass1 [full-v2-pass2]`. Em interrupção: `release --pass … --token T`. Detalhes em `docs/m1_1_c06_implementation.md`.

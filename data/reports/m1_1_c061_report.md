# C0.6.1 — Rotulagem pedagógica híbrida (Haiku + Jev V3 + Sonnet): relatório

Data: 23/11/2026. Taxonomia `pedagogical-hierarchical-c0.5.2-v1` (11 domínios / 38 subdomínios), inalterada.
**Não existe gold humano.** Concordância entre modelos não é acurácia; veredictos do Sonnet são adjudicação por IA.
**Nenhuma chamada Jev nova, nenhum gasto novo (US$ 0,00).** Fatos medidos e hipóteses estão separados em cada seção.

## A. Status da execução

| Item | Estado |
|---|---|
| Orquestração | T3 `delegate_task` indisponível (MCP `t3-code`: `InvalidHTTPResponse`). Usado o `Agent` nativo com `model=haiku`, `effort=high`, em primeiro plano. O ID `claude-haiku-5-5` é **autorrelatado** pelos workers; o harness não o confirmou, nem o esforço (**não verificado**). |
| Gate G0 (identidade) | Executado de forma exaustiva: 22.484 grupos, 0 falsos merges, 0 não resolvidos. |
| Gate G1 (segundo passe) | Executado: 4 shards Haiku, 200/200 chaves válidas, 0 falhas. |
| Gate G2 (roteamento) | Política implementada e congelada **antes** de qualquer comparação com Jev (SHA-256 `3be937a6…8c34`). |
| Gate G3 (Jev V3) | Somente cache. Pareamento: 69 observações (65 piloto + 4 produção). Pago: **pendente**, plano pronto, **não autorizado**. |
| Consolidação | Snapshot `c061-snapshot-v1` (265 unidades) + 28 casos / 58 tags adjudicados pelo Sonnet. |
| Testes | 1073 passam (1045 anteriores + 28 novos); ruff, mypy e `uv lock --check` limpos. |
| Commit | Local, sem push (hash no resumo final). |

Escopo e unidades: 32.558 hashes canônicos (SLAM 27.558 + STAPLE en_pt 5.000) = 22.484 chaves de conteúdo (17.484 + 5.000). Nada de G4 (expansão do corpus) foi iniciado.

## B. Gate G0 — Identidade hash canônico → chave de conteúdo

**Algoritmo recuperado** (`c06/corpus.py`): chave = SHA-256 de `[idioma-fonte, idioma-alvo, enunciado normalizado, texto de referência]`, onde, no SLAM, a referência é a lista ordenada de palavras unida por espaço e, no STAPLE, a tradução designada. A normalização do ledger C0 só aplica NFC e colapso de espaços (preserva maiúsculas e acentos). **A chave não inclui `exercise_type`.**

**Auditoria** (`c061/equivalence.py`): todos os 22.484 grupos foram inspecionados (não é amostragem), comparando os payloads canônicos do ledger (aberto só em leitura): idiomas, enunciado, tipo de referência, **tokens estruturados** (não a string unida), contexto de tarefa.

| Resultado | Grupos | Hashes |
|---|---|---|
| `singleton_no_merge` | 12.410 | 12.410 |
| `equivalent_modality_only` (merges válidos) | 10.074 | 20.148 |
| `invalid_merge` | 0 | 0 |
| `unresolved` | 0 | 0 |

- Todos os 10.074 merges são pares `reverse_tap` + `reverse_translate` que diferem **apenas** na modalidade. Colisões por fronteira de token (listas diferentes com a mesma string unida): 0.
- **Por que o merge é válido (regra R1):** a taxonomia congelada não tem subdomínio dependente de modalidade (ortografia/pronúncia estão fora do escopo por definição) e as instruções v2 dizem que digitar ou tocar blocos não muda as competências.
- **Checagem empírica** nos 16 pares do piloto (ambos os hashes rotulados separadamente pelo Haiku v1): conjuntos de tags idênticos em 10/16 (62,5%), Jaccard médio 0,740. Referência de ruído, v1 vs revisão independente no mesmo hash (40 itens): idêntico em 14/40 (35%), Jaccard 0,749. No V3, 15/16 pares idênticos (Jaccard 0,938). **Interpretação:** a divergência entre modalidades não é maior que o ruído de repetição; n=16 é pequeno e isso não prova equivalência, só falha em refutá-la.
- **Risco residual:** o worker vê apenas uma modalidade por chave (a do menor hash). Nos 200 itens de produção: 50 chaves foram mostradas como `reverse_tap`, 98 como `reverse_translate`, 52 STAPLE. Se a taxonomia ganhar subdomínios de ortografia, reauditar.
- **Consequência para a estimativa:** 22.484 chaves **mantidas**; fallback por hash individual: 0 hashes. G0 não bloqueia a propagação. Arquivos: `equivalence_audit.csv` (32.558 linhas) e `content_key_equivalence_manifest.json`.

Observação de nomenclatura: o rótulo de trilha `fr_en` herdado do C0.6 agrupa as direções en>fr e en>es. Os resultados abaixo usam a **direção** (en>es, en>fr, en>pt, es>en).

## C. Gate G1 — Segundo passe Haiku v2 (200 chaves de produção)

Execução: pass `full-v2-pass2`, mesmas 200 chaves do passe 1, **entradas idênticas byte a byte** (campos de evidência apenas; nenhum rótulo, resultado do passe 1 ou outcome), mesmas instruções v2 e taxonomia congeladas, shards re-sorteados por ordem salgada (`c061-pass2-order-v1`) para que nenhum worker veja os mesmos vizinhos. Cada worker fez exatamente 4 chamadas de ferramenta (3 leituras + 1 escrita). Resultado: 200/200 válidos, 0 inválidos, 0 faltantes. Passe 1 intocado.

**Estabilidade (acordo entre passes, n=200; a população é amostra aleatória uniforme, não a do piloto de 65):**

| Medida | Resultado |
|---|---|
| Status idêntico | 180/200 (90,0%) |
| Conjunto de tags idêntico (todos) | 95/200 (47,5%); status+tags 94/200 |
| Jaccard médio (todos) | 0,651 |
| Classificados nos dois passes | 175 |
| Tags idênticas entre esses 175 | 89/175 (50,9%) |
| Jaccard médio entre esses 175 | 0,710 |
| ≥1 tag em comum entre esses 175 | 163/175 (93,1%) |
| Transições de status | classified→classified 175; classified→out_of_taxonomy 8; classified→ambiguous 6; out_of_taxonomy→classified 3; ambiguous→classified 2; out_of_taxonomy→out_of_taxonomy 5; out_of_taxonomy→ambiguous 1 |

Volume de tags: passe 1 = 326 (1,63/item), passe 2 = 290 (1,45/item); comuns 230, só passe 1 = 96, só passe 2 = 60 (Jaccard micro 0,596). O passe 1 teve mais tags em 54 itens, o passe 2 em 26, iguais em 120. Força de evidência: passe 1 = 214 moderate / 112 strong; passe 2 = 182 / 108.

**Por estrato (tags idênticas / n; Jaccard médio):** SLAM 74/148 (0,670); STAPLE 21/52 (0,599). Direções: en>es 24/43 (0,727); es>en 33/56 (0,717); en>fr 17/49 (0,565); en>pt 21/52 (0,599). Comprimento da referência: ≤4 palavras 56/104; 5–6 palavras 34/78; ≥7 palavras 5/18 (a estabilidade cai com o comprimento). Modalidade mostrada: tap 26/50; typed 48/98.

**Reprodutibilidade por subdomínio** (tags observadas em qualquer passe; tag nos dois ÷ vistas): mais estáveis `modal_verbs` 10/10, `future_reference` 7/7, `comparison_degree` 7/7, `past_simple` 15/16, `wh_questions` 12/14, `copula_auxiliary_selection` 20/27. Menos estáveis: `gender_number_agreement` 0/8, `plural_formation` 0/3, `subject_pronouns` 5/17, `person_number_agreement` 6/19, `articles` 21/56.

**Spans de evidência:** 0 spans inválidos (a validação rejeita a saída). Das 230 tags comuns, 105 usam spans diferentes entre passes (mesma tag, evidência diferente).

**Comparação com o retest de 65 itens do piloto** (população diferente: calibrada in-sample, enviesada para falhas do V3): 23/65 idênticos (35,4%), Jaccard 0,616. A estabilidade de produção (47,5%) é maior, mas a diferença pode vir de comprimento e composição (74% dos 200 são SLAM), **não** da melhora do protocolo.

**O que isso significa e o que não significa:** uma tag em ambos os passes é mais reprodutível, não necessariamente correta; uma tag em um passe só é *disputada*, não falsa. Na adjudicação das disputas entre passes (16 tags em 10 itens), o Sonnet aceitou 14 e deixou 2 sem resolução; isso sugere que boa parte da instabilidade é **omissão** (recall) e não invenção, mas esse julgamento é do mesmo grupo de modelos e não é independente (ver seção F).

## D. Gate G2 — Política de roteamento seletivo

Política `c061-routing-v1`, configuração com hash `3be937a6a0273ebeb8bc13f653d42bc923606c6cd7ecfbd5d7009954600e8c34` em `routing_policy.json`, escrita antes de qualquer pareamento com o Jev. O código recusa comparar com o Jev se o arquivo não existir ou o hash divergir (teste automatizado). O roteador usa só saídas Haiku e o texto do item (nunca Jev, outcome ou futuro).

| Sinal | Tipo | Regra |
|---|---|---|
| `status_not_classified` | duro | qualquer passe ≠ `classified` |
| `evidence_span_invalid` | duro | span de evidência ausente no texto |
| `corrupted_text_signature` | duro | caractere U+FFFD ou dígito no enunciado/referência |
| `passes_status_differ` | duro | status diferente entre passes (requer 2 passes) |
| `passes_no_shared_tag` | duro | ambos classificados, sem tag comum (requer 2 passes) |
| `passes_tag_sets_differ` | brando | conjuntos diferentes com interseção (2 passes) |
| `many_tags` | brando | ≥4 tags |
| `short_reference` | brando | referência ≤2 palavras |
| `source_target_length_conflict` | brando | razão de palavras referência/enunciado fora de [0,4; 2,5] |
| `problem_prone_subject` | brando | `gender_number_agreement`, `plural_formation`, `present_perfect`, `formal_informal_address` (fixados a priori a partir do C0.6) |

Não implementado: "semelhante a falha sistemática prévia" (sem assinatura generalizável; não alegado).

**Controle aleatório:** de cada estrato `dataset|trilha` entre os itens de baixo risco, 25% (mínimo 1), ordenados por `sha256("c061-control-v1|chave")`. Probabilidade de inclusão registrada por item.

| Produção (200 chaves) | n |
|---|---|
| Risco duro | 37 |
| Risco brando | 89 |
| Baixo risco | 74 |
| Selecionados para revisão | 145 (126 sinalizados + 19 controles) = 72,5% |
| Controles | slam\|en_es 6/24 (p=0,25); slam\|fr_en 8/32 (p=0,25); staple\|en_pt 5/18 (p=0,278) |

Sinais mais frequentes: `passes_tag_sets_differ` 93, `problem_prone_subject` 26, `status_not_classified` 25, `passes_status_differ` 20, `short_reference` 15, `passes_no_shared_tag` 12, `many_tags` 1. **Limitação do desenho:** com a instabilidade medida em G1, o sinal entre passes marca quase metade do corpus, então com dois passes o roteador é pouco seletivo. Com **um passe só** (projeção para as chaves restantes, calculada nas 200 chaves usando só o passe 1): duro 11, brando 35, baixo risco 154, ou seja, 23% sinalizados (mais controles ≈ 43% revisados). O sinal `corrupted_text_signature` produz falso positivo: P126 foi sinalizado só por conter o dígito "30" legítimo (corrigir exigiria uma nova versão da política, não retocar a congelada).

## E. Verificação Jev (cache V3)

- **Cache verificado:** V3 = 355 hashes, V4 = 201, flat = 68 (os números do C0.6 estão corretos). As 355 linhas V3 passaram a verificação da chave de classificação (protocolo/taxonomia/versão recalculados pelo código congelado): 0 linhas rejeitadas. V4 e flat nunca são usados como V3.
- **Interseção real:** 69 observações pareadas: 65 do piloto (50 STAPLE, 15 SLAM; a população do piloto é enviesada para falhas do V3 e o prompt v2 foi calibrado nela) + **apenas 4 de produção** (4 hashes ↔ 4 chaves, todas SLAM). Os 200 itens de produção têm cobertura Jev de 2% (4/200), um número muito baixo para avaliar o roteador numa amostra aleatória. **Lacuna de evidência explícita.**
- Nenhum resultado Jev foi inventado: unidades sem linha V3 não entram no pareamento (teste automatizado).
- **Pago:** pendente. Dois planos preparados, **não autorizados** (ver H).

**Acordo Haiku v2 × Jev V3 (n=69 pares; acordo, não acurácia):**

| Medida | Haiku passe 1 | Haiku passe 2 |
|---|---|---|
| Classificados em ambos | 52/69 | 49/69 |
| Conjunto de tags idêntico | 10/52 (19,2%) | 8/49 (16,3%) |
| ≥1 tag em comum | 41/52 (78,8%) | 40/49 (81,6%) |
| Jaccard médio | 0,433 | 0,482 |
| Status (classificado vs não) divergente | 13/69 | 16/69 |

Transições (passe 1): Haiku classified→Jev classified 52; classified→Jev ambiguous 6; classified→Jev out_of_taxonomy 6; Haiku out_of_taxonomy→Jev out_of_taxonomy 4; Haiku ambiguous→Jev classified 1. **Tendências por tag (passe 1, 52 pares):** o Jev propõe sozinho `clause_structure.connectors` (7×), `noun_phrase.gender_number_agreement` (4×), `pronouns.subject_pronouns` (3×); o Haiku propõe sozinho `verb_forms.copula_auxiliary_selection` (6×) e `present_simple` (6× contra 1× do Jev). Portanto os desacordos são sistemáticos por subdomínio, não só ruído.

**Eficácia do roteamento contra o Jev em cache (censo do piloto, n=65, passe 1 vs Jev):**

| Faixa | n | Sem tag em comum | Jaccard médio (ambos classificados) | Qualquer divergência* |
|---|---|---|---|---|
| Duro | 14 | 4 (28,6%) | 0,208 | 9 (64,3%) |
| Brando | 37 | 6 (16,2%) | 0,386 | 33 (89,2%) |
| Baixo risco | 14 | 1 (7,1%) | 0,600 | 11 (78,6%) |

*divergência de status (classificado × não classificado) ou conjunto de tags diferente. A gravidade (sem tag comum, Jaccard) cai monotonicamente com o nível de risco, mas "qualquer divergência" é alta em todas as faixas (o baseline Haiku×Jev já diverge muito). Os 14 itens de baixo risco são censo, não amostra: 11/14 divergem de algum modo e 1/14 gravemente. **Não é possível estimar a taxa de divergência perdida em produção** (apenas 1 item de baixo risco de produção tem Jev). n=14, população enviesada e in-sample. Não se chama o roteador de detector de erro.

## F. Consolidação por tag e adjudicação Sonnet

**Estados de revisão por tag** (`review_status` é proveniência, nunca corretude; `classification_status` é mantido à parte):

| Estado | Regra |
|---|---|
| `cross_model_corroborated` | Haiku (≥1 passe) e Jev V3 propuseram |
| `interpass_stable` | nos dois passes Haiku, sem observação Jev conflitante |
| `disputed` | só um passe, ou Haiku-estável mas ausente do Jev classificado, ou só Jev |
| `adjudicated_provisional` | veredicto Sonnet accept/reject |
| `unresolved` | Sonnet manteve sem decisão |

Exemplo A,B,C (Haiku) × A,B,D (Jev): A e B corroboradas; C e D disputadas. Sem união, interseção ou voto automáticos. Jev classificado `ambiguous`/`out_of_taxonomy` não conta como ausência de tag. Cada tag guarda `proposed_by`, `first_pass_presence`, `second_pass_presence`, `jev_presence`, evidência, justificativa, `sonnet_verdict`, `review_status` e versões. Snapshot imutável `c061-snapshot-v1` (`consolidated_labels.jsonl`); os rótulos originais do C0–C0.6 não foram tocados.

| População (tags) | interpass_stable | cross_model_corroborated | disputed | adjudicated_provisional | unresolved |
|---|---|---|---|---|---|
| Produção (200 chaves, 386 tags) | 228 | 3 | 133 | 19 | 3 |
| Piloto (65 hashes, 180 tags) | 8 | 60 | 76 | 30 | 6 |

**Adjudicação Sonnet:** 28 casos selecionados por ordem salgada (`c061-adj-v1`): 14 com disputa Jev, 10 com disputa entre passes sem Jev, 4 com status divergente. Resultado em 58 tags disputadas: **44 accept, 5 reject, 9 unresolved**. Os 5 reject são todos tags apenas do Jev que seguiam o texto-fonte e não a referência (`present_progressive` P101, `plural_formation` P137, `present_simple` P108, `possessives` P118, `present_perfect` P111). **Viés declarado:** o adjudicador (Sonnet) aplica as regras "applies when" da taxonomia, que referenciam a *referência-alvo*, a mesma orientação das instruções do Haiku, e é da mesma família de modelos. Isso favorece o Haiku por construção e **não** é evidência de que o Haiku seja melhor. Verdicts em `adjudication_verdicts.json`.

## G. Achados quantitativos e limitações

1. **Cobertura (A):** produção passe 1 = 189 classified, 9 out_of_taxonomy, 2 ambiguous; passe 2 = 180 classified, 13 out_of_taxonomy, 7 ambiguous. Lacunas de taxonomia propostas pelos workers (não aplicadas; contagem de `out_of_taxonomy_candidate`): predicado adjetivo copular (3× no passe 1, ex. C000027), coordenação de substantivos/adjetivos (6 variantes de nome nos dois passes), gênero gramatical de substantivo (2× no passe 2, ex. C000045), tempo relativo ("tempo atrás"), intensificadores de grau, mais-que-perfeito (3× no passe 2).
2. **Estabilidade (B):** status 90%; tags exatas 47,5%; ≥1 tag comum 93% (entre classificados nos dois passes). Dois passes não resolvem a qualidade (ainda 133 tags disputadas em 200 itens).
3. **Cross-model (C):** Jev e Haiku concordam exatamente em ~1/5 dos itens e em ≥1 tag em ~4/5; divergem de forma sistemática por subdomínio.
4. **Roteamento (D):** separa gravidade, não presença de divergência; evidência fraca (n=14 baixo risco, população enviesada); com dois passes é pouco seletivo (72,5% selecionados).
5. **Limitações:** sem gold humano; Haiku autoidentificado; esforço `high` não verificável; adjudicação do Sonnet circular; piloto in-sample para v2; só 4 chaves de produção com Jev; amostra de 200 não representa tamanho de frase do corpus inteiro.

## H. Finanças, quota e retomada

- **Haiku (assinatura):** passe 2 = 4 workers, 525.450 `subagent_tokens`, 16 chamadas de ferramenta, 1.035.792 ms somados (≈17,3 min; ≈5,2 min de relógio com 4 em paralelo). Passe 1 (C0.6) = 535.255. Total Haiku do C0.6 + C0.6.1 = 26 execuções, 2.836.289 `subagent_tokens`. Sem erro de quota ou limite de taxa. Esse agregado do harness não separa entrada/saída e não converte em USD.
- **Jev:** cache hits = 69 observações pareadas; **novas requisições = 0; gasto novo = US$ 0,00; autorizado = nenhum**. O saldo de ≈US$ 4,80 relatado pelo pesquisador é contexto, **não** autorização (não foi tocado).
- **Planos de verificação paga (não autorizados; `budget_plan.json`):** custo observado V3 por item (355 itens, faturado): US$ 0,000235 em média (máx. US$ 0,00039), 1,93 requisições e 5.591 tokens de entrada por item.

| Plano | Itens (cache excluído) | Req. esperadas / máx. | Tokens in / out estimados | USD esperado | USD pessimista | Limite duro proposto | Fingerprint |
|---|---|---|---|---|---|---|---|
| A: roteados + controles | 142 (3 já em cache) | 273,6 / 284 | 793.992 / 83.401 | 0,0333 | 0,0868 | 0,10 | `b6d9df24…9270` |
| B: censo das 200 chaves | 196 (4 em cache) | 377,6 / 392 | 1.095.932 / 115.117 | 0,0460 | 0,1199 | 0,15 | `2b06c135…7307` |

Ordem: controles, depois risco duro por prioridade, depois brando, (B) depois baixo risco restante; empate por `sha256('c061-plan-order-v1|chave')`; hash canônico = menor hash da chave; parada ao primeiro item que estouraria o limite acumulado (reserva pior caso). Reserva pessimista usa os construtores V3 congelados. O plano B custa ~US$ 0,013 a mais que o A e dá um censo da avaliação do roteador (sem depender de amostragem de controles).
- **Extrapolação para o corpus restante (22.284 chaves; hipótese):** ao preço observado, V3 em tudo ≈ US$ 5,2 (acima de US$ 4,80); roteamento de passe único (~43% revisado) ≈ US$ 2,3; com dois passes (~72%) ≈ US$ 3,8, ambos esperados e sem reserva pessimista.
- **Checkpoints e retomada:** `data/processed/m1_1_c06/checkpoint-full-v2-pass2.json` (e `checkpoint-full-v2-pass1.json`); fila `data/processed/m1_1_c06/c06-queue.sqlite3`. Retomada: `python -m buildarticle.data.c061.cli status --pass full-v2-pass2`; `claim` → worker → `ingest`; em interrupção `release --pass … --token T`. Parar quando houver quota esgotada ou erro de limite, sem contorná-lo.

## I. Recomendação

- **Pronto para um piloto de verificação paga limitada: sim, condicionalmente.** Recomendo o plano B (≈ US$ 0,046 esperado, ≤ US$ 0,12 pessimista, teto proposto US$ 0,15), porque hoje só 4/200 chaves de produção têm Jev e é isso que impede avaliar o roteador numa amostra aleatória. Isso exige aprovação escrita do plano (fingerprint e teto), que **não foi dada**. Não executei nenhuma sonda.
- **Não pronto para processamento amplo (G4):** instabilidade ainda alta, 133 tags disputadas em 200 itens, roteador sem validação em população aleatória, lacunas na taxonomia, sem gold humano. Menor teste adicional que resolveria a dúvida central: o plano B mais anotação humana cega de ~65 itens (a planilha `blind_human_review.csv` do bundle C0.6 existe) para sair do círculo modelo-vs-modelo.
- Completude de implementação não é correção pedagógica. C1, C2 e M1 não foram marcados como concluídos.

## J. Casos diagnósticos reais (18)

Convenções: "Haiku P1/P2" = passe 1/2 (tags só pelo sufixo do ID, domínio entre parênteses quando ambíguo). Definições da taxonomia ("aplica-se quando") citadas resumidamente. Itens C0000NN são chaves de produção; PNNN são hashes do piloto.

**1. C000023 (acordo total).** SLAM en>fr, `reverse_tap`. Enunciado: *The bread and the wine*. Referência: *Le pain et le vin*. P1 = P2 = {articles ("et le vin")}. Jev V3 = {articles}. Acordo: articles em 3/3. Disputadas: nenhuma. Taxonomia: `determiners.articles` = escolha entre artigo e outro artigo/nenhum. Sonnet: concordo. Incerteza: o gênero de *pain*/*vin* não tem subdomínio próprio. Pergunta: `articles` basta ou deveria haver tag de gênero lexical?

**2. P120.** STAPLE en>pt, `translation`. *the movie is funnier than the book.* ⇒ *o filme está mais cômico do que o livro.* P1 = {comparison_degree, copula_auxiliary_selection}; P2 = {comparison_degree}; Jev = {comparison_degree}. Corroborada: comparison_degree. Disputada: copula_auxiliary_selection (só P1). Taxonomia: copula = contraste entre dois verbos "ser" ou auxiliares. Sonnet: accept (ser/estar é escolha real). Incerteza: a referência designada usa *está* onde *é* também seria aceito (STAPLE tem várias traduções aceitas). Pergunta: a tag deveria depender da tradução designada?

**3. P108 (desacordo total).** STAPLE en>pt. *they speak chinese.* ⇒ *elas estão a falar chinês.* P1 = P2 = {present_progressive}; Jev = {subject_pronouns, present_simple}; **sem tag em comum.** Sonnet: present_progressive accept (a referência é progressiva), present_simple reject (a referência não tem presente simples), subject_pronouns accept (they → elas/eles). Incerteza: enunciado em presente simples, referência em perífrase progressiva (qualidade da referência). Pergunta: deve a tag descrever a forma da referência ou a intenção do enunciado?

**4. P095 (não resolvido).** STAPLE en>pt. *michael swam so quickly!* ⇒ *micael nadava bastante depressa!* P1 = {past_imperfective}; P2 = *ambiguous_requires_review* ("imperfeito 'nadava' onde se esperava 'nadou'"); Jev = {past_simple}. Sonnet: ambas as tags `unresolved` (fonte = passado completo, referência = imperfectivo). Pergunta: a tag deve seguir a referência designada mesmo quando existem ~320 traduções aceitas?

**5. P111.** STAPLE en>pt. *my parents have stayed with us since friday.* ⇒ *meus pais estão com a gente desde sexta-feira.* P1 = {place_time_direction}; P2 = {place_time_direction, possessives}; Jev = {present_perfect}. Sonnet: place_time_direction e possessives accept; present_perfect reject (a referência está no presente). Incerteza: a tensão present-perfect (EN) → presente (PT) é pedagogicamente relevante e a taxonomia não tem rótulo para isso. Pergunta: vale um subdomínio de contraste de tempo verbal entre línguas?

**6. C000169 (disputa entre passes).** SLAM en>fr, `reverse_tap`. *We like all cats.* ⇒ *Nous aimons tous les chats.* P1 = {quantity_expressions ("tous les chats"), present_simple ("We like")}; P2 = {person_number_agreement ("Nous aimons"), articles}; **Jaccard 0**. Sem Jev. Sonnet: accept nas 4 (todas atendem "aplica-se quando"). Incerteza: 4 tags em 4 palavras podem ser super-rotulagem. Pergunta: o limite de 5 tags faz sentido para frases de 4 palavras?

**7. C000156.** SLAM en>es, `reverse_tap`. *It is absolutely impossible.* ⇒ *Es absolutamente imposible.* P1 = {copula_auxiliary_selection}; P2 = {subject_pronouns (evidência no enunciado)}. Sonnet: accept ambos (ser em vez de estar; omissão de *it*). Incerteza: evidência no papel `source_prompt` para uma decisão que ocorre na referência. Pergunta: o span na fonte é admissível para pro-drop?

**8. C000164 (espanhol tú/usted).** SLAM en>es, `reverse_translate`. *What are you seeing?* ⇒ *Qué estás viendo.* P1 = {present_progressive, wh_questions, formal_informal_address ("estás viendo")}; P2 = {present_progressive, wh_questions}. Taxonomia: formal_informal_address = escolher forma formal/informal ao se dirigir a alguém. Sonnet: accept (you → tú/usted; a referência fixa tú). Pergunta: *estás* basta como evidência de registro informal?

**9. C000176 (não resolvido; português).** STAPLE en>pt. *she finished work fifteen minutes ago.* ⇒ *ela acabou a atividade há quinze minutos atrás.* P1 = {past_simple, place_time_direction ("há quinze minutos")}; P2 = {past_simple}. Sonnet: place_time_direction `unresolved` (*há…atrás* não é preposição de tempo). O mesmo padrão em C000184 (es: *hace tres semanas*), onde numbers_dates_time foi aceito e place_time_direction ficou sem resolução. Pergunta: criar subdomínio para "tempo atrás" ou usar numbers_dates_time?

**10. C000045 (enunciado curto; transição de status).** SLAM en>fr, `reverse_translate`. *A boy* ⇒ *Un garçon.* P1 = {articles ("Un garçon")}; P2 = *out_of_taxonomy* ("Noun grammatical gender"); Jev V3 (hash em cache) = {articles}. Lacuna proposta: gênero gramatical de substantivo. Sonnet: lacuna real, `articles` plausível. Pergunta: este item deve ser `classified` ou `out_of_taxonomy`?

**11. P126 (falso positivo do roteador).** STAPLE en>pt. *we need exactly 30 feet of chain.* ⇒ *estamos a precisar de exactamente trinta pés de corrente.* P1 = {verb_governed, numbers_dates_time}; P2 idem; Jev = {numbers_dates_time, verb_governed}. **Acordo total**, mas o roteador marcou `corrupted_text_signature` (dígito "30"). Pergunta: dígitos devem ser sinal de corrupção?

**12. P173 / P162 (suspeita de merge indevido).** SLAM en>fr, mesma chave, modalidades diferentes. *The candy is red.* ⇒ *Le bonbon est rouge.* v1: P173 (`reverse_translate`) = {articles, gender_number_agreement, person_number_agreement}; P162 (`reverse_tap`) = {gender_number_agreement, person_number_agreement}; V3 de ambos = {articles}. Classificação do G0: `equivalent_modality_only`. Sonnet: a diferença (articles) está dentro do ruído de repetição (Jaccard 0,67). Pergunta: concorda em que modalidade não altera os sujeitos?

**13. P010 / P015 (equivalência ambígua).** SLAM es>en. *El interior* ⇒ *The inside.* v1: P010 (`reverse_translate`) = *out_of_taxonomy*; P015 (`reverse_tap`) = {articles}; V3 de ambos = `ambiguous_requires_review` sem tags. Mesmo texto, status diferentes; G0 não os separa. Pergunta: itens de uma só palavra em que o status depende do repouso do worker devem ser mantidos como hash individual?

**14. C000145 (acordo parcial; não adjudicado).** SLAM es>en, `reverse_tap`. *¿Dónde están los cocineros?* ⇒ *Where are the cooks.* P1 = {wh_questions ("Where are"), articles ("the cooks")}; P2 = {wh_questions}; Jev = {wh_questions}. Corroborada: wh_questions. Disputada: articles (só P1, Jev ausente). Fora da amostra de 28 casos adjudicados; leitura não vinculante do Sonnet: *the cooks* exige artigo, plausível. Pergunta: aceitar articles?

**15. C000159 (Jev ambíguo).** SLAM es>en, `reverse_translate`. *Ellos nadan.* ⇒ *They swim.* P1 = P2 = {present_simple ("They swim")}; Jev V3 = *ambiguous_requires_review* (sem tags). Divergência de status: Haiku classifica, Jev se abstém. Pergunta: abstenção do Jev é cautela útil ou perda de cobertura?

**16. P103 (corroboração parcial; português).** STAPLE en>pt. *yes, of course i will come.* ⇒ *sim, certamente chegarei.* P1 = {future_reference}; P2 = {future_reference, subject_pronouns ("i will come")}; Jev = {future_reference}. Corroborada: future_reference. Disputada: subject_pronouns (só P2). Sonnet: accept (omissão de *eu*, pro-drop). Incerteza: *chegarei* (chegar) não traduz *come*; referência lexicalmente frouxa. Pergunta: a tag subject_pronouns é válida quando a decisão é omitir?

**17. C000152 (não resolvido).** STAPLE en>pt. *i write in english.* ⇒ *anoto em inglês.* P1 = {present_simple ("anoto"), verb_governed ("anoto em")}; P2 = *ambiguous_requires_review* ("*em* não é regido pelo verbo nem local/tempo"). Sonnet: present_simple accept; verb_governed `unresolved`. Incerteza: *anotar* não é *escrever* (referência designada duvidosa). Pergunta: complemento de meio/língua entra em verb_governed?

**18. C000027 (lacuna de taxonomia; espanhol→inglês).** SLAM es>en, `reverse_translate`. *El avión es amarillo.* ⇒ *The aeroplane is yellow.* P1 = *out_of_taxonomy* ("Copular predicate adjective"); P2 = {person_number_agreement ("The aeroplane is")}. Sonnet: person_number_agreement accept com ressalva (fraca); a lacuna copular persiste (3 ocorrências em 200). Pergunta: adicionar subdomínio de predicado adjetivo copular?

## Z. Bundle de revisão

`C:\Users\leand\projects\BuildArticle\data\reports\m1_1_c061_REVIEW_BUNDLE.zip`. O tamanho e o SHA-256 são verificados após a construção e informados na resposta final (um relatório não pode conter o hash do ZIP que o contém). O `manifest.json` do ZIP lista o SHA-256 de cada membro.

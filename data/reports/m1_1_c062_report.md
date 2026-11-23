# C0.6.2 — Censo Jev V3 pago e benchmark de ensemble multilabel (relatório principal, pt-BR)

> Concordância entre modelos **não é** acurácia. Não há gabarito humano. Todo julgamento de Sonnet é `AI_ADJUDICATED_NOT_HUMAN_GOLD` (circular com o Haiku, não usado para ajustar nada).

## A. Status de execução
- Commit-base verificado: `6b72ede` (árvore limpa; só `SKILL.md` não rastreado). Commit local C0.6.2: pendente (ver resposta final). Não foi feito push.
- Itens: 200 chaves de conteúdo de produção, sem reamostragem. Jev: 196 classificações novas + 4 acertos de cache V3 reutilizados; **384 requisições** (limite 392), 0 falhas, 0 retentativas, 0 cobranças duplicadas.
- **Gasto real faturado: US$ 0.050538** (teto autorizado US$ 0,15; 33.7% do teto). Estimativa original: esperado US$ 0,0460, pessimista US$ 0,1199.
- Status técnico: concluído. Bloqueios: nenhum. Delegação T3 indisponível (t3-code falhou ao conectar); todo o trabalho foi feito na sessão principal.

## B. Integridade do experimento
- Fingerprint do Plano B reproduzido byte a byte a partir dos artefatos congelados: `2b06c1359744196b7545338f7280045cb3f989b8c6ba8dfb81eec6fa2b847307`; os 196 digests SHA-256 de requisição (domínio e pior caso do estágio 2) bateram; 200 chaves únicas, 200 hashes canônicos únicos; 4 chaves com V3 válido em cache e 196 novas.
- Modelo `jev-1.14.0` (preço US$ 42 por bilhão de tokens de entrada confirmado na página de modelos do provedor), protocolo `c0.5.2-jev-hier-choice-noul-v3`, taxonomia `pedagogical-hierarchical-c0.5.2-v1` (11 domínios, 38 subdomínios) e roteador `c061-routing-v1` (hash `3be937a6a0273ebe…`) inalterados.
- Passes Haiku preservados (protocolo `c0.6-haiku-direct-v2`): passe 1 189/200 classificados, 326 tags; passe 2 180/200, 290 tags; interseção exata 95/200. **Limitação mantida:** modelo e esforço do Haiku não foram verificados de forma independente pelo harness.
- Sem vazamento: o estado enviado ao Jev é `{task, prompt, target_reference}`; nenhum termo de Haiku/passe/tag aparece nas requisições; nenhum resultado de aluno ou evento futuro é usado. Caches C0–C0.6.1 intactos (o censo usou ledger e tabela de resultados próprios).

## C. Resultados Jev V3
- Cobertura: **155/200 classificados** (77.5%), 41 `ambiguous_requires_review`, 4 `out_of_taxonomy`; motivos de não classificação: {'domain_uncertain_noncandidate': 1, 'subdomain_uncertain': 33, 'no_subdomain_applies': 4, 'domain_uncertain': 7}.
- Tags: 251 (média 1.62 por item classificado). Por direção (itens, classificados, tags): {'en>es': (43, 34, 52), 'en>fr': (49, 39, 56), 'en>pt': (52, 48, 103), 'es>en': (56, 34, 40)}. Por dataset: {'slam': (148, 107, 148), 'staple': (52, 48, 103)}. Itens não classificados pelo Jev por idioma-alvo: {'en': '22/56', 'es': '9/43', 'fr': '10/49', 'pt': '4/52'} — a abstenção do Jev se concentra nos alvos em inglês (es>en, 39.3%), onde o fallback S5 mais atua.
- Distribuição de tags (top 10): person_number_agreement 32, articles 21, past_simple 15, wh_questions 14, possessives 14, gender_number_agreement 13, place_time_direction 10, verb_governed 9, adjective_placement 9, subject_pronouns 8.
- Custo: 384 requisições, 1,203,285 tokens de entrada, US$ 0.000258 por item novo; ver seção I.

## D. Comparação dos três classificadores (concordância, não acurácia)
Colunas: `exato (200)` = conjuntos idênticos sobre os 200 itens (não classificado = conjunto vazio); as demais usam só os itens classificados por ambos (`ambos`).

| par | exato (200) | n ambos classif. | exato (entre ambos) | ≥1 tag comum (entre ambos) | nenhuma tag comum (entre ambos) | status divergente (um classifica, outro não) | Jaccard médio (entre ambos) |
|---|---|---|---|---|---|---|---|
| Haiku1 × Haiku2 | 95 | 175 | 89 | 163 | 12 | 19 | 0.71 |
| Haiku1 × Jev | 42 | 151 | 35 | 120 | 31 | 42 | 0.477 |
| Haiku2 × Jev | 50 | 147 | 38 | 120 | 27 | 41 | 0.513 |

- Três conjuntos idênticos: 30/200 (25 não vazios); tag comum às três: 107/200. Gravidade contra o Jev (união Haiku vs Jev): {'S0_exact_agreement': 25, 'S0_both_abstain_or_unclassified': 5, 'S1_partial_overlap': 102, 'S2_no_shared_tag': 17, 'S3_status_conflict_haiku_not_classified': 11, 'S3_status_conflict_jev_not_classified': 40}.
- Nível de célula (item × subdomínio aplicável, 7,327 células): kappa Haiku1×Haiku2 0.7357; Haiku-união×Jev 0.5103; Haiku-interseção×Jev 0.5078.
- Discrepâncias por assunto (denominador = 200 itens, salvo GNA/pretérito perfeito): `person_number_agreement` Jev 32 vs Haiku-união 19; `present_simple` Haiku-união 45 vs Jev 4; `articles` Haiku-união 56 vs Jev 21; `copula_auxiliary_selection` Haiku-união 27 vs Jev 3; `gender_number_agreement` Jev 13 vs Haiku-união 8 (144 itens aplicáveis); `subject_pronouns` sobreposição 1 (Haiku-só 16, Jev-só 7); `present_perfect` 151 itens aplicáveis (pouco para concluir).

## E. Estratégias de ensemble (mesmos 200 itens)
Colunas de concordância: `exato/Jaccard médio` contra H1, H2, Jev sobre os 200 itens (vazio=vazio conta como igual); concordância com uma fonte é estruturalmente inflada quando a estratégia a copia (S4-final ⊆ positivos do Jev).

| estratégia | itens classificados | irresolvidos | tags | tags/item | concordância (exato/Jaccard) | sensibilidade (Jaccard) | custo estimado | principal limitação |
|---|---|---|---|---|---|---|---|---|
| S0a Haiku passe 1 | 189 | 11 | 326 | 1.725 | H1 200/1.0; H2 95/0.6512; Jev 42/0.3952 | troca Haiku 0.6512; sem Jev 1.0 | 200 passes Haiku (US$ não estimado); 0 classif. Jev (US$ 0.0) | uma realização; sem verificação |
| S0b Haiku passe 2 | 180 | 20 | 290 | 1.611 | H1 95/0.6512; H2 200/1.0; Jev 50/0.4372 | troca Haiku 0.6512; sem Jev 1.0 | 200 passes Haiku (US$ não estimado); 0 classif. Jev (US$ 0.0) | uma realização; sem verificação |
| S0c Jev V3 | 155 | 45 | 251 | 1.619 | H1 42/0.3952; H2 50/0.4372; Jev 200/1.0 | troca Haiku 1.0; sem Jev 0.225 | 0 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | 41 itens ambíguos + 4 fora da taxonomia |
| S1 interseção Haiku | 163 | 37 | 230 | 1.411 | H1 119/0.7358; H2 143/0.8217; Jev 56/0.4376 | troca Haiku 0.6512; sem Jev 1.0 | 400 passes Haiku (US$ não estimado); 0 classif. Jev (US$ 0.0) | descarta tags de um só passe; vazio se passes complementares |
| S2 união Haiku | 194 | 6 | 386 | 1.99 | H1 143/0.8712; H2 119/0.78; Jev 37/0.4016 | troca Haiku 0.6512; sem Jev 1.0 | 400 passes Haiku (US$ não estimado); 0 classif. Jev (US$ 0.0) | mais tags, inclui tags insuportadas (ex.: pares conflitantes) |
| S3 ≥2 de 3 | 174 | 26 | 273 | 1.569 | H1 125/0.7617; H2 148/0.8404; Jev 70/0.5389 | troca Haiku 0.6512; sem Jev 0.8775 | 400 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | dois votos Haiku correlacionados contam como 2 |
| S4 final (T1∪T2) | 131 | 69 | 169 | 1.29 | H1 56/0.4546; H2 73/0.5233; Jev 133/0.7725 | troca Haiku 0.8433; sem Jev 0.345 | 400 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | final ⊆ positivos do Jev; conservadorismo transferido para 'provisória' |
| S4 final+provisória | 177 | 23 | 341 | 1.927 | H1 83/0.6135; H2 94/0.6649; Jev 116/0.7546 | troca Haiku 0.81; sem Jev 0.6805 | 400 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | mistura evidência forte e fraca |
| S5a Jev-first/∩ | 182 | 18 | 281 | 1.544 | H1 62/0.5119; H2 72/0.5605; Jev 173/0.865 | troca Haiku 0.9067; sem Jev 0.5726 | 90 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | Jev supera tags Haiku-estáveis; herda tags Jev insuportadas |
| S5b Jev-first/∪ | 195 | 5 | 312 | 1.6 | H1 69/0.5544; H2 65/0.5397; Jev 160/0.8 | troca Haiku 0.9067; sem Jev 0.6016 | 90 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | máxima cobertura, mais ruído |
| S6 roteamento | 145 | 55 | 205 | 1.414 | H1 89/0.5696; H2 106/0.6383; Jev 105/0.6763 | troca Haiku 0.8433; sem Jev 0.55 | 400 passes Haiku (US$ não estimado); 145 classif. Jev (US$ 0.036871) | regimes de evidência misturados; recall do roteador limitado |
| S7 = S4 + flags | 131 | 69 | 169 | 1.29 | H1 56/0.4546; H2 73/0.5233; Jev 133/0.7725 | troca Haiku 0.8433; sem Jev 0.345 | 400 passes Haiku (US$ não estimado); 200 classif. Jev (US$ 0.050538) | relações exploratórias in-sample; não altera tags |

Contagens de tiers S4 (tags): {'T1_corroborated_stable': 126, 'T2_cross_model_partial': 43, 'T3n_haiku_stable_jev_rejected': 14, 'T3u_haiku_stable_jev_unassessed': 90, 'T4n_single_haiku_jev_rejected': 18, 'T4u_single_haiku_jev_unassessed': 95, 'T5_jev_only': 82}. S3 em limiares alternativos: ≥1 → 468 tags/195 itens; ≥3 → 126/107. S5c tem o mesmo conjunto final de S5a (difere só nas tags disputadas preservadas).

## F. Variância, estabilidade e sensibilidade
- **Medido:** reprodutibilidade real passe-a-passe do Haiku (95/200 idênticos; Jaccard 0.6512); determinismo de todos os agregadores (testes); sensibilidades por perturbação: usar só o passe 1 versus só o passe 2 com o Jev fixo (S1 0.6512; S3 0.6512; S4-final 0.8433; S5a 0.9067; S6 0.8433); remover o Jev (S3 0.8775; S4-final 0.345; S5a 0.5726; S6 0.55); remover H1/H2 (`stability_sensitivity.csv`).
- **Não medido:** teste–reteste do ensemble (exigiria novas realizações independentes de Haiku **e** Jev); a variabilidade própria do Jev (uma única execução por item); estabilidade sob mudança de prompt/taxonomia.
- O ganho de sensibilidade de S4/S5 (≈0,84–0,91 vs 0,65 do Haiku) vem de o conjunto final ser condicionado a **uma observação fixa do Jev**; não é prova de redução de variância preditiva.

## G. Complementaridade dos modelos
- **Confirmado nos dados:** a taxa de positivos do Jev sobe com a estabilidade do Haiku: 1.2% (nenhum passe propôs; 6,941 células) → 27.6% (1 de 2; 156 células) → 54.8% (2 de 2; 230 células). O Jev acrescenta 82 tags que nenhum passe fez (32.7% das suas), valida 43 tags de passe único e rejeita explicitamente 32 tags Haiku.
- A "dissidência" do Jev é sobretudo **abstenção da hierarquia** (185 tags Haiku não avaliadas vs 32 rejeitadas), com 80 tags cujo domínio-pai tinha Noul ≥ 0,70 mas não foi candidato do Choice (hipótese: o gate Choice sub-seleciona; **não testada**).
- **Critérios diferentes, não só erro:** `present_simple` (Haiku, em todos os idiomas) vs `person_number_agreement` (Jev; com alvo em espanhol (43 itens): Haiku 0, Jev 12) — 20 itens com esse par Haiku-só×Jev-só no mesmo verbo; ambos permitidos pela taxonomia (partial_overlap). `subject_pronouns` quase disjunto. O Jev rejeita explicitamente tags que a taxonomia exemplifica (`infinitive_gerund_complements`, ser/estar) e o Haiku inclui tags que as regras não sustentam (ex.: `present_simple` com alvo progressivo); o Jev inclui tags insuportadas (ex.: `past_simple` com alvo imperfeito; `plural_formation` sem plural).
- **Não afirmável:** compensação de erros. Seria preciso anotação independente das células de desacordo.

## H. Compatibilidade e sobreposição taxonômica (S7: exploratório, in-sample)
- 37 pares de assuntos classificados com base no texto congelado da taxonomia: {'partial_overlap': 10, 'conditionally_conflicting': 8, 'independent': 10, 'compatible': 7, 'potentially_redundant': 2}. Tabela escrita **depois** de ver os 200 itens; nunca altera tags nem cria classes; não validada por linguistas.
- 35/200 itens sinalizados; 31 de 104 pares Haiku-só×Jev-só caem em relação de sobreposição (inflado por ser in-sample). Sobreposições/redundâncias reais: `present_simple`↔`person_number_agreement`, artigos/possessivos↔`gender_number_agreement`, artigo↔contração, `subject_pronouns`↔PNA/`formal_informal_address`. Condicionalmente conflitantes: `present_simple`↔`present_progressive`/`past_simple`/cópula-só (regra de exclusão da taxonomia), `modal_verbs`↔`infinitive_gerund_complements`, `place_time_direction`↔`verb_governed`; `modal_verbs`↔PNA depende do idioma (modais do inglês são invariáveis; es/fr/pt conjugam).
- Nenhuma definição da taxonomia foi alterada. Possível lacuna observada (não corrigida): presente com valor de futuro programado (`She starts tomorrow`) não cabe em `present_simple` (hábito/fato/estado) nem teve `future_reference`.

## I. Análise financeira
| item | valor |
|---|---|
| teto autorizado | US$ 0,15 (plano `2b06c135…`, 392 requisições no máximo) |
| gasto real faturado | US$ 0.050538 (33.7% do teto) |
| requisições / tokens de entrada / saída | 384 / 1,203,285 / 127,542 |
| custo por item novo / por requisição | US$ 0.000258 / US$ 0.000132 |
| real vs esperado (US$ 0,046029) | +9.8% |
| economia de cache | 4 itens reutilizados (custo histórico US$ 0.000912, não gasto de novo) |
| recomputação independente (tokens × 42 nano-USD) | confere com o ledger |

Roteamento congelado como contrafactual: 145 itens roteados = 55 classificações poupadas (27.5%), custo observado do subconjunto US$ 0.036871. Extrapolação indicativa (não autorização): ≈ US$ 5.75 para um censo das 22.284 chaves restantes.

## J. Exemplos diagnósticos reais (22 de 25; os 25 completos, com definições da taxonomia, em `analysis/diagnostic_cases.md`)
**Exemplo 1** — Item ID / alias: C000095 / b571dabb1c…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: under the house. · Referência-alvo: abaixo da casa.
- Haiku 1: place_time_direction, preposition_article_contraction [classified] · Haiku 2: place_time_direction, preposition_article_contraction [classified] · Jev V3: place_time_direction, preposition_article_contraction [classified]
- S1: ['place_time_direction', 'preposition_article_contraction'] (accepted_interpass_intersection) · S3(≥2/3): ['place_time_direction', 'preposition_article_contraction'] · S4: final ['place_time_direction', 'preposition_article_contraction'], provisória ∅, disputada ∅, irresolvida ∅ · S5a: ['place_time_direction', 'preposition_article_contraction'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Concordância total e ambas as tags confirmadas pela referência (abaixo de; da = de+a). Não discrimina estratégias.
- Incerteza: Concordância não é correção.
- Pergunta ao ChatGPT: Contração deveria ser rótulo independente quando o locativo já é rotulado?

**Exemplo 2** — Item ID / alias: C000141 / 777ec78821…
- Dataset: slam · Idioma real fonte → alvo: es → en · Modalidade: reverse_translate
- Prompt original: Yo sé de ti. · Referência-alvo: I know about you
- Haiku 1: verb_governed [classified] · Haiku 2: verb_governed [classified] · Jev V3: verb_governed [classified]
- S1: ['verb_governed'] (accepted_interpass_intersection) · S3(≥2/3): ['verb_governed'] · S4: final ['verb_governed'], provisória ∅, disputada ∅, irresolvida ∅ · S5a: ['verb_governed'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): es>en: as três fontes propõem verb_governed ('know about'); suportada.
- Incerteza: Concordância concentrada em itens curtos de uma só competência.
- Pergunta ao ChatGPT: Itens de competência única são uma fatia trivialmente fácil?

**Exemplo 3** — Item ID / alias: C000196 / 2ea6824cb4…
- Dataset: slam · Idioma real fonte → alvo: en → es · Modalidade: reverse_tap
- Prompt original: Her spouse is a driver. · Referência-alvo: Su esposo es conductor
- Haiku 1: articles, copula_auxiliary_selection [classified] · Haiku 2: possessives, copula_auxiliary_selection [classified] · Jev V3: possessives [classified]
- S1: ['copula_auxiliary_selection'] (accepted_interpass_intersection) · S3(≥2/3): ['possessives', 'copula_auxiliary_selection'] · S4: final ['possessives'], provisória ∅, disputada ['articles', 'copula_auxiliary_selection'], irresolvida ∅ · S5a: ['possessives'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Haiku-1: artigos+cópula; Haiku-2: possessivos+cópula; Jev corrobora só o possessivo. As três tags são suportadas. S1 fica só com a cópula; S4 deixa final=possessivo e envia cópula e artigos a 'disputed' (Jev rejeitou explicitamente).
- Incerteza: A rejeição explícita do Jev contradiz o texto da taxonomia (contraste ser/estar).
- Pergunta ao ChatGPT: Quando o Jev rejeita explicitamente uma tag Haiku-estável apoiada pela regra, em quem confiar?

**Exemplo 4** — Item ID / alias: C000154 / 036fe404fc…
- Dataset: slam · Idioma real fonte → alvo: en → es · Modalidade: reverse_translate
- Prompt original: This is a ball. · Referência-alvo: Esta es una pelota
- Haiku 1: gender_number_agreement, copula_auxiliary_selection [classified] · Haiku 2: copula_auxiliary_selection, articles [classified] · Jev V3: articles [classified]
- S1: ['copula_auxiliary_selection'] (accepted_interpass_intersection) · S3(≥2/3): ['articles', 'copula_auxiliary_selection'] · S4: final ['articles'], provisória ∅, disputada ['copula_auxiliary_selection'], irresolvida ['gender_number_agreement'] · S5a: ['articles'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Passes Haiku concordam só na cópula; GNA só no passe 1; artigos no passe 2 e no Jev. Todas suportadas; toda estratégia perde ao menos uma (S1 fica com a cópula; S4 com artigos).
- Incerteza: Ser/estar em identidade é exercido fracamente.
- Pergunta ao ChatGPT: copula_auxiliary_selection vale quando só um verbo é gramatical?

**Exemplo 5** — Item ID / alias: C000075 / fbbad99b42…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: who cleaned my bedroom? · Referência-alvo: que pessoa lavava a minha sala?
- Haiku 1: wh_questions, possessives [classified] · Haiku 2: wh_questions, past_imperfective, possessives [classified] · Jev V3: wh_questions, past_simple [classified]
- S1: ['possessives', 'wh_questions'] (accepted_interpass_intersection) · S3(≥2/3): ['possessives', 'wh_questions'] · S4: final ['wh_questions'], provisória ['possessives', 'past_simple'], disputada ∅, irresolvida ['past_imperfective'] · S5a: ['wh_questions', 'past_simple'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): 'cleaned' → 'lavava' (imperfeito). Haiku-2 propõe past_imperfective (suportada); o Jev propõe past_simple, que exige a forma perfectiva — contradiz a referência. S5 devolveria a tag insuportada.
- Incerteza: Um humano poderia julgar pelo tempo da fonte.
- Pergunta ao ChatGPT: A tag segue o tempo da fonte ou da referência-alvo?

**Exemplo 6** — Item ID / alias: C000021 / c137ebc498…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: they are two very different people. · Referência-alvo: elas estão duas pessoas bastante diferentes.
- Haiku 1: copula_auxiliary_selection, adjective_placement [classified] · Haiku 2: gender_number_agreement [classified] · Jev V3: subject_pronouns, copula_auxiliary_selection [classified]
- S1: ∅ (unresolved_no_common_tags) · S3(≥2/3): ['copula_auxiliary_selection'] · S4: final ['copula_auxiliary_selection'], provisória ['subject_pronouns'], disputada ∅, irresolvida ['adjective_placement', 'gender_number_agreement'] · S5a: ['subject_pronouns', 'copula_auxiliary_selection'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Cada passe Haiku viu uma parte; interseção vazia (S1 irresolvido). Jev corrobora só a cópula. Todas as tags propostas são suportadas: aqui a união se aproxima mais da adjudicação.
- Incerteza: A referência usa 'estão' onde se esperaria 'são'.
- Pergunta ao ChatGPT: Como interpretar a instabilidade quando cada passe é plausível?

**Exemplo 7** — Item ID / alias: C000018 / c048c384a8…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: the training starts on monday. · Referência-alvo: o treinamento começa na segunda-feira.
- Haiku 1: present_simple, preposition_article_contraction [classified] · Haiku 2: present_simple, preposition_article_contraction [classified] · Jev V3: numbers_dates_time, place_time_direction, preposition_article_contraction, present_simple [classified]
- S1: ['preposition_article_contraction', 'present_simple'] (accepted_interpass_intersection) · S3(≥2/3): ['preposition_article_contraction', 'present_simple'] · S4: final ['preposition_article_contraction', 'present_simple'], provisória ['numbers_dates_time', 'place_time_direction'], disputada ∅, irresolvida ∅ · S5a: ['numbers_dates_time', 'place_time_direction', 'preposition_article_contraction', 'present_simple'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Haiku-estável: present_simple e contração 'na'. O Jev acrescenta numbers_dates_time e place_time_direction, suportadas. S1 e S4-final as omitem; Jev-first devolve as quatro.
- Incerteza: place_time_direction e a contração descrevem a mesma palavra.
- Pergunta ao ChatGPT: O Jev acrescenta competências reais ou uma segunda descrição do mesmo token?

**Exemplo 8** — Item ID / alias: C000121 / d11e30af0d…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: my homework. · Referência-alvo: a minha lição de casa.
- Haiku 1: possessives [classified] · Haiku 2: possessives [classified] · Jev V3: possessives, gender_number_agreement, plural_formation [classified]
- S1: ['possessives'] (accepted_interpass_intersection) · S3(≥2/3): ['possessives'] · S4: final ['possessives'], provisória ['gender_number_agreement', 'plural_formation'], disputada ∅, irresolvida ∅ · S5a: ['possessives', 'gender_number_agreement', 'plural_formation'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): O Jev acrescenta GNA (suportada) e plural_formation (insuportada: não há substantivo plural). S3 no limiar 1 e S5 incluem a tag insuportada.
- Incerteza: Um exemplo apenas.
- Pergunta ao ChatGPT: O Noul de plural_formation dispara com concordância de modificadores?

**Exemplo 9** — Item ID / alias: C000150 / d52d6d7953…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: i'm leaving the farm now. · Referência-alvo: deixo a chácara agora.
- Haiku 1: present_progressive [classified] · Haiku 2: articles [classified] · Jev V3: place_time_direction, preposition_article_contraction, present_progressive, person_number_agreement [classified]
- S1: ∅ (unresolved_no_common_tags) · S3(≥2/3): ['present_progressive'] · S4: final ['present_progressive'], provisória ['place_time_direction', 'preposition_article_contraction', 'person_number_agreement'], disputada ∅, irresolvida ['articles'] · S5a: ['place_time_direction', 'preposition_article_contraction', 'present_progressive', 'person_number_agreement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): O Jev propõe place_time_direction e contração, mas a referência não tem preposição ('a' é artigo): ambas insuportadas. present_progressive é irresolvida (fonte progressiva, alvo presente simples).
- Incerteza: O escopo pt lista estar+gerúndio / estar a+infinitivo, não o presente simples.
- Pergunta ao ChatGPT: Fonte progressiva com alvo no presente simples recebe present_progressive?

**Exemplo 10** — Item ID / alias: C000135 / 0e13072331…
- Dataset: slam · Idioma real fonte → alvo: en → fr · Modalidade: reverse_translate
- Prompt original: You eat the Italian cheese. · Referência-alvo: Vous mangez le fromage italien
- Haiku 1: formal_informal_address, adjective_placement, present_simple [classified] · Haiku 2: formal_informal_address, articles, adjective_placement [classified] · Jev V3: adjective_placement, person_number_agreement [classified]
- S1: ['adjective_placement', 'formal_informal_address'] (accepted_interpass_intersection) · S3(≥2/3): ['adjective_placement', 'formal_informal_address'] · S4: final ['adjective_placement'], provisória ['formal_informal_address', 'person_number_agreement'], disputada ∅, irresolvida ['articles', 'present_simple'] · S5a: ['adjective_placement', 'person_number_agreement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Os dois passes propõem formal_informal_address ('You' → tu/vous), suportada; o Jev nunca a propõe. S5 (Jev-first) a perde.
- Incerteza: O Noul de domínio pronomes do Jev é > 0,80, mas o Choice não o selecionou.
- Pergunta ao ChatGPT: Jev-first é aceitável se descarta competências Haiku-estáveis?

**Exemplo 11** — Item ID / alias: C000149 / 3ea45166e7…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: they touch the elephant. · Referência-alvo: elas encostam no elefante.
- Haiku 1: preposition_article_contraction, present_simple [classified] · Haiku 2: preposition_article_contraction [classified] · Jev V3: subject_pronouns [classified]
- S1: ['preposition_article_contraction'] (accepted_interpass_intersection) · S3(≥2/3): ['preposition_article_contraction'] · S4: final ∅, provisória ['preposition_article_contraction', 'subject_pronouns'], disputada ∅, irresolvida ['present_simple'] · S5a: ['subject_pronouns'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Os dois passes propõem a contração 'no' (em+o), suportada. O Jev propõe só subject_pronouns (fraca) embora seu Noul de preposições seja 0,82. S4-final fica vazio; S5 devolve a tag fraca.
- Incerteza: subject_pronouns sobre pronome explícito é evidência fraca.
- Pergunta ao ChatGPT: Uma tag Jev fraca deve superar uma tag Haiku-estável forte?

**Exemplo 12** — Item ID / alias: C000157 / 6110028d93…
- Dataset: slam · Idioma real fonte → alvo: en → fr · Modalidade: reverse_tap
- Prompt original: They are reading. · Referência-alvo: Ils lisent
- Haiku 1: present_simple [classified] · Haiku 2: present_progressive [classified] · Jev V3: person_number_agreement [classified]
- S1: ∅ (unresolved_no_common_tags) · S3(≥2/3): ∅ · S4: final ∅, provisória ['person_number_agreement'], disputada ['present_simple'], irresolvida ['present_progressive'] · S5a: ['person_number_agreement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): 'are reading' → 'Ils lisent'. Haiku-1: present_simple; Haiku-2: present_progressive; Jev: PNA. O escopo da taxonomia lista o presente do francês como progressivo; present_simple exclui progressivos.
- Incerteza: As três fontes divergem entre si; S1 irresolvido e S4 sem tag final.
- Pergunta ao ChatGPT: A taxonomia deve dizer como rotular prompt progressivo com alvo no presente?

**Exemplo 13** — Item ID / alias: C000200 / 19a3ef46a6…
- Dataset: slam · Idioma real fonte → alvo: en → fr · Modalidade: reverse_translate
- Prompt original: She is having tea. · Referência-alvo: Elle prend un thé
- Haiku 1: present_simple, articles [classified] · Haiku 2: present_progressive, articles [classified] · Jev V3: person_number_agreement [classified]
- S1: ['articles'] (accepted_interpass_intersection) · S3(≥2/3): ['articles'] · S4: final ∅, provisória ['articles', 'person_number_agreement'], disputada ['present_simple'], irresolvida ['present_progressive'] · S5a: ['person_number_agreement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): A união Haiku contém present_simple e present_progressive para o mesmo verbo 'prend' (par conditionally_conflicting); a adjudicação aceita o progressivo e rejeita present_simple.
- Incerteza: A regra de compatibilidade é exploratória e in-sample.
- Pergunta ao ChatGPT: Uma regra pode vetar uma das tags ou só sinalizar?

**Exemplo 14** — Item ID / alias: C000042 / 6070c064ff…
- Dataset: slam · Idioma real fonte → alvo: en → es · Modalidade: reverse_tap
- Prompt original: She is intelligent. · Referência-alvo: Ella es inteligente
- Haiku 1: copula_auxiliary_selection [classified] · Haiku 2: copula_auxiliary_selection [classified] · Jev V3: — [ambiguous_requires_review]
- S1: ['copula_auxiliary_selection'] (accepted_interpass_intersection) · S3(≥2/3): ['copula_auxiliary_selection'] · S4: final ∅, provisória ∅, disputada ['copula_auxiliary_selection'], irresolvida ∅ · S5a: ['copula_auxiliary_selection'] (fallback_haiku_intersection)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): O Jev deixa o item ambíguo, mas dá Noul ≤ 0,30 à cópula dentro de domínio afirmado (negativo explícito). S4 marca a tag Haiku-estável como disputada; S5a recupera o item via Haiku porque o Jev não classificou o item.
- Incerteza: S4 segue a evidência por assunto; S5 segue o status do item.
- Pergunta ao ChatGPT: Abstenção no nível do item deve prevalecer sobre rejeição por assunto?

**Exemplo 15** — Item ID / alias: C000192 / d2a1e7be2f…
- Dataset: slam · Idioma real fonte → alvo: es → en · Modalidade: reverse_tap
- Prompt original: Me gusta nadar. · Referência-alvo: I like swimming
- Haiku 1: infinitive_gerund_complements [classified] · Haiku 2: infinitive_gerund_complements [classified] · Jev V3: — [ambiguous_requires_review]
- S1: ['infinitive_gerund_complements'] (accepted_interpass_intersection) · S3(≥2/3): ['infinitive_gerund_complements'] · S4: final ∅, provisória ∅, disputada ['infinitive_gerund_complements'], irresolvida ∅ · S5a: ['infinitive_gerund_complements'] (fallback_haiku_intersection)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): 'I like swimming': o Jev tem Noul de clause_structure ≤ 0,30 (negativo explícito de domínio) para um complemento gerundivo de manual. Os dois passes o propõem. S4 marca como disputada; S5a o recupera.
- Incerteza: Adjudicação feita por modelo da família Claude.
- Pergunta ao ChatGPT: A rejeição é artefato do Choice ou diferença genuína de critério?

**Exemplo 16** — Item ID / alias: C000133 / ca06812131…
- Dataset: slam · Idioma real fonte → alvo: es → en · Modalidade: reverse_tap
- Prompt original: Quiero comer comida francesa. · Referência-alvo: I want to eat French food
- Haiku 1: infinitive_gerund_complements, adjective_placement [classified] · Haiku 2: infinitive_gerund_complements, adjective_placement [classified] · Jev V3: adjective_placement [classified]
- S1: ['infinitive_gerund_complements', 'adjective_placement'] (accepted_interpass_intersection) · S3(≥2/3): ['infinitive_gerund_complements', 'adjective_placement'] · S4: final ['adjective_placement'], provisória ∅, disputada ['infinitive_gerund_complements'], irresolvida ∅ · S5a: ['adjective_placement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): 'want to eat' é complemento infinitivo listado na taxonomia; os dois passes o propõem e o Jev o rejeita no nível de domínio. A adjudicação apoia o Haiku: a disputa reflete omissão do Jev.
- Incerteza: Uma de 14 tags Haiku-estáveis rejeitadas explicitamente pelo Jev.
- Pergunta ao ChatGPT: O Choice do Jev sub-seleciona infinitive_gerund_complements?

**Exemplo 17** — Item ID / alias: C000156 / d4bbdb4dd0…
- Dataset: slam · Idioma real fonte → alvo: en → es · Modalidade: reverse_tap
- Prompt original: It is absolutely impossible. · Referência-alvo: Es absolutamente imposible
- Haiku 1: copula_auxiliary_selection [classified] · Haiku 2: subject_pronouns [classified] · Jev V3: — [ambiguous_requires_review]
- S1: ∅ (unresolved_no_common_tags) · S3(≥2/3): ∅ · S4: final ∅, provisória ∅, disputada ['subject_pronouns'], irresolvida ['copula_auxiliary_selection'] · S5a: ∅ (fallback_unresolved)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Haiku-1: cópula; Haiku-2: subject_pronouns (expletivo omitido, evidência na fonte); o Jev não afirma domínio. Ambas suportadas, nenhuma aceita: S1 e S4 irresolvidos.
- Incerteza: Evidência no prompt-fonte contraria a exigência de evidência na referência-alvo.
- Pergunta ao ChatGPT: Evidência do prompt-fonte deve justificar uma competência?

**Exemplo 18** — Item ID / alias: C000100 / e4160e33b2…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: her father works at a bank. · Referência-alvo: o pai dela está a laborar em um banco.
- Haiku 1: possessives, articles [classified] · Haiku 2: articles, place_time_direction [classified] · Jev V3: possessives, present_simple [classified]
- S1: ['articles'] (accepted_interpass_intersection) · S3(≥2/3): ['articles', 'possessives'] · S4: final ['possessives'], provisória ['articles', 'present_simple'], disputada ∅, irresolvida ['place_time_direction'] · S5a: ['possessives', 'present_simple'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): pt-PT 'está a laborar' (progressivo). O Jev propõe present_simple com Noul 0,93, mas a referência é progressiva, o que present_simple exclui. Possessivos, artigos e locativo são suportados.
- Incerteza: A tradução aceita é incomum.
- Pergunta ao ChatGPT: A escolha da referência deveria entrar no estado do Jev?

**Exemplo 19** — Item ID / alias: C000194 / 210daf4075…
- Dataset: slam · Idioma real fonte → alvo: en → es · Modalidade: reverse_tap
- Prompt original: I sign. · Referência-alvo: Firmo
- Haiku 1: present_simple [classified] · Haiku 2: present_simple [classified] · Jev V3: — [ambiguous_requires_review]
- S1: ['present_simple'] (accepted_interpass_intersection) · S3(≥2/3): ['present_simple'] · S4: final ∅, provisória ['present_simple'], disputada ∅, irresolvida ∅ · S5a: ['present_simple'] (fallback_haiku_intersection)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): 'I sign.' → 'Firmo'. Haiku: present_simple; Jev ambíguo porque PNA = 0,66 (limiar 0,70): a decisão vira por 0,04.
- Incerteza: Referência de uma palavra dá pouca evidência.
- Pergunta ao ChatGPT: Excluir referências de uma palavra do sinal de treino?

**Exemplo 20** — Item ID / alias: C000180 / 98177b0c17…
- Dataset: slam · Idioma real fonte → alvo: en → fr · Modalidade: reverse_translate
- Prompt original: She says yes. · Referência-alvo: Elle dit oui
- Haiku 1: present_simple [classified] · Haiku 2: present_simple [classified] · Jev V3: person_number_agreement [classified]
- S1: ['present_simple'] (accepted_interpass_intersection) · S3(≥2/3): ['present_simple'] · S4: final ∅, provisória ['present_simple', 'person_number_agreement'], disputada ∅, irresolvida ∅ · S5a: ['person_number_agreement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Haiku: present_simple; Jev: PNA no mesmo verbo 'dit'. A tabela marca partial_overlap: diferença de dimensão, não contradição. S4 deixa ambas provisórias; final vazio.
- Incerteza: present_simple exige hábito/fato/estado; a adjudicação deixa irresolvido.
- Pergunta ao ChatGPT: Rotular tempo e concordância juntos deve ser o padrão?

**Exemplo 21** — Item ID / alias: C000007 / 6a92861965…
- Dataset: slam · Idioma real fonte → alvo: es → en · Modalidade: reverse_translate
- Prompt original: Mi madre duerme. · Referência-alvo: My mother sleeps
- Haiku 1: present_simple [classified] · Haiku 2: present_simple [classified] · Jev V3: person_number_agreement [classified]
- S1: ['present_simple'] (accepted_interpass_intersection) · S3(≥2/3): ['present_simple'] · S4: final ∅, provisória ['present_simple', 'person_number_agreement'], disputada ∅, irresolvida ∅ · S5a: ['person_number_agreement'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): es>en 'My mother sleeps': present_simple (Haiku) vs PNA (Jev, -s da 3ª pessoa): duas dimensões do mesmo verbo; ambas suportadas.
- Incerteza: O padrão se repete em 20 itens: diferença sistemática de critério, causa não isolada.
- Pergunta ao ChatGPT: É diferença de granularidade que uma política multilabel absorve?

**Exemplo 22** — Item ID / alias: C000055 / 647666a43e…
- Dataset: staple · Idioma real fonte → alvo: en → pt · Modalidade: translation
- Prompt original: some of our guests will be leaving early. · Referência-alvo: algumas das nossas convidadas estarão a ir embora cedo.
- Haiku 1: future_reference, quantity_expressions, preposition_article_contraction [classified] · Haiku 2: future_reference, quantity_expressions, preposition_article_contraction [classified] · Jev V3: quantity_expressions, future_reference [classified]
- S1: ['quantity_expressions', 'preposition_article_contraction', 'future_reference'] (accepted_interpass_intersection) · S3(≥2/3): ['quantity_expressions', 'preposition_article_contraction', 'future_reference'] · S4: final ['quantity_expressions', 'future_reference'], provisória ['preposition_article_contraction'], disputada ∅, irresolvida ∅ · S5a: ['quantity_expressions', 'future_reference'] (jev_primary)
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): Item longo: os passes concordam em futuro, quantificador e contração 'das'; o Jev valida os dois primeiros e deixa a contração sem avaliar. S4 aceita duas e mantém a contração como provisória.
- Incerteza: Poucos itens por subdomínio.
- Pergunta ao ChatGPT: Itens longos pedem outra regra de agregação?

## K. Veredito científico
**Comparação inconclusiva quanto a um protocolo final de produção.** Sem gabarito humano, com uma realização do Jev por item e n=200.

**Pergunta central** (um ensemble Haiku+Jev reduz a instabilidade operacional e melhora a defensibilidade sem trocar omissões por excesso de rótulos nem confundir concordância com correção?): **parcialmente, e só em termos operacionais.** (i) A saída final fica menos sensível a *qual realização do Haiku* é usada (Jaccard 0.8433–0.9067 em S4/S5 contra 0.6512 no Haiku sozinho), mas isso decorre de condicionar o resultado a **uma observação fixa do Jev**, cuja variabilidade não foi medida. (ii) A defensibilidade melhora na **auditoria** (cada tag com tier, fontes e estado do Jev; 126 tags corroboradas pelas três fontes), não na correção. (iii) As omissões **não desaparecem, são transferidas**: 104 tags Haiku-estáveis sem corroboração do Jev viram provisórias/disputadas em S4; recuperar cobertura exige somar provisórias (S4 final+provisória: 177 itens) ou o fallback S5, e o excesso de rótulos reaparece em S2, S3 limiar 1 e S5b. (iv) Nada disso mede acurácia.

1. *O ensemble heterogêneo produziu evidência útil?* Para proveniência e triagem, sim; para correção, não demonstrado.
2. *Jev e Haiku parecem complementares?* Informação relacionada porém não idêntica (taxa de positivos do Jev cresce com a estabilidade do Haiku; desacordos estruturados por assunto/idioma). "Erros complementares" não foi demonstrado.
3. *Superconstrangem:* S4-final (169 tags), S3 unânime (126), S1 (irresolvido em 37 itens).
4. *Excesso de rótulos:* S2, S3 limiar 1, S5b e Jev-first quando o Jev emite tags insuportadas.
5. *Verificação seletiva vs censo:* o roteador congelado teria encontrado 54/68 conflitos graves (recall 0.794 com 72.5% dos itens: ganho de apenas 1.10×) e perdido 14; o nível 'hard' separa conflitos graves (0.676) mas 'soft' ≈ 'low_risk' (0.27 vs 0.257); os controles aleatórios estimaram 19.6 graves em baixo risco (real: 19). A seletividade **não é claramente preferível** neste custo (US$ 0.00026/item).
6. *Protocolo para o próximo experimento:* usar o esquema de tiers S4 como **representação** (não como verdade), manter S1 e S5c como braços de comparação, medir a variabilidade do Jev (segunda realização) e fazer ablação Noul-only/gate nos itens não classificados.
7. *Evidência que falta:* anotação humana independente (idealmente dupla) numa amostra aleatória e em células de desacordo estratificadas por tier; concordância entre anotadores; efeito do rótulo no desempenho de P.

## L. Próximos passos (priorizados)
1. **Com predições existentes (sem custo):** fixar o esquema de tiers/provenance; exportar visões (`final`, `final+provisória`, Haiku-estável) para P; revisar a tabela S7 com linguistas; revisar manualmente as 152 adjudicações de IA.
2. **Com mais inferência paga (centavos; exige nova autorização):** segunda realização do Jev em ~60 itens para medir variabilidade; ablação Noul-only/gate Choice nos 41+4 itens não classificados.
3. **Com anotação independente:** os 60 itens cegos (`review/independent_blind_review.csv`, amostra aleatória estratificada, sem predições) mais amostra de tags por tier (T3u, T5, rejeições explícitas).
4. **Não tentar ainda:** classificação do corpus inteiro, mudança de taxonomia, ajuste de limiares nestes 200 itens, tratar S7 como validado, inferir acurácia a partir de concordância.

## Z. Pacote para revisão do ChatGPT
(preenchido após a montagem do ZIP)

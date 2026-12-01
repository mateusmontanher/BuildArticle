# FSE-4 — Auditoria D: consultoria científica crítica

- Data: 2026-12-01
- Papel: revisor crítico interno (Audit Agent D). Não é revisão por pares externa e não é auditoria de código/hashes (auditorias A–C).
- Run: `fse-100d-r2-v1`, freeze `051ac023…`. Fontes lidas: `docs/fse/NOTION_FSE_REVISED_SNAPSHOT.md`, `docs/fse/DECISION_LOG.md` (D-01–D-39), `fse1/reports/FSE1_REPORT.md`, `docs/fse/reviews/FSE1_GATE_REVIEW.md`, `fse3/results.json` e `fse3/tables/*.csv`, `configs/longitudinal/profiles_v2.json`, `src/buildarticle/fse/replay/local.py`.
- Recomputações próprias (somente leitura, scripts em scratch, sem alterar artefatos): médias macro por réplica, decomposição de empates, recortes por dia e por calendário a partir de `longitudinal_groups.csv`, `concordance_by_lesson.csv` e `cumulative_by_elapsed_day.csv`.
- Evidência LP2 citada apenas como contexto histórico. Não há pooling estatístico com o FSE.

## Veredito

**SOUND_WITH_CAVEATS.**

O pipeline analítico é honesto. O desfecho primário e os contrastes foram congelados antes dos dados. A cobertura é de 594/594 âncoras para os 7 modelos. Não há p-valores, e as `scope_notes` já admitem que os intervalos são degenerados. Os números da manchete conferem com as tabelas.

A interpretação, porém, só se sustenta com cinco ressalvas obrigatórias (R1–R5). Sem elas, o texto do artigo sobreinterpretaria os resultados:

1. Os "IC 95%" são, na prática, os dois valores de réplica.
2. H1 não pode ser lida como efeito de "histórico extenso", porque todos os modelos veem só 10 dias.
3. "C4 MET" é uma checagem de manipulação do simulador, não um achado sobre aprendizes.
4. O simulador desfavorece estruturalmente o conhecimento linguístico prévio das LLMs.
5. O Jev fica abaixo do acaso de forma consistente no calendário irregular.

## 1. Verificação dos fatos da manchete

Todos os fatos foram conferidos nas tabelas e estão corretos:

| Fato | Valor na tabela | Fonte |
|---|---|---|
| Concordância macro no dia 100 | P 0,5614; B2 0,5568; B3 0,5534; DeepSeek 0,5404; Jev 0,5165; B0/B1 0,5 | `performance_models.csv` |
| P−B2 | +0,0046 [−0,0019; 0,0111] | `paired_contrasts.csv` |
| P−DeepSeek | +0,0210 [0,0065; 0,0355] | `paired_contrasts.csv` |
| P−Jev | +0,0449 [0,0332; 0,0565] | `paired_contrasts.csv` |
| P−B3 | +0,0080 [0,0027; 0,0134] | `paired_contrasts.csv` |
| P−B2 por bloco | dias 1–50: +0,0100; dias 51–100: +0,0001 | `paired_contrasts.csv` |
| Log loss | B1 0,4789 < B2 0,4821 < DeepSeek 0,4996 < P 0,5032 < B3 0,5113 | `performance_models.csv` |
| Empates de predição em 1.508 pares | P 368; B2 693; B3 693; DeepSeek 574; Jev 67 | `performance_models.csv` |
| C4 primário (diário H50, observado) | MET: I = 0,200; F_A = −0,034; F_D = 0,165; I estratificado 0,268 | `c4_verdicts.csv` |
| Divergências | 127, todas no sentido erro pretendido → acerto observado (12,5% de 1.013) | `divergence_summary.csv` |

## 2. Achados críticos (por gravidade)

### R1 — Os "IC 95% por bootstrap de blocos" são os dois valores de réplica (gravidade alta, apresentação)

Com r=2, o bootstrap de blocos só produz três reamostragens distintas: {R1,R1}, {R1,R2} e {R2,R2}. Os percentis 2,5/97,5 de 10.000 réplicas, portanto, caem exatamente nas estimativas de cada réplica. Recomputei a macro por réplica e os valores coincidem com os limites tabelados:

| Contraste (dia ≤ 100) | R1 | R2 | "IC 95%" tabelado |
|---|---:|---:|---|
| P−B2 | −0,0019 | +0,0111 | [−0,0019; 0,0111] |
| P−DeepSeek | +0,0065 | +0,0355 | [0,0065; 0,0355] |
| P−Jev | +0,0332 | +0,0565 | [0,0332; 0,0565] |
| P−B3 | +0,0027 | +0,0134 | [0,0027; 0,0134] |

O mesmo ocorre nos dias 1–50. Por exemplo, P−Jev [0,0426; 0,0454] parece preciso, mas só reflete que as duas réplicas concordaram por acaso.

**Exigência para o artigo:** não usar os termos "IC 95%" ou "intervalo de confiança". Rotular como "amplitude entre as duas réplicas (descritiva)". A afirmação descritiva mais forte disponível é "as duas réplicas têm o mesmo sinal". Sob nulo simétrico, isso acontece com probabilidade 0,25, ou seja, sem peso inferencial.

### R2 — Todos os competidores veem só 10 dias, e isso redefine H1 e RQ2 (gravidade alta, interpretação)

A janela causal comum de 10 dias (D-27; `replay_contract.primary_window = {days, 10}`) não vale só para as LLMs. `local.py::prepare_predictions` aplica `window_snapshot` também a P e a B0–B3. A partir do dia 11, cada modelo recebe no máximo 10 dias de histórico, tanto no dia 15 quanto no dia 95.

Consequências:

- **H1** ("a vantagem P−B2 pode diminuir com histórico extenso") **não é testada** no FSE como efeito da quantidade de histórico disponível ao preditor.
  - A queda descritiva de P−B2 (+0,0100 → +0,0001) existe e tem a mesma direção nas duas réplicas (R1 +0,0076 → −0,0087; R2 +0,0124 → +0,0088). Ela também é compatível, como padrão, com o LP2 (+4,17 pp → −0,87 pp).
  - O mecanismo, porém, não pode ser "maturidade do histórico". Explicações alternativas igualmente compatíveis:
    - (a) não-estacionariedade do aprendiz simulado: ganho de maestria e queda da taxa de erro alteram a estrutura dos empates (veja R6);
    - (b) a janela começa a encher nos dias 1–10, o que favorece o modelo que melhor discrimina com pouco dado;
    - (c) ruído amostral.
  - A série cumulativa de P−B2 (+0,019 no dia 5, pico de +0,032 nos dias 15–20, +0,0046 no dia 100) é uma média acumulada que dilui o início; o bloco 51–100 é o estimador correto.
- **RQ2 ("o valor muda com a maturidade do histórico?")** e a parte de quantidade de informação da **RQ3** ficam sem evidência FSE, porque a ablação também foi retirada (D-33). A única evidência de ablação continua sendo a do LP2 (12 âncoras), rotulada como tal.
- **H3/RQ4:** a janela limita por construção o crescimento do contexto. Os tokens de entrada do Jev sobem de cerca de 8,2k para cerca de 13k e estabilizam por volta da lição 13; os do DeepSeek sobem de cerca de 2,2k para cerca de 5,8k. Crescimento superlinear não é observável.

### R3 — "C4 MET" é uma checagem de manipulação do simulador, não um achado comportamental (gravidade alta, interpretação)

Evidências de que o C4 decorre da mecânica do simulador:

1. **O contraste latente é grande e constante por construção.** A interação latente fica entre 0,136 e 0,185 em todos os recortes (`c4_latent.csv`), inclusive no recorte irregular R1, que é INCONCLUSIVE no observado. O simulador "tem" a interação. O C4 observado só verifica se a amostra de desfechos a revela.
2. **D foi selecionado pela própria estrutura do C4.** `profiles_v2.json` → `retention_v2`: "D retention parameters were selected among 7 candidates … by the simulator's own C4 structure (I_forgetting, F_D, D-vs-A overall error)". Além disso, `max_half_life_days = 4` em D coincide com o limiar "longo ≥ 4 dias" do C4.
3. **D é um perfil composto.** Em relação a A, D difere em maestria inicial (0,60 vs 0,70), dispersão por subject, ganhos (0,70 vs 0,06 por acerto), consolidação (0,02 vs 0,3), meia-vida (2 d, teto 4, vs 8 d, teto 90), *lapse* e volatilidade diária (0,45 vs 0,25). A interação não pode ser atribuída à "retenção" isoladamente.
4. **No observado, A não mostra esquecimento.** No recorte primário, F_A = −0,034, e −0,112 em R2. A interação vem inteiramente do efeito de gap programado em D: erro longo 0,316 vs curto 0,151.
5. **Há forte heterogeneidade entre réplicas.** O I diário H50 é 0,105 em R1 e 0,294 em R2; o irregular R1 observado é INCONCLUSIVE (I estratificado −0,022). No LP2, a mesma regra deu INCONCLUSIVE (I ≈ 0,019) com cerca de metade dos desfechos. O veredito binário é sensível à amostragem.
6. **O viés de divergência do Haiku vai contra o C4.** I pretendido 0,225 vs observado 0,200; das 72 divergências de D, 52 ocorrem em gaps longos. Logo, o C4 MET não é artefato da divergência. Esse é um ponto a favor da validade da renderização.

**Formulação admissível:** "O contraste de esquecimento programado no simulador (perfil D composto) sobreviveu à renderização por LLM e à correção STAPLE e foi detectável nos desfechos observados segundo a regra C4 pré-registrada."

**Formulação inadmissível:** "aprendizes com baixa retenção erram mais após lacunas", ou qualquer generalização para aprendizes reais ou para efeito causal de retenção.

### R4 — O simulador desfavorece estruturalmente as LLMs (gravidade média-alta, confundidor)

- A dificuldade por subject (`initial_mastery.subject_sd_logit`) e a dificuldade por exercício (`item_difficulty_sd_logit`, chaveada por `exercise_id`) são **sorteios aleatórios**, sem relação com a dificuldade linguística real dos tópicos gramaticais. O conhecimento prévio das LLMs (por exemplo, "subjuntivo é mais difícil que artigos") é, por desenho, inútil ou enganoso. Na lição 1, a predição idêntica do DeepSeek obteve 12,5/28 de crédito, abaixo do acaso.
- A maestria persistente por subject, a atualização somente do alvo e a ausência de transferência entre subjects tornam a frequência histórica de erro quase suficiente. Esse mundo é favorável a B2/B3 e ao componente α de P.
- O simulador foi ancorado em formas agregadas do SLAM (PROJECT_TRAIN), os mesmos dados em que P foi treinado. Isso cria um alinhamento potencial de pressupostos a favor de P: declínio monotônico com exposição e heterogeneidade entre subjects.
- A janela de 10 dias impede que as LLMs usem histórico longo, que é uma das vantagens alegadas para elas.
- O DeepSeek usa um único prompt congelado em modo probabilístico (desvio documentado no LP2) e emite probabilidades grossas: 38% de pares empatados.

**Consequência:** "modelos leves competem com/superam LLMs" vale **neste simulador, com esta janela, este prompt e estes modelos**. Não é evidência de que LLMs sejam inferiores na predição de erro de aprendizes reais.

### R5 — O Jev fica abaixo de 0,5 de forma consistente no calendário irregular (gravidade média, possível problema semântico)

No dia 100, o Jev obteve 0,4766 no irregular e 0,4438 em A2, abaixo de 0,5 nas duas réplicas (0,435 e 0,452). A acurácia decisiva no irregular é 0,4785. No diário, o mesmo modelo fica em 0,5565, com uma réplica de A1 a 0,589.

Um resultado sistematicamente abaixo do acaso numa condição específica é mais compatível com interpretação semântica incorreta do que com mera fraqueza preditiva. Hipóteses possíveis:

- leitura invertida de lacunas temporais e recência;
- interação entre a legenda e eventos esparsos na janela;
- semântica ordinal de "deficiência" diferente de "probabilidade de erro no próximo encontro".

Os testes de direção do FSE-0 passaram, mas usaram fixtures, não históricos irregulares reais.

**Exigência:** o artigo não deve atribuir o desempenho do Jev a uma limitação da arquitetura sem esta ressalva. Recomenda-se uma inspeção qualitativa post-hoc de 3 a 5 requests e respostas do Jev em A2, rotulada como exploratória e sem nova chamada paga. Sem isso, o contraste P−Jev (+0,045) mede "Jev com esta serialização", não "Jev".

### R6 — A vantagem de P sobre B2 vem inteiramente de desempatar o que B2 não desempata (gravidade média, interpretação)

| Modelo | Empates de predição | Acurácia nos pares decididos | Concordância micro |
|---|---:|---:|---:|
| P | 24,4% | 0,592 | 0,5696 |
| B2 | 46,0% | **0,614** | 0,5613 |
| B3 | 46,0% | 0,606 | 0,5574 |
| DeepSeek | 38,1% | 0,570 | 0,5431 |
| Jev | 4,4% | 0,529 | 0,5275 |

Quando B2 decide, ele acerta **mais** que P (0,614 vs 0,592). Nos dias 71–100 a diferença aumenta (0,654 vs 0,612), e no irregular também (0,620 vs 0,571). O ganho de P vem de resolver cerca de 325 pares a mais com acurácia de cerca de 0,59 em vez de receber 0,5.

**Viés da regra de empates:** a regra (empate = 0,5) não premia scorers grossos acima do acaso, porque equivale em expectativa a desempate aleatório. Também não penaliza além do acaso. É neutra, mas define o estimando: "P−B2" mede o valor de desempatar subjects com frequência igual dentro da janela de 10 dias.

**Hipótese alternativa não testada:** B2 com qualquer desempate fraco (recência, contagem de exposições) poderia igualar P sem os atributos comportamentais. Não há baseline híbrida, então o artigo não pode atribuir o ganho especificamente a E\*, V ou T. Também não há atribuição por atributo, já que a ablação foi retirada.

Os empates de P concentram-se no irregular (45,1% vs 11,9% no diário). Isso é compatível com menos eventos na janela: mais subjects sem histórico recebem o mesmo prior.

### R7 — P−B2 não tem relevância prática no dia 100 (gravidade média)

A diferença P−B2 equivale a 12,5 unidades de crédito em 1.508 pares (859,0 vs 846,5), cerca de 0,8% relativo, ou 0,02 par por lição. Outros pontos:

- A amplitude entre réplicas cruza zero.
- Por trajetória: 4 positivas, 1 nula e 3 negativas.
- Por célula: A1 +0,0105; D1 +0,0210; A2 +0,0056; D2 −0,0187.
- P tem log loss e Brier piores que B2.
- P custa cerca de 100× mais CPU por predição (0,0123 s vs 0,00012 s), irrelevante em termos absolutos.
- P exige o pipeline treinado no SLAM.

Não havia margem de equivalência pré-registrada, então também não se pode afirmar "P ≡ B2". A formulação correta é: "não se observou vantagem de P sobre B2 com magnitude praticamente relevante no dia 100. Nos primeiros 50 dias, houve uma vantagem pequena (+0,010), de mesmo sinal nas duas réplicas."

### R8 — A calibração de P reflete mudança de domínio, não qualidade de ranking (gravidade baixa-média)

P está fortemente subestimado na faixa baixa. No bin 0–0,1 (2.156 desfechos), o p médio é 0,082 e a taxa observada é 0,179; no bin 0,1–0,2, 0,133 vs 0,176. A prevalência observada no simulador é 18,6%, contra π_train = 8,5% no SLAM. O scaler e os priors de P estão congelados no domínio SLAM (erro de token), e o FSE mede erro de exercício de tradução STAPLE. O ECE fica em P 0,065, B1 0,034 e B2 0,051.

B1 e B2 se adaptam à prevalência dentro da janela, embora também sejam suavizados para π_train. Por isso B1 ter o melhor log loss era esperado.

**Exigência:** não afirmar que P fornece probabilidades calibradas fora do SLAM, e não recalibrar post-hoc no contraste primário. Na fronteira LL/Brier × custo, B1 domina. O artigo deve reportar isso tal como está.

### R9 — Outros confundidores e limitações

- **Divergência do Haiku (127, unidirecional).** O "aprendiz" efetivo é a composição simulador ∘ Haiku ∘ STAPLE. O estado é atualizado pelo desfecho observado, então as trajetórias são internamente coerentes. Ainda assim, a falha do Haiku em "errar" itens fáceis introduz um processo item-dependente que não pertence ao aprendiz. Ele reduz a taxa de erro (21,3% pretendido → 18,6% observado) e provavelmente comprime todas as concordâncias. Não há indício de que favoreça algum competidor: as LLMs, que poderiam explorar conhecimento de item, ficaram atrás. O efeito é pequeno (2,7% dos desfechos), mas precisa constar em Methods/Limitations.
- **Predições idênticas na lição 1.** Por D-35, Jev e DeepSeek dão a mesma resposta em todas as trajetórias, e P/B0–B3 empatam todos os pares. São só 28 pares (1,9%). Sem a lição 1, a ordenação e as diferenças praticamente não mudam (P 0,5709; B2 0,5625; DeepSeek 0,5449; Jev 0,5270, micro). Impacto desprezível.
- **Dia decorrido vs volume de prática.** As trajetórias irregulares têm 45 e 52 lições até o dia 100, contra 100 nas diárias. O contraste diário × irregular confunde espaçamento, volume total e conteúdo da janela de 10 dias (cerca de 5 vs 10 lições). No eixo de lições (suporte comum ≤ 45), P ainda fica abaixo de B2 no irregular (0,5444 vs 0,5493), mas o conteúdo da janela continua diferente.
- **r=2 por célula, com agenda e calendário compartilhados dentro da réplica.** A variância entre réplicas domina: todos os modelos têm concordância maior em R2. Na prática, há duas realizações de agenda, o que não permite generalizar sobre agendas, seeds ou perfis.
- **Um par linguístico** (STAPLE en→pt, tradução de frase) e **aprendizes simulados**: sem validade externa para estudantes reais. A validação real de P é a do SLAM, separada.
- **Escala de concordância baixa e sem teto conhecido.** Os valores ficam entre 0,52 e 0,56, com 2 desfechos por subject-lição e empates observados excluídos. Nenhum modelo é um modelo de esquecimento explícito, mesmo em D, onde o gap é o sinal dominante (erro 0,30 vs 0,14). O FSE não reporta uma concordância-oráculo com o recall latente (`latent_error_rate` está disponível). Sem esse teto, não se sabe se 0,56 é "quase tudo o que há" ou "pouco".
- **Pareto.** No eixo "USD de API", P e B2 têm custo 0 e dominam trivialmente as LLMs. A presença de P sozinho na fronteira de concordância depende do +0,0046, que está dentro da amplitude entre réplicas. No eixo de CPU e latência, P e B2 coexistem na fronteira. A dominância das LLMs pelos modelos locais é robusta nesta configuração: menor concordância nas duas réplicas e custo e latência maiores. A ordem entre P e B2 não é.
- **Reenvios D-37–D-39.** Foram motivados por falhas técnicas (429, cobertura de schema), independentes de desempenho, e a cobertura final é completa. Não identifico viés de seleção.

## 3. Classificação por hipótese e questão de pesquisa

| Item | Enunciado resumido | Evidência FSE (descritiva, r=2) | Classificação | Ressalva principal |
|---|---|---|---|---|
| **RQ1** | Modelos leves competem com Jev e uma LLM grande? | B2, B3 e P ≥ DeepSeek e Jev na macro, com o mesmo sinal nas duas réplicas. B2−DeepSeek: +0,008 / +0,024. P−DeepSeek: +0,021 [R1 0,0065; R2 0,0355]. Ordenação qualitativa igual à do LP2 (sem pooling). | **Favorável** (descritivo) | R4 (simulador desfavorece conhecimento prévio das LLMs, janela de 10 dias, prompt único) e R5 (Jev abaixo do acaso no irregular). "Competir" está sustentado; "superar em geral" não. |
| **RQ2** | Os atributos de P acrescentam valor sobre frequência e α? O valor muda com a maturidade? | P−B2 no dia 100: +0,0046 (−0,0019/+0,0111); P−B3: +0,0080 (ambas positivas). Dias 1–50: P−B2 +0,010 (ambas positivas). | **Inconclusiva** (sobre B2); fracamente favorável sobre B3 e no início | R6/R7: o ganho vem de desempate, não há atribuição por atributo, não há relevância prática. A parte "maturidade" não é testável (R2). |
| **RQ3** | Efeito da quantidade de informação, do espaçamento e da irregularidade | Ablação retirada (D-33), janela fixa. Só há o contraste diário × irregular, que é confundido. | **Inconclusiva** | Quantidade de informação sem evidência FSE; irregularidade confundida com volume e conteúdo da janela. |
| **RQ4** | Trade-off entre qualidade, custo, latência e extensão do histórico | Locais com custo de API zero e latência de ms; DeepSeek ~US$0,00043/chamada observado e 3,4 s de mediana; Jev ~US$0,00055/chamada estimado e 0,33 s. As LLMs são dominadas. | **Favorável** (qualidade × custo × latência); **inconclusiva** (extensão do histórico) | Custos absolutos ínfimos; o custo do Jev é estimado, não observado; janela fixa. |
| **H1** | A vantagem P−B2 diminui com histórico extenso | Queda de +0,0100 para +0,0001 entre blocos, com a mesma direção nas duas réplicas; padrão compatível com o LP2. | **Inconclusiva** (direção compatível, mecanismo não testado) | R2: o histórico visto pelo preditor é constante (10 dias) após o dia 10. Há explicações alternativas (não-estacionariedade, enchimento da janela, ruído). |
| **H2** | Irregularidade e baixa retenção modificam as vantagens relativas | Irregularidade: P−B2 de +0,016 no diário para −0,007 no irregular; D2 negativo nas duas réplicas e nos dois eixos. Baixa retenção: P−B2 em D1 (+0,021) ≥ A1 (+0,011), sem inversão. | **Parcialmente favorável** (irregularidade); **desfavorável/inconclusiva** (baixa retenção isolada) | Contraste de calendário confundido (volume e janela); perfil D composto; r=2. |
| **H3** | Custos marginais e contextos crescem de forma diferente por arquitetura | P/B2 com custo marginal praticamente constante e sem API; contexto das LLMs cresce até a janela encher (lição ~10–13) e depois estabiliza. | **Favorável** (trivialmente, por desenho) | O crescimento é limitado pela janela de 10 dias, e a extrapolação para histórico integral não é suportada. |
| **C4** (não é hipótese primária) | Interação esquecimento × perfil | MET no primário e nas extensões; R1 irregular INCONCLUSIVE. | **Favorável como checagem de manipulação**; **não informativo** sobre aprendizes | R3: interação programada, D selecionado pelo C4, perfil composto. |

## 4. O que o artigo pode e não pode afirmar

**Pode afirmar** (com os qualificadores "neste ambiente simulado", "duas réplicas por célula", "descritivo"):

1. Na predição de erro direcionada a subjects, com informação causal equivalente (janela comum de 10 dias), baselines leves de frequência (B2, B3) e P igualaram ou superaram o Jev (serialização corrigida, primeira medição prospectiva) e o DeepSeek (modo probabilístico, prompt congelado). As diferenças tiveram o mesmo sinal nas duas réplicas, com custo e latência ordens de grandeza menores.
2. A diferença P−B2 no dia 100 foi pequena (+0,005 de concordância) e de sinal instável entre réplicas. A vantagem inicial de P (+0,010 nos dias 1–50) praticamente desapareceu nos dias 51–100. Esse padrão é compatível com o LP2 e com a contribuição incremental decrescente observada no SLAM, mas não é replicação formal.
3. A vantagem de P sobre B2 vem de discriminar subjects que a frequência deixa empatados. Quando B2 decide, ele acerta tanto quanto P ou mais.
4. P não é o melhor modelo probabilístico fora do domínio de treino: B1 e B2 têm log loss e Brier menores; P subestima o erro na faixa baixa.
5. O contraste de esquecimento programado no simulador foi preservado pela renderização e detectado pela regra C4 pré-registrada.
6. O renderizador Haiku produziu desvio unidirecional (12,5% dos erros pretendidos renderizados como acertos), que foi documentado.

**Não pode afirmar:**

- Significância, intervalos de confiança de 95%, "P supera B2", ou "P e B2 são equivalentes" (não houve margem pré-registrada).
- Que a queda de P−B2 se deve a "histórico mais extenso".
- Algo sobre o efeito da quantidade de histórico (RQ3), porque a ablação foi retirada.
- Que LLMs são inferiores para aprendizes reais, ou que "não precisamos de LLMs" em geral.
- Que o Jev é intrinsecamente fraco, sem a ressalva R5.
- Que aprendizes com baixa retenção mostram a interação C4, ou que o efeito é puramente de retenção.
- Que os atributos E\*, V ou T especificamente causam o ganho de P.
- Que os custos crescem superlinearmente com histórico integral.
- Generalizações para outros pares linguísticos, outras LLMs ou outros prompts.
- Pooling com o LP2 ou com o LP1.

## 5. Recomendações (sem nova chamada paga e sem alterar o primário)

1. **(Obrigatória)** Renomear os intervalos em tabelas, figuras e texto para "amplitude entre réplicas". Reportar por réplica e por trajetória ao lado da macro.
2. **(Obrigatória)** Em Methods, declarar que P e B0–B3 também usam a janela de 10 dias, e reescrever H1 e RQ2 como "não testadas quanto à extensão do histórico".
3. **(Obrigatória)** Em Results e Discussion, enquadrar o C4 como checagem de manipulação, citando que D foi selecionado pela estrutura C4, que o perfil é composto e que a interação latente é de cerca de 0,15.
4. **(Obrigatória)** Em Limitations, descrever R4: as dificuldades de subject e item são aleatórias, o que torna o conhecimento prévio das LLMs não informativo por desenho.
5. **(Recomendada, exploratória e rotulada)** Calcular a concordância-oráculo com o recall latente, como teto de referência.
6. **(Recomendada, exploratória e rotulada)** Reportar a decomposição empate/decisão (tabela R6).
7. **(Recomendada, exploratória e rotulada)** Fazer uma inspeção qualitativa do Jev em A2 (R5) com os payloads já em cache.
8. **(Opcional, exploratória)** Testar um baseline B2 com desempate por recência, para avaliar a hipótese alternativa de R6. Deve ser rotulado como post-hoc e nunca substituir o contraste primário.

## 6. Classificação final

- Integridade técnica e analítica: adequada; as auditorias A–C são responsáveis pela verificação de hashes e reprodução.
- Interpretação: **SOUND_WITH_CAVEATS**. As ressalvas R1–R5 são condições para que o texto final permaneça sólido. Se forem ignoradas, especialmente R1 (IC), R2 (janela × H1) e R3 (C4), a interpretação passaria a ser UNSOUND.

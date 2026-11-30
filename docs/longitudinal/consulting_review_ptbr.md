# Revisão independente de consultoria — piloto longitudinal de dois perfis (L0–L5)

Data: 2026-11-30 · Revisor: consultor independente (não participou da construção) · Freeze avaliado: `lp1-freeze-v1`, fingerprint `70e7c740…41b8d`, commit de código `65c7abc`. Run: `runs/longitudinal-pilot-v1/`. HEAD revisado: `eb0e50b`.

Escopo: leitura dos documentos L0/L2/execução paralela/reprodução, do manifesto de freeze, do código `src/buildarticle/longitudinal/**` e `scripts/lp_*.py`, e dos artefatos do run. Recomputei por conta própria, em Python e com código próprio, todas as métricas de destaque, as features e probabilidades de P, a paridade de informação, os custos e os critérios C1–C6. Os scripts ficaram fora do repositório, na pasta temporária da sessão. Não fiz chamadas pagas ou externas, não sobrescrevi nenhum artefato do piloto e não fiz commits.

Rótulos de evidência usados abaixo:
- **[REPRODUZIDO]**: recomputado de forma independente, com código próprio, a partir dos artefatos brutos.
- **[CÓDIGO]**: verificado por inspeção de código.
- **[ARTEFATO]**: verificado por leitura direta de artefatos (hashes, horários, conteúdo).
- **[RELATO]**: sustentado apenas por relatórios de execução.
- **[NÃO VERIFICÁVEL]**: não há artefato que permita a verificação.

---

## 1. Veredito

**REVISE.** O critério C4 não está atendido conforme escrito, e há 5 achados HIGH abertos. Pela regra do freeze, GO exige C1–C6 atendidos e nenhum CRITICAL ou HIGH aberto, então GO não é possível. BLOCKED também não se aplica, porque a execução é possível e foi feita com integridade.

A engenharia do piloto é sólida. Integridade causal, paridade de informação, reprodutibilidade e contabilidade de custo resistiram a toda verificação que fiz. O problema é científico, em três frentes:

1. O simulador não produziu o contraste de esquecimento que motivou o perfil D.
2. As métricas de ranking do Qwen são, na maior parte, um artefato do desempate alfabético.
3. Na ausência de baselines de referência, os resultados parecem informativos sem ser. Um preditor trivial de prevalência corrente supera P e Qwen em log-loss e Brier. Nenhum competidor se distingue de forma robusta de um ranqueador por frequência de erro por subject.

Contagem: **CRITICAL 0 · HIGH 5 · MEDIUM 5 · LOW 5 · INFORMATIONAL 6.**

---

## 2. Critérios de aceitação C1–C6 (avaliados literalmente)

| Critério | Texto congelado (resumo) | Resultado | Evidência |
|---|---|---|---|
| C1 Integridade | 0 acessos ao futuro; `snapshot_id` idêntico entre os 3 preditores em 100% dos trajetória-dias; 1 atualização de histórico por lição | **ATENDIDO** | `snapshot_id` único nos 3 modelos em 100/100 trajetória-dias [REPRODUZIDO]. A serialização reconstruída só com eventos de dias < d é igual byte a byte à entrada do Qwen e do Jev em 100/100 [REPRODUZIDO]. As probabilidades de P recalculadas à mão a partir do prefixo coincidem (ver I1) [REPRODUZIDO]. O selo traz 50 lições × 8 eventos por trajetória [ARTEFATO]. `HistorySnapshot.__post_init__` recusa eventos com `day >= as_of_day` [CÓDIGO]. |
| C2 Completude | 50/50 dias; ≥ 95% avaliáveis | **ATENDIDO** | 400 eventos por trajetória e 800/800 avaliáveis (0 NOT_ASSESSABLE) [REPRODUZIDO]. |
| C3 Cobertura de predição | ≥ 95% de model-days OK; falhas classificadas | **ATENDIDO** | 300/300 model-days OK, 1 tentativa cada e 0 retries [REPRODUZIDO, a partir de `predictions/*`]. |
| C4 Simulador | (a) schema válido em ≤ 2 tentativas em ≥ 98% das lições; (b) prevalência por perfil em [5%, 60%]; (c) padrão pré-declarado: erro após intervalos ≥ 4 dias maior em D que em A | **NÃO ATENDIDO** | (a) **NÃO VERIFICÁVEL**: só existem as respostas finais (100/100 válidas) e não há contador de tentativas (M1). (b) Atendido: A 0,3325 e D 0,415 [REPRODUZIDO]. (c) **Não atendido** na operacionalização usada pelo L5 (0,40 vs 0,40, n = 25 cada) [REPRODUZIDO]. O "intervalo" não foi operacionalizado no freeze, e nenhuma operacionalização mostra o mecanismo pretendido (H2). |
| C5 Custos | tetos respeitados; todo chamado externo com registro de uso | **ATENDIDO** | Jev US$0,061955628 (estimado), dentro do teto do piloto de 0,20. Qwen US$0,08345505 (observado), dentro de 1,75. O ledger tem 200 reserve/settle + 100 usage (simulador). A soma de `usage.cost` nas 100 respostas brutas do Qwen é 0,08345505, e os tokens do Jev, 1.475.134 × 42e-9, dão 0,061955628, igual ao ledger [REPRODUZIDO]. O total do projeto, com smoke ao vivo, fica em Jev ≈ 0,073 e Qwen ≈ 0,093, muito abaixo da autorização (0,25 / 2,00) [ARTEFATO + RELATO]. |
| C6 Reprodutibilidade | recomputação independente ≤ 1e-9 | **ATENDIDO** | `evaluate()` reexecutado em memória gera `metrics.json` **byte-idêntico** (sha 62dd1c5d…) [REPRODUZIDO]. O QA W9 reexecutado em caminho temporário bate com o armazenado (10/10 PASS) [REPRODUZIDO]. Meu código próprio reproduz exatamente LL/Brier de P e Qwen, a concordância dos 3 modelos e a AUC (diferença 0) [REPRODUZIDO]. |

---

## 3. Achados

### CRITICAL

Nenhum. Não encontrei vazamento de futuro, contaminação do simulador por preditores, alteração de P, gasto fora do teto nem resultado fabricado.

### HIGH

**H1 — As métricas de ranking do Qwen são dominadas pelo desempate alfabético.** [REPRODUZIDO]
- O Qwen emite exatamente 0,5 em 88,1% dos subject-dias (1.850/2.100). Em 21 dos 100 dias, os 21 subjects saem idênticos; a mediana é de 2 valores distintos por dia. Nas 800 observações avaliadas, 700 têm risco 0,5.
- Dos 388 pares avaliáveis de concordância, 335 estão empatados no escore bruto. O próprio `metrics.json` registra `score_tied_pairs = 335`, mas `tables/summary.md` não mostra esse número.
- Concordância do Qwen: 0,577 pela regra congelada (desempate por id). Com empates valendo 0,5 sobre o escore bruto, cai para 0,514 (A 0,545; D **0,488**).
- AUC do Qwen: 0,568 por `rank_position` contra 0,536/0,494 pelo escore bruto.
- Um ranqueador nulo puramente alfabético, sem nenhuma informação, obtém concordância 0,541 (D 0,589) e AUC 0,562. Isso é praticamente igual à AUC dos 3 competidores (0,568–0,574).
- Conclusão: as métricas de ranking do Qwen, e em menor grau a AUC de todos, não medem capacidade preditiva. A regra está implementada como congelada; o problema é de validade da regra.
- O mesmo efeito existe em escala menor: no Jev, 5,3 escores duplicados por dia e 10 pares empatados; em P, todo o dia 1 (prior idêntico).

**H2 — O padrão pré-declarado do C4 não foi operacionalizado no freeze, e a operacionalização usada foi rotulada a posteriori como "PRE-DECLARED".** [CÓDIGO + REPRODUZIDO]
- O freeze só traz a frase "error rate after gaps >= 4 days higher in D than in A". A definição de intervalo foi escrita em `scripts/lp_analysis.py`, adicionado no commit `4287e82`, **depois** do freeze e da execução. O artefato a rotula como "PRE-DECLARED (C4)".
- Essa definição conta exposições anteriores **no mesmo dia**, incluindo co-tags de exercícios anteriores da mesma lição, como intervalo 0. Com isso, 242/400 eventos caem em `same_day` e só 25 por perfil chegam a ≥ 4 dias.
- Resultados por operacionalização:

| Definição de intervalo | A (≥ 4 d) | D (≥ 4 d) | Efeito do intervalo (≥ 4 vs ≤ 3) A / D | Interação D − A |
|---|---|---|---|---|
| L5 "pré-declarada" (última exposição, inclusive no mesmo dia) | 0,40 (n = 25) | 0,40 (n = 25) | — | — |
| Exposição em dia anterior, alvo ou co-tag (semântica `last_day` do próprio simulador) | 0,327 (n = 52) | 0,365 (n = 52) | +0,004 / **−0,052** | −0,056 |
| Somente como alvo (sensibilidade do L5) | 0,318 (n = 280) | 0,407 (n = 280) | −0,015 / +0,035 | +0,050 |

- Pela redação literal, o critério passa ou falha conforme a definição escolhida. A única leitura documentada no run dá empate, portanto **não atendido**.
- Em todas as leituras, "D > A" reflete apenas o nível geral mais alto de erro de D, sem nenhuma interação de esquecimento detectável (no máximo +0,05, com z ≈ 0,4 na comparação D vs A).
- O próprio critério é fraco: um simples deslocamento de nível o satisfaz.

**H3 — Sem baselines de referência, a comparação parece informativa sem ser.** [REPRODUZIDO]

Baselines prequenciais triviais, sem retreino e usando só o histórico público:

| Preditor | LL micro | Brier | Concordância (empates = 0,5) |
|---|---|---|---|
| P (congelada) | 0,755 | 0,261 | 0,637 (desempate por id) / 0,630 |
| Qwen | 1,134 | 0,264 | 0,577 / **0,514** |
| Jev (ordinal) | — | — | 0,595 / 0,601 |
| Prevalência corrente (Laplace) | **0,661** | **0,234** | 0,500 |
| Frequência de erro por subject (Laplace, shrink à prevalência corrente) | 0,670 | 0,237 | 0,615 |
| Só o alpha de P (mesmo shrink de P, m = 10) | — | — | 0,615 |
| Alfabético (nulo) | — | — | 0,541 |

- Uma prevalência corrente sem informação de subject supera P e Qwen em LL e Brier.
- Em ranking, um simples contador de erro por subject (0,615) supera Jev e Qwen. P o supera por apenas +0,02; o E* de P sozinho dá 0,555.
- Todos os intervalos descritivos pareados (bootstrap por blocos de dia) das diferenças de concordância incluem 0: P−JEV A [−0,011; 0,140], D [−0,050; 0,104]; P−QWEN A [−0,039; 0,140], D [−0,019; 0,139] [ARTEFATO, `tables/bootstrap.csv`].
- Conclusão: o piloto não mostra competidor algum claramente acima de baselines triviais. Qualquer leitura do tipo "P é o melhor" precisa dessa moldura.

**H4 — O desenho do simulador e da agenda não gera o contraste de retenção que o perfil D deveria produzir.** [REPRODUZIDO + CÓDIGO]
- Nas próprias probabilidades do código (traces `state_dNN.json`), o erro esperado de D por intervalo desde o último dia praticado é: 1 dia 0,323; 2–3 dias 0,368; ≥ 4 dias 0,326. A dinâmica geradora, portanto, praticamente não tem efeito de intervalo nesta agenda. Já a recall média do alvo cai de 0,82 para 0,77.
- Causas, verificadas no código e nos dados:
  1. A meia-vida de D vai de 1 a 8 dias, com ganho de 0,30 e consolidação de 0,05. A parte lábil já decai quase toda em 1–2 dias, e por isso intervalos de 1 e de 4+ dias diferem pouco.
  2. A densidade de co-tags é alta: 4,09 tags por exercício em média, e 64% dos 21 subjects são tocados por dia. O intervalo desde qualquer exposição é de 1 dia em 222/400 eventos.
  3. A agenda por blocos de permutação produz espaçamentos de alvo quase uniformes (3–8 dias), com pouca variância.
  4. No modo DESCRIPTOR, o Haiku segue as faixas de forma quase determinística: `solid` 0% de erro contra 7,5–8,8% previstos pelo código; `mostly-forgotten` 80–93% contra 68–72%. O desfecho vira, na prática, uma função de 4 níveis.
- O contraste A/D realizado é de nível e de curva de aprendizagem (janela 41–50: A 0,19, D 0,34), não de retenção.
- Expandir com este desenho replicaria um teste que não exercita a hipótese de esquecimento.

**H5 — A configuração congelada do Qwen é quase degenerada, e isso era conhecido antes do freeze.** [REPRODUZIDO + ARTEFATO]
- O smoke L2 já registrava 0,5 em quase todos os subjects. A configuração foi congelada sem critério de não-degeneração.
- No piloto:
  - 88% das saídas são 0,5.
  - As saídas extremas (0 ou 1, 62 observações avaliadas) erram em 29 casos: quando o Qwen diz 0, o erro observado é 50%; quando diz 1, 57%.
  - Essas 62 observações respondem por **44%** do log-loss total, por causa do clipping em ε = 1e-6.
  - Nenhuma resposta usou reasoning (0 tokens) e todas terminaram com `stop`.
- Conclusão: nesta configuração, o Qwen não informa nada sobre a capacidade de um modelo de ~9B nessa tarefa, apenas sobre esta forma de chamá-lo (geração conjunta de 21 saídas, sem raciocínio, decodificando códigos S01..S21).
- Expandir sem uma decisão do pesquisador gastaria orçamento num competidor que não informa. Essa decisão precisa ser registrada antes de qualquer novo freeze e não pode ser um ajuste aos desfechos do piloto.

### MEDIUM

**M1 — Não há contabilidade de tentativas do simulador.** [CÓDIGO + ARTEFATO]
- `ExternalFileSimulator.read_response` lança exceção em respostas inválidas, e não existe contador de tentativas. Uma nova tentativa exigiria regravar `dNN_response.json`, sem deixar rastro.
- O `retries = 0` do ledger para SIMULATOR é o valor padrão do `UsageRecord`, não uma medida.
- Por isso o C4(a) não é verificável: só há a afirmação do L2 de que as 6 lições de smoke passaram de primeira [RELATO].

**M2 — Log-loss sensível ao ε e à mudança de domínio de P.** [REPRODUZIDO]
- No Qwen, o LL é dominado pelo clipping (ver H5).
- Em P, o LL de 0,755 vem do início da trajetória:
  - o prior do alpha é 0,0854 (SLAM, por token) com m = 10;
  - no dia 1, P prevê 0,078 para todos os subjects, enquanto o erro observado nos dias 1–10 fica em 45–55%;
  - o LL é 1,12 nos dias 1–10 e cai para 0,60 depois do dia 20.
- A média geral de p (0,30) não está longe da prevalência (0,374), mas a calibração inicial é ruim.
- É consequência do desenho (P congelada, sem retreino), mas a comparação probabilística de P aqui mede sobretudo a mudança de domínio SLAM → STAPLE (sentença inteira), e precisa ser reportada assim.

**M3 — O simulador realizado está fora das faixas pretendidas pelo próprio desenho.** [REPRODUZIDO]
- `profiles_v1.json` previa erro geral de ~18–26% para A e ~24–34% para D. O realizado foi 33% e 41,5%.
- O Haiku acrescenta ~7 pontos percentuais de erro em relação ao `p_correct` do código: A 0,263 → 0,333; D 0,347 → 0,415.
- A concordância com o sorteio "intended" do código é de só 0,66 (A) e 0,61 (D).
- O C4(b) continua atendido, mas a calibração do simulador frente ao próprio desenho não foi validada antes do freeze.

**M4 — Há paridade de informação, mas não de decomposição da tarefa.** [REPRODUZIDO + CÓDIGO]
- Jev e Qwen recebem o mesmo objeto de histórico (100/100 idênticos) e o mesmo glossário. P usa exatamente os mesmos eventos públicos.
- A decomposição, porém, difere:
  - o Jev responde 21 perguntas Noul independentes, uma por subject;
  - o Qwen precisa produzir 21 probabilidades numa única geração sem raciocínio, decodificando códigos S01..S21 num JSON de até ~17,8 mil caracteres.
- A indireção por códigos da v2 (SF-3) é uma desvantagem plausível para um modelo de 9B. Ela não foi testada por ablação [NÃO VERIFICÁVEL sem chamada paga].
- Isso não é vazamento nem favorecimento por informação, mas confunde a leitura "LLM vs P".

**M5 — A AUC mistura posições relativas entre dias.** [REPRODUZIDO]
- A AUC congelada usa `-rank_position` (posição entre os 21 subjects do dia), agrupando todos os exercícios de uma trajetória. Com escores brutos, a AUC de P cai de 0,568 para 0,519/0,505.
- A posição depende de subjects não amostrados no dia.
- Somada à H1, a AUC não discrimina os modelos de um ranqueador alfabético e não deve ser usada como métrica primária.

### LOW

**L1 — Há duas premissas de custo diferentes para P nos artefatos.** [ARTEFATO]
- `execution_ledger.json` usa taxas genéricas "recalled from memory" e chega a ≈ US$1,68e-5.
- `analysis/cost_summary.json` usa c7i.large via instances.vantage.sh e chega a US$1,39e-5.
- O tempo de CPU é do processo inteiro, contaminado pelas threads concorrentes do Jev e do Qwen, conforme a própria nota.
- `summary.md` reporta o custo de P como NA.
- O "US$0,000014" é, portanto, uma premissa não verificada e inconsistente entre artefatos. É irrelevante em magnitude, mas precisa ser unificado.

**L2 — Rótulos de status inconsistentes dentro do freeze.** [ARTEFATO]
- O manifesto `FROZEN_BEFORE_L4` embute a configuração de amostragem com `status: PROPOSED_PENDING_RESEARCHER_CONFIRMATION`.
- `profiles_v1.json` diz `PROPOSED_NOT_FROZEN`, embora o pesquisador tenha aprovado todos os defaults e os hashes estejam congelados.

**L3 — As durações simuladas carregam uma aproximação do estado latente.** [CÓDIGO]
- A duração é gerada a partir de `p_correct` (`weak_mastery_log_slope`), e por isso o histórico público expõe uma versão ruidosa da maestria latente.
- Todos os modelos a veem (há paridade), e o peso padronizado de T em P é 0,0054, ou seja, irrelevante aqui. O realismo dessa ligação, porém, não foi validado.

**L4 — Identidade do simulador autodeclarada.** [ARTEFATO]
- A definição do agente usa o alias `model: haiku`. A proveniência registra `model_claimed` e não há tokens nem versão exata por chamada.
- Os hashes do prompt e do agente estão congelados (`bea06dcf…`), o que mitiga parcialmente.

**L5 — Comandos de reprodução sobrescrevem artefatos selados.** [ARTEFATO]
- `docs/longitudinal/reproduction_ptbr.md` manda gravar o QA em `runs\longitudinal-pilot-v1\qa\independent_qa.json`.
- `lp_evaluate.py` não tem `--out` e reescreve `evaluation/` dentro do run.
- A reprodução deveria gravar num diretório separado e comparar hashes.

### INFORMATIONAL

**I1 — Integridade causal e adapter P corretos.**
- Recalculei à mão alpha, E*, V e T a partir do prefixo de eventos em 7 trajetória-dias (147 subject-dias, incluindo dias 1, 25 e 50 dos dois perfis) e apliquei `model.json`. A diferença máxima para as probabilidades armazenadas foi de 1,1e-16 [REPRODUZIDO].
- O sha do `model.json` (`9ed355c3…`) é igual ao do freeze, e `p/verification.json` registra `fingerprints_preserved: true` nas fases antes e depois [ARTEFATO].
- Os pesos padronizados de P (alpha 0,443; E* 0,114; V −0,014; T 0,005) mostram que P é essencialmente uma taxa de erro suavizada por subject [CÓDIGO].
- O favorecimento estrutural de P pela recência exponencial do simulador é pequeno: E* sozinho dá concordância 0,555, e somado ao alpha acrescenta ~+0,02 [REPRODUZIDO].

**I2 — Independência do simulador.**
- A geração foi selada às 07:13:33Z e o replay começou às 07:13:41Z. Os arquivos do simulador têm mtime entre 06:54:58 e 07:13:33; os brutos de Jev e Qwen e as predições, ≥ 07:13:41 [ARTEFATO].
- As requisições ao Haiku contêm persona (idêntica para A e D), frases, tradução de referência, foco e descritor, e não trazem id de trajetória, perfil nem qualquer informação de preditor [ARTEFATO + CÓDIGO].
- A agenda foi gravada às 06:54:06Z, antes do freeze (06:54:43Z) e de qualquer predição [ARTEFATO].

**I3 — Amostragem exógena e pareada.**
- As 400/400 posições são idênticas entre A e D (mesmo subject-alvo e mesmo exercício). Não há reuso de exercício dentro da trajetória. A exposição como alvo fica entre 18 e 20 por subject [REPRODUZIDO].
- O banco tem 4.981 itens e 21 subjects; o fingerprint `28ab38f7…` e o sha da agenda `560be0b3…` conferem com o freeze [ARTEFATO].

**I4 — Código congelado.**
- `git diff 65c7abc..HEAD` não altera nada em `src/`. Os commits depois do freeze só adicionam análise, QA, bundle e documentação.
- O manifesto de freeze no run é idêntico ao versionado (sha `62ff7dd2…`), e os hashes de perfis, budget e agente conferem [ARTEFATO].

**I5 — Engenharia.**
- `pytest tests/longitudinal`: 270 passed (2 min 14 s), reexecutado nesta revisão [REPRODUZIDO].
- ruff, mypy strict (52 arquivos) e `uv lock --check` limpos [RELATO do coordenador; não reexecutados].

**I6 — Limitações estruturais, não corrigíveis por código.**
- Há 1 trajetória por perfil, e os intervalos são descritivos, não inferenciais.
- São 4 subjects por dia, com ~3,9 pares avaliáveis por dia (388 no total). A meia-largura típica do intervalo de concordância fica em torno de ±0,09.
- Os dados são simulados, com um único simulador (Haiku) e um único banco (STAPLE en→pt, correção por igualdade exata ao conjunto aceito).
- As conclusões sobre aprendizes reais não são generalizáveis a partir deste piloto.

---

## 4. Avaliação das questões específicas do briefing

- **Paridade de serialização Jev/Qwen:** confirmada, 100/100 objetos de histórico idênticos e reconstruíveis só a partir do prefixo (I1, M4).
- **P usa os mesmos eventos públicos:** confirmado. O mapeamento `lp-p-event-mapping-v1` usa alvo com y, co-tags como exposição e as durações simuladas (I1).
- **A indireção por códigos da v2 prejudica o modelo de 9B?** É plausível e não foi testada (M4). Não há evidência de que a v2 tenha alterado o conteúdo informacional: ela é sem perda, e a reconstrução confere.
- **O desempate alfabético infla o ranking do Qwen?** Sim, de forma substancial: 0,514 → 0,577. O `score_tied_pairs` existe no `metrics.json` mas não aparece no sumário (H1).
- **A recência do simulador favorece P?** Estruturalmente, há afinidade, já que ambos usam decaimento exponencial. Empiricamente, o efeito é pequeno, porque E* é quase constante (57% dos alvos avaliados têm E* ≈ 0,5, por causa dos co-tags). A vantagem de P vem do alpha, e um contador de frequência por subject quase a iguala (I1, H3).
- **STAPLE e amostragem:** a agenda é exógena, pareada e fixada antes das predições. A densidade de co-tags é alta e afeta a variância dos intervalos (H4).
- **Adapters:** P confere à mão. O corpo das requisições do Jev tem 21 perguntas Noul com `state = {history, subject_glossary}`. As respostas brutas do Qwen têm `finish_reason: stop`, 0 tokens de reasoning e parâmetros conforme o freeze (`deepinfra/bf16`, sem fallback, ZDR, `data_collection: deny`, temperatura 0, seed 1) [ARTEFATO].
- **Semântica das probabilidades:** o Jev é tratado como ORDINAL (`risk_by_subject = None`, sem métricas probabilísticas) [ARTEFATO]. O Qwen é tratado como probabilidade, mas é descalibrado e quase constante (H5).
- **Validade das métricas:** a concordância sobre 4 subjects por dia tem baixo suporte. A AUC por posição mistura dias e é sensível a empates (M5). O LL é afetado pela mudança de prevalência e de domínio (M2).
- **Contabilidade de custos:** reconcilia exatamente para Jev e Qwen. A premissa de P é inconsistente (L1).
- **Execução paralela:** a equivalência paralelo/sequencial foi testada em fixtures (W9). No run real, `snapshot_id` idêntico e entradas reconstruíveis afastam efeitos de concorrência sobre as entradas [REPRODUZIDO]. O ganho de concorrência relatado (~4,4×) é [RELATO].
- **Reprodutibilidade:** `metrics.json` saiu byte-idêntico e o QA idêntico (C6).

---

## 5. Correções exigidas antes de qualquer expansão (L6)

GO apenas recomendaria a expansão, nunca a iniciaria. Os itens abaixo são condição para reavaliar. Os que alteram metodologia são **DECISÃO DO PESQUISADOR**, a registrar num novo freeze (`lp1-freeze-v2`) **antes** de gerar novos dados, sem ajuste aos desfechos do piloto.

1. **(H2, C4) Operacionalizar e pré-registrar o padrão de esquecimento.** É preciso definir:
   - a medida de intervalo (recomendo dias desde a última prática em dia anterior, coerente com `last_day` do simulador, e reportar a variante só-alvo como sensibilidade);
   - a estatística, que deve ser a interação (efeito do intervalo em D) − (efeito em A), e não a comparação de nível;
   - o limiar e o tamanho mínimo de amostra.

   Também é preciso corrigir o rótulo "PRE-DECLARED" numa nova versão versionada da análise, sem sobrescrever a atual.
2. **(H4, M3) Recalibrar o simulador e a agenda, com validação offline antes de gastar.**
   - Dar a D uma componente lábil com meia-vida que diferencie intervalos de 1 dia de intervalos de ≥ 4 dias.
   - Reavaliar `co_tag_update_weight` e a política de co-tags no esquecimento.
   - Introduzir heterogeneidade exógena de espaçamento (por exemplo, dias de descanso ou frequências de subject desiguais, sorteados antes das predições).
   - Demonstrar com o mock determinístico e com as probabilidades de código que o contraste pré-registrado aparece com poder razoável.
   - Avaliar a amplificação das faixas pelo Haiku (solid 0%), mantendo DESCRIPTOR ou mudando de modo, por decisão explícita.
3. **(H1, H3, M5) Nova versão das regras de avaliação (`lp-eval-rules-v2`), congelada antes do L6.**
   - Métricas de ranking cientes de empates (empate = 0,5 sobre o escore bruto, ou o valor esperado sob desempate aleatório) como coprimárias.
   - `score_tied_pairs` e a fração de empates em destaque no sumário.
   - **Baselines de referência não competidores**: nulo alfabético, prevalência corrente e frequência por subject, sempre reportados ao lado.
   - Sensibilidade do LL ao ε (por exemplo, 1e-6 e 1e-3).
   - AUC rebaixada a secundária ou redefinida por dia.
4. **(H5, M4) Decidir o destino do Qwen.** As opções são:
   - (a) manter a configuração registrada e declará-lo explicitamente como degenerado;
   - (b) mudar a configuração de forma pré-registrada, por exemplo com reasoning limitado por teto de tokens ou decomposição por subject análoga à do Jev, mantendo a mesma informação;
   - (c) substituir o modelo.

   Em qualquer mudança, exigir antes um critério de não-degeneração num smoke em trajetória descartável (por exemplo, menos de 50% de empates) e um orçamento revisado.
5. **(M1) Contabilidade de tentativas do simulador.** Persistir toda resposta rejeitada (renomear, nunca sobrescrever) e manter um contador por lição no ledger. Sem isso, o C4(a) continua não verificável.
6. **(M2) Relatório probabilístico de P** com a ressalva explícita da mudança de domínio SLAM → STAPLE e LL por janela. Não interpretar o LL global como qualidade intrínseca de P.
7. **(L1) Unificar a premissa de custo de P** numa fonte só, documentada e marcada como premissa, com medição de CPU por thread se o custo for reportado.
8. **(L5) Reprodução não destrutiva:** adicionar `--out` ao `lp_evaluate.py` e corrigir `reproduction_ptbr.md` para gravar o QA e a avaliação fora do run, comparando hashes.
9. **(L2) Atualizar os rótulos de status** (`profiles_v1.json`, configuração de amostragem) para refletir a aprovação no novo freeze.
10. **(I6) Replicação (DECISÃO DO PESQUISADOR):** qualquer afirmação comparativa exige várias trajetórias por perfil. Com a variabilidade observada (±0,09 na concordância), diferenças de ~0,04 entre modelos não são detectáveis com 1 réplica.

---

## 6. Resumo para o coordenador

- **Veredito: REVISE.** C1, C2, C3, C5 e C6 estão atendidos. O C4 não está atendido: o padrão A/D não se confirmou e o item (a) não é verificável.
- **Severidades:** CRITICAL 0, HIGH 5, MEDIUM 5, LOW 5, INFORMATIONAL 6.
- **Principais achados:**
  - (H1) A concordância de 0,577 do Qwen cai para 0,514 com empates tratados como 0,5, e 335/388 pares estão empatados. Um ranqueador alfabético tem AUC 0,562, igual à dos competidores.
  - (H2) O padrão do C4 não foi operacionalizado no freeze, e a definição a posteriori foi rotulada como "PRE-DECLARED".
  - (H3) A prevalência corrente trivial (LL 0,661, Brier 0,234) supera P (0,755 / 0,261) e Qwen. A frequência por subject (concordância 0,615) supera Jev e Qwen. Todos os intervalos das diferenças incluem 0.
  - (H4) O próprio código do simulador não gera efeito de intervalo em D nesta agenda: a densidade de co-tags e a meia-vida curta saturam o esquecimento.
  - (H5) O Qwen é quase degenerado (88% de 0,5) desde o smoke.
- **Pontos fortes confirmados de forma independente:** integridade causal, paridade de informação, P bit-exata e com fingerprints preservados, custos reconciliados, `metrics.json` byte-reprodutível e 270 testes passando.

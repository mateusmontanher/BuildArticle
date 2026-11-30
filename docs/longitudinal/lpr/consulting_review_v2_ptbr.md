# Revisão independente de consultoria V2: remediação LP-R e piloto controlado LP2

Data: 2026-11-30. Revisor: consultor independente, que não participou da implementação.

**Escopo**
- Especificação LP-R, seções 5 a 16, com atenção à seção 15.
- Revisão original do LP1 (`docs/longitudinal/consulting_review_ptbr.md`).
- Freeze V2 `data/manifests/lp2_freeze_v2.json`: sha `b59e6ff7…`, fingerprint `9f10fbab…`, commit `83749c0`.
- Freeze pós-hoc V2.1 do Jev `data/manifests/lp2_freeze_v2_1_jev.json`: sha `e6e7997b…`, commit `200767a`.
- Runs `runs/longitudinal-pilot-v2/{lp2, lp2_jev_v2_1, llm_dev, simulator_diagnostics, qa}`.
- Código em `src/buildarticle/longitudinal/**` e `scripts/lp2_*`, `scripts/lpr_*`.

O HEAD avançou de `200767a` para `2a15ed0` durante a revisão. `2a15ed0` só traz anotações de tipo, a correção de um mock do Jev, documentação e QA, e não altera nenhum caminho de execução ao vivo do V2 [CÓDIGO].

**Método**
- Recomputei os números de destaque com código próprio, que não importa `buildarticle`. Os scripts estão em `runs/longitudinal-pilot-v2/consulting/` (`recompute.py`, `recompute2.py`, `lp1_check.py`, `uncertainty.py`, `parity_check.py`, `ledger_detail.py`), e as saídas ficaram ao lado de cada script (`*_out.json`).
- A única exceção é `p_target_only_check.py`. Ele usa o adaptador P do repositório como função sob teste, mas os snapshots, as perturbações e as comparações são meus.
- Não fiz chamadas pagas nem de rede, não alterei nenhum arquivo existente e não fiz commits.

Rótulos de evidência:
- **[REPRODUZIDO]**: recalculado de forma independente, a partir dos artefatos brutos.
- **[CÓDIGO]**: verificado por inspeção de código.
- **[ARTEFATO]**: verificado por leitura direta de artefatos armazenados (hashes, horários, conteúdo).
- **[RELATO]**: sustentado apenas por relatórios de implementação.
- **[NÃO VERIFICÁVEL]**: não há como verificar de forma independente.

---

## 1. Veredito

**REVISE.** GO, aqui, seria apenas uma recomendação de expansão e nunca autorizaria o L6.

A engenharia da remediação é sólida e resistiu a todas as verificações independentes:
- integridade e ordem temporal do freeze;
- atribuição só ao alvo;
- métricas cientes de empates;
- baselines;
- isolamento das janelas;
- ledger de orçamento;
- reprodução bit a bit de P.

Mesmo assim, a evidência ainda não sustenta recomendar a expansão, por quatro motivos:

1. **C4-V2 deu INCONCLUSIVE.** O mecanismo de esquecimento existe no gerador em expectativa (I esperado ≈ 0,134), mas não se materializou de forma demonstrável no LP2 (I observado = 0,019 < 0,05). Com uma trajetória por perfil, o desenho tem poder limitado. A premissa científica do L6 (retenção × frequência de uso) continua sem demonstração empírica fora do mock.
2. **A medição pré-registrada do Jev no LP2 é inválida** por um defeito no contrato de entrada. A correção V2.1 é pós-hoc e não restaura o status confirmatório.
3. **O LLM foi escolhido por desvio documentado da regra pré-declarada.** O desvio é defensável, mas ainda não foi ratificado pelo pesquisador.
4. **A prontidão para calendário irregular está só no nível de componentes**, e a matriz final de remediação e o bundle V2 ainda não existem.

BLOCKED não se aplica: nada impede tecnicamente a execução, e não houve vazamento, gasto fora do teto nem resultado fabricado.

Contagem: **CRITICAL 0 · HIGH 2 · MEDIUM 5 · LOW 6 · INFORMATIONAL 8.**

---

## 2. Tabela de achados

| ID | Severidade | Tema (seção 15) | Achado | Evidência |
|---|---|---|---|---|
| N1 | **HIGH** | Paridade temporal e de informação; integridade da comparação | Defeito no contrato de entrada do Jev V2 invalida a medição congelada do Jev (ver 3.1) | REPRODUZIDO + CÓDIGO |
| N2 | **HIGH** | Dinâmica de retenção; validade do C4-V2 | C4-V2 INCONCLUSIVE; o contraste existe em expectativa, mas não no realizado (ver 3.2) | REPRODUZIDO + ARTEFATO |
| N3 | MEDIUM | Seleção do LLM | Desvio da regra de fallback pré-declarada, pendente de ratificação (ver 3.3) | ARTEFATO + REPRODUZIDO |
| N4 | MEDIUM | Baselines; interpretação estatística | Nenhum competidor supera B2 de forma robusta (ver 3.4) | REPRODUZIDO |
| N5 | MEDIUM | Ablação histórica | Isolamento correto, mas só 30 pares por janela; custo confundido por cache (ver 3.5) | REPRODUZIDO |
| N6 | MEDIUM | Prontidão para calendário irregular | Prontidão só por componentes; engine e store ainda derivam o tempo do índice da lição | CÓDIGO + RELATO |
| N7 | MEDIUM | Integridade de artefatos | Matriz final de remediação inexistente; bundle V2 ainda não produzido | ARTEFATO |
| N8 | LOW | Freeze / governança | Decisões do coordenador pendentes de ratificação; `profiles_v2.json` ainda `PROPOSED_NOT_FROZEN` (repete L2) | ARTEFATO |
| N9 | LOW | Contabilidade de custos | Totais reconciliam, mas com ressalvas de medição (ver 3.6) | REPRODUZIDO + ARTEFATO |
| N10 | LOW | Tratamento de empates; reprodução | `tables_ptbr.md` não mostra empates nem a ressalva de domínio de P; reprodução grava dentro do run (ver 3.7) | ARTEFATO |
| N11 | LOW | Isolamento do simulador | O subagente Haiku vê `response_path` com o id da trajetória, que contém a letra do perfil (ver 3.8) | ARTEFATO |
| N12 | LOW | Engenharia | Gates registrados às 18:43 com falhas, e sem separar falhas pré-existentes das novas (ver 3.9) | ARTEFATO |
| N13 | LOW | Resíduos LP1 | L3 (duração gerada a partir do p latente) e L4 (identidade do Haiku por alias, tokens nulos) permanecem, documentados | CÓDIGO + ARTEFATO |
| I1 | INFO | Integridade | Freeze antes do primeiro dispatch; hashes e selos conferem (ver 3.10) | REPRODUZIDO + ARTEFATO |
| I2 | INFO | Atribuição só ao alvo (P) | P reconstruído 100/100 bit a bit; perturbar co-tags não altera P (ver 3.10) | REPRODUZIDO |
| I3 | INFO | Atribuição só ao alvo (simulador) | Sem atualização de co-tags no simulador (ver 3.10) | CÓDIGO + ARTEFATO |
| I4 | INFO | Isolamento do simulador | Nenhuma informação de preditor nos requests; predições só após a geração (ver 3.10) | REPRODUZIDO + ARTEFATO |
| I5 | INFO | LP1 | Reprodução exata do LP1 corrigido (seção 5) | REPRODUZIDO |
| I6 | INFO | Empates | Regra correta: escore bruto, empate = 0,5, sem desempate por id (ver 3.10) | REPRODUZIDO + CÓDIGO |
| I7 | INFO | Orçamento | Ledger único com reservas atômicas (ver 3.10) | CÓDIGO + REPRODUZIDO |
| I8 | INFO | Engenharia / estatística | Testes passam; enquadramento descritivo correto (ver 3.10) | REPRODUZIDO + ARTEFATO |

---

## 3. Detalhes

### 3.1 N1: defeito no contrato de entrada do Jev e como interpretar o V2.1

**O defeito**
- `serialize_history_calendar_v2` não tem legenda [CÓDIGO]. A serialização LP1 `compact-v2` explicava "1 = error"; a calendar-v2 deixou de explicar.
- O prompt do LLM declara "outcome 1 = error" [CÓDIGO, `llm_v2.py`]. As 136 perguntas Noul do Jev V2 não traziam nenhuma pista de codificação, e nenhuma das 136 requisições brutas tinha legenda [REPRODUZIDO, `parity_check.py`].
- O histórico era o mesmo para os dois: os 100 históricos completos do LLM são idênticos aos do Jev, ignorando a legenda. Houve paridade de conteúdo, mas não de semântica.

**Consequências medidas**
- Concordância do Jev V2 = **0,4194** (A 0,3345; D 0,4909) [REPRODUZIDO].
- A correlação de Spearman entre o escore do Jev e a taxa de erro do prefixo por subject é **−0,757** [REPRODUZIDO, n = 1.870 subject-dias]. Para comparação: P +0,904, LLM +0,717.
- O sinal já estava no smoke: a concordância do Jev foi 0,361 em 3 lições. O smoke foi aprovado e o sinal não gerou ação, contra o que pede a seção 12.3.
- Nem o QA pré-freeze nem o experimento de desenvolvimento aplicaram ao Jev fixtures semânticas de direção (seção 9.7), que só foram aplicadas aos LLMs.

**O V2.1**
- Freeze separado, rotulado `POST-HOC` e `post_hoc: true`, com registro do defeito.
- Commit `200767a` às 21:39:27Z, antes do `bind_run` do V2.1 às 21:39:36Z [ARTEFATO].
- Rodou sobre trajetórias byte-idênticas às do V2 [REPRODUZIDO]. Houve uma única reexecução: o ledger tem exatamente 136 chamadas Jev V2.1 e nenhuma outra variante.
- Concordância do Jev V2.1 = **0,5543** (A 0,5971; D 0,5182), Spearman com o histórico **+0,736** [REPRODUZIDO]. Mesmo assim, fica **abaixo de B2**: diferença −0,081, intervalo descritivo de 90% [−0,138; −0,026] por bootstrap de dias.

**Interpretação recomendada**
1. O Jev V2 (0,419) é uma **medição inválida** de um competidor por quebra de paridade semântica. Deve ser preservado e reportado como tal, e não como evidência sobre a capacidade do Jev.
2. O Jev V2.1 (0,554) é uma **análise suplementar pós-hoc e exploratória**. A correção é mínima, de princípio (restaura a legenda que o LP1 tinha) e foi congelada antes das chamadas, com trajetórias fixas, o que limita o risco de ajuste aos desfechos. Ainda assim, foi decidida depois de ver o resultado V2.
3. O LP2 **não tem resultado confirmatório do Jev**. Qualquer expansão precisa congelar a configuração V2.1 como contrato do Jev **antes** de gerar novos dados.
4. Gates obrigatórios antes de qualquer congelamento futuro:
   - fixtures de direção semântica para todos os competidores externos;
   - critério de não-inversão no smoke (por exemplo, correlação positiva entre escore e frequência de erro).

### 3.2 N2: C4-V2 e dinâmica de retenção

**O que foi feito corretamente**
- Definição de gap, bins, suporte mínimo (60), limiares (I ≥ 0,05; F_D ≥ 0,03; I estratificado > 0) e interpretação do INCONCLUSIVE congelados antes da execução [ARTEFATO].
- Suporte planejado 176/182 por perfil, igual ao realizado [REPRODUZIDO].

**Recomputação a partir dos eventos** [REPRODUZIDO]

| Perfil | n curto | erro curto | n longo | erro longo | F | 1ª exposição |
|---|---:|---:|---:|---:|---:|---:|
| A | 176 | 0,1420 | 182 | 0,1978 | 0,0558 | 0,286 (n = 42) |
| D | 176 | 0,2216 | 182 | 0,2967 | 0,0751 | 0,500 (n = 42) |

- I = F_D − F_A = 0,0194, e o veredito congelado é INCONCLUSIVE. O valor bate com `metrics.json`.

**Decomposição das fontes** [ARTEFATO; agregação minha a partir dos bins armazenados]

| Base das taxas | F_A | F_D | I |
|---|---:|---:|---:|
| Probabilidades do estado privado | 0,008 | 0,142 | **0,134** |
| Outcomes pretendidos (sorteio de Bernoulli) | 0,033 | 0,074 | 0,041 |
| Outcomes observados | 0,056 | 0,075 | 0,019 |

- O gerador produz a interação desejada nesta agenda: o H4 foi corrigido **no nível do mecanismo**.
- A realização com uma trajetória por perfil caiu na cauda inferior. Nos diagnósticos offline (20 seeds, renderização perfeita), I tem média 0,121 e DP 0,071, e o valor 0,019 equivale à 2ª menor seed das 20. A materialização pelo Haiku atenuou o I de 0,041 para 0,019.
- O A realizado (F_A 0,056) ficou bem acima do esperado (0,008). Ou seja, o ruído de A domina o resultado.

**Limitações do desenho**
- O estrato "período 26–50 × exposições 1–3" é estruturalmente vazio. O teste estratificado usa, na prática, 3 estratos.
- O IC de bootstrap por subject é [−0,074; 0,109].
- O desenho atual tem poder em torno de 85% só sob renderização perfeita. Com um único piloto, o C4 não confirma nem refuta o mecanismo.

**Recomendação**
- Antes do L6, fazer uma análise de poder com várias trajetórias por perfil e congelar o número de réplicas necessário para detectar I ≥ 0,05 com a atenuação de renderização observada (cerca de 50%).
- Não ajustar os limiares depois do LP2. O veredito INCONCLUSIVE deve ser mantido.

### 3.3 N3: seleção do LLM

**Ordem temporal** [ARTEFATO]
- Plano e critérios C1–C9 congelados no commit `b09d1c8` (20:54:24Z), 30 s antes da primeira reserva de desenvolvimento (20:54:54Z).
- O sha do plano em `docs/.../lpr3_dev_plan_frozen.json` é igual ao de `llm_dev/plan.json`.
- Seleção às 21:01:07Z e freeze às 21:13:55Z, antes de qualquer dado do LP2.

**O desvio**
- A regra mecânica (fewest failures) escolhia `deepseek_rank_cal2`. Essa variante tem τ de ordem de entrada 0,013, isto é, o ranking não é guiado por evidência, e concordância de desenvolvimento 0,471.
- A escolha `deepseek_prob_cal2` falha C3 (empates 0,267 contra o limite 0,25) e C6 (τ alfabético 0,408 contra 0,35), por pouco.
- Avalio o desvio como **cientificamente correto**, porque a regra pesava igualmente uma falha fundamental de informatividade e falhas marginais. É também transparente: está documentado como desvio, com alternativa e pendência de ratificação.
- **Procedimentalmente, porém, não é pré-registrado.** A comparação com 90 pares de desenvolvimento (0,622 vs 0,471) é ruidosa.

**Comportamento no LP2** [REPRODUZIDO]
- Não é degenerado: 2 dias com todos os subjects empatados (o dia 1 de cada perfil), mediana de 5 valores distintos por dia, moda 0,2 em 24%.
- Empates em 84/304 pares (27,6%), acima do limiar C3.
- Não aparece viés alfabético: τ médio entre escore e ordem alfabética de −0,019 (P −0,047; B2 −0,066), o que sugere que o C6 de desenvolvimento refletia os dados, e não um viés do modelo.
- Concordância 0,5658 (A 0,6475; **D 0,4970**). LL 0,5500 e Brier 0,1838, piores que B1 (0,5460 / 0,1806) e B2 (0,5419 / 0,1803).

O pesquisador precisa ratificar o desvio, ou rejeitá-lo e exigir um novo freeze, antes de qualquer expansão.

### 3.4 N4: baselines e interpretação estatística

**Baselines** [REPRODUZIDO, implementação própria das fórmulas congeladas]

| Baseline | Concordância micro | LL | Brier |
|---|---:|---:|---:|
| B1 | 0,5000 | 0,5460 | 0,1806 |
| B2 | 0,6349 | 0,5419 | 0,1803 |
| B3 | 0,6316 | 0,5735 | 0,1851 |

- Todos idênticos a `metrics.json`.

**Diferenças em relação a B2** (bootstrap descritivo por blocos de dia, estratificado por trajetória)

| Diferença | Valor | Intervalo de 90% |
|---|---:|---|
| P − B2 | +0,013 | [−0,011; 0,036] |
| LLM − B2 | −0,069 | [−0,111; −0,028] |
| Jev V2.1 − B2 | −0,081 | [−0,138; −0,026] |

- Em LL e Brier, B1 e B2 superam P (0,5755 / 0,1873) e o LLM.
- O H3 foi resolvido como método: os baselines estão implementados, são causais e foram congelados. O achado substantivo do LP1 persiste: **nenhuma arquitetura demonstra valor acima de um contador de frequência por subject**.
- O enquadramento estatístico do run está correto: nota descritiva, sem significância e com dependência declarada.
- Os intervalos acima não são inferenciais, por haver uma trajetória por perfil e pares dependentes.

### 3.5 N5: ablação histórica

**Isolamento** [REPRODUZIDO]
- 36/36 janelas têm exatamente os eventos dos dias D−N a D−1.
- Os 12 conjuntos de alvos conferem com os eventos.
- Nas 96 ocorrências de subject ausente da janela, o escore de P é **exatamente** o de cold start do dia 1. Não há vazamento de contadores, de última exposição nem de T anteriores à janela.

**Concordância por janela** [REPRODUZIDO; bate com `metrics.json`, 30 pares cada]

| Modelo | 5 d | 10 d | 20 d | completo |
|---|---:|---:|---:|---:|
| P | 0,450 | 0,700 | 0,833 | 0,867 |
| LLM | 0,583 | 0,767 | 0,767 | 0,767 |
| B2 | 0,600 | 0,800 | 0,833 | 0,850 |
| Jev V2 | 0,417 | 0,400 | 0,233 | 0,267 |
| Jev V2.1 | 0,500 | 0,667 | 0,583 | 0,617 |

**Limitações**
- Com 30 pares, o erro padrão fica em torno de ±0,09. Nenhuma diferença entre janelas ou arquiteturas é interpretável.
- 84,5% dos tokens de prompt do LLM vieram de cache [REPRODUZIDO, `attempts.jsonl`]. Por isso, o custo do histórico completo (US$ 0,0028) sai menor que o da janela de 20 dias (US$ 0,0073), e custo por janela não mede custo de contexto. É preciso reportar tokens não cacheados.

### 3.6 N9: contabilidade de custos

**Reconciliação** [REPRODUZIDO]
- Total comprometido: **US$ 0,386814572** em 613 reservas, todas `settled`, 0 `refused`, 0 abertas.
- Por componente:

| Componente | US$ |
|---|---:|
| Jev | 0,207223 |
| LLM (dev 0,140403 + smoke 0,001315 + LP2 0,047795) | 0,179591 |

- Teto global US$ 3,00 (Jev 0,80; LLM 2,20). Reservas totais ao longo do tempo: US$ 2,98, nunca simultâneas; o pico em aberto foi US$ 0,0446.

**Ressalvas de medição**
- O custo do Jev é **estimado** (tokens de entrada × 42 nano-USD), porque o provedor não reporta cobrança. O do LLM é **observado** (`usage.cost`).
- O tempo de CPU de P tem granularidade de aproximadamente 15,6 ms no Windows, e muitas chamadas registram `cpu_ms = 0,0`. O custo estimado de P (≈ US$ 5e-6) não é uma medição significativa.
- Os eventos `settle` do ledger de orçamento registram `primitive_evaluations: 0` para o Jev, enquanto os registros de predição dizem 21. Isso é um zero gravado para um valor não medido, contrário à seção 11.3.
- O simulador (assinatura) está corretamente como `null`, e não zero.

### 3.7 N10: apresentação e reprodução
- `tables_ptbr.md` não mostra pares empatados nem a fração de empates, apesar da recomendação H1, nem a ressalva de mudança de domínio SLAM → STAPLE para o LL de P (M2). Os números existem em `metrics.json` e na fig. 12.
- `reproduction_v2_ptbr.md` manda gravar `lp2_analysis.py --out runs/.../lp2/analysis`, dentro do run selado. O L5 está só parcialmente resolvido.

### 3.8 N11: isolamento do simulador
- O subagente Haiku vê `response_path`, que contém o id da trajetória (`lp2-A-r1` / `lp2-D-r1`) e, portanto, a letra do perfil.
- Isso não é informação de preditor, e o outcome é decidido pelo estado matemático. As discordâncias pretendido × observado foram 11/400 (A) e 17/400 (D) [REPRODUZIDO].
- Recomendo usar um caminho opaco.

### 3.9 N12: engenharia
- Os gates em `qa/quality_gates` (18:43) registram falhas:
  - ruff: 4 erros;
  - ruff format: 127 arquivos fora do formato (em todo o repositório, provavelmente pré-existentes);
  - mypy: 17 erros no código longitudinal.
- Não separam falhas pré-existentes das novas (seção 12.2).
- O commit `2a15ed0` declara mypy limpo no código longitudinal. Não reexecutei ruff nem mypy [RELATO].

### 3.10 Achados informativos

**I1: integridade** [REPRODUZIDO + ARTEFATO]
- Ordem temporal:

| Evento | Horário (UTC) |
|---|---|
| Commit do freeze V2 (`83749c0`) | 21:14:03 |
| `bind_run` do LP2 | 21:14:04 |
| Primeiro dispatch do simulador | 21:14:08 |
| Último evento do simulador | 21:33:13 |
| Início do replay e da ablação | 21:33:36 |

- O sha do freeze bate com o sidecar.
- Selos `events_sha256`/`meta_sha256` conferem nas 2 trajetórias.
- O sha da agenda `a52b8ce0…` confere com o freeze. A agenda pareada é idêntica entre A e D: 400/400 posições.
- Hashes do LP1 conferem: bundle `50ea9792…`, freeze `62ff7dd2…`, selos. O sha de `model.json` de P é `9ed355c3…`.

**I2: P e atribuição só ao alvo** [REPRODUZIDO]
- `p_target_only_check.py` reconstrói os 100 snapshots, com `snapshot_id` igual em 100/100, e as 100 predições de P com diferença máxima de **0,0**.
- Trocar aleatoriamente os co-tags do prefixo, mantendo os alvos, deixa P inalterado em 8/8 casos sob `target-only-v2`. Sob o mapeamento LP1, P muda em 8/8 casos.

**I3: simulador** [CÓDIGO + ARTEFATO]
- Em `simulator/lesson.py:230-236`, a atualização de prática de co-tags só ocorre com `attribution_version == "lp1"`.
- `co_tag_risk_weight = 0`.
- A verificação 3 do QA pós-LP2 recalcula as transições de estado com diferença 0.

**I4: isolamento do simulador** [REPRODUZIDO + ARTEFATO]
- A varredura dos 100 requests não encontrou `raw_scores`, `jev`, `deepseek`, `concordance` nem `risk_by_subject`.
- O ledger de tentativas tem 300 linhas, com 100 `dispatched`, 100 `accepted` e 1 tentativa por lição. O uso é `null` (desconhecido), não zero. O M1 está resolvido.

**I6: empates** [REPRODUZIDO + CÓDIGO]
- `evaluation_v2.concordance` usa o escore bruto com empate = 0,5 e não desempata por id.
- Minha implementação reproduz todos os valores.

**I7: orçamento** [CÓDIGO + REPRODUZIDO]
- `ledger_v2` usa `BEGIN IMMEDIATE` e soma o comprometido (reservas em aberto + liquidado) contra os tetos global e por componente.
- Na prática, a concorrência foi baixa: pico em aberto de US$ 0,045. A enforcement sob contenção alta foi testada só em fixtures (QA pré-freeze, verificação 9) [ARTEFATO].

**I8: engenharia e estatística**
- `pytest tests/longitudinal`: **468 passed** (93 s), reexecutado nesta revisão [REPRODUZIDO].
- O QA pós-LP2 deu 12/12 PASS (21:45:54Z, HEAD `2a15ed0`), com guardas somente-leitura sobre os runs [ARTEFATO]. Todos os números que verifiquei coincidem com os dele.
- O pré-freeze teve 2 FAILs na primeira execução: um espelho de validação do `gen_step` e o mock do Jev sem calendar-v2. Ambos foram corrigidos, e a reexecução deu 12/12 [ARTEFATO].
- O run usa nota descritiva e não reivindica significância [ARTEFATO].

---

## 4. Reconciliação dos achados originais

| Original | Status | Base |
|---|---|---|
| **H1** desempate por id | **RESOLVIDO** | Concordância sobre escore bruto com empate = 0,5, reproduzida no LP1 (0,63015 / 0,60052 / 0,51418; 388 = 179 + 209) e no LP2. Resíduo: empates fora do sumário (N10) |
| **H2** operacionalização do C4 | **RESOLVIDO** | Definição, bins, suporte, limiares e interpretação congelados antes da execução. Veredito recomputado. Limiares do coordenador pendentes de ratificação (N8) |
| **H3** baselines | **RESOLVIDO (método)**; achado substantivo persiste | B0–B3 causais e reproduzidos. Nenhum competidor supera B2 de forma robusta (N4) |
| **H4** contraste de retenção | **PARCIALMENTE RESOLVIDO** | Mecanismo presente em expectativa (I 0,134; offline 0,121 ± 0,071), não demonstrado no realizado (I 0,019, INCONCLUSIVE) (N2) |
| **H5** degeneração do Qwen | **PARCIALMENTE RESOLVIDO** | Qwen confirmado degenerado no desenvolvimento e substituído por DeepSeek não degenerado (2 dias empatados, que são o dia 1), mas por desvio da regra, pendente de ratificação, e com concordância nula em D (N3) |
| M1 tentativas do simulador | RESOLVIDO | Ledger e manifests completos [REPRODUZIDO] |
| M2 LL e domínio | PARCIAL | LL com clipping de 1e-6 congelado. Ressalva de domínio ausente do sumário (N10) |
| M3 faixas do simulador | RESOLVIDO | Prevalências 0,1825 / 0,285 dentro das faixas congeladas. Concordância pretendido/observado de 97,3% / 95,8% [REPRODUZIDO] |
| M4 paridade de decomposição | PARCIAL | Recorreu como quebra de paridade semântica no Jev V2 (N1). A decomposição continua diferente: Jev com 21 Noul, LLM com geração conjunta |
| M5 AUC entre dias | RESOLVIDO | AUC dentro do dia [CÓDIGO] |
| L1 custo de P | PARCIAL | Premissa única no freeze. Medição de CPU abaixo da resolução (N9) |
| L2 rótulos de status | PENDENTE | `profiles_v2.json` com `PROPOSED_NOT_FROZEN` (N8) |
| L3 duração a partir do estado latente | PENDENTE (documentado) | `lesson._duration(..., p)` (N13) |
| L4 identidade do simulador | PENDENTE (documentado) | Alias `haiku`, tokens nulos (N13) |
| L5 reprodução destrutiva | PARCIAL | QA com guardas somente-leitura; comando de análise ainda grava dentro do run (N10) |

---

## 5. Números reproduzidos independentemente (comparados com `metrics.json`)

| Grandeza | Meu valor | `metrics.json` | Confere |
|---|---:|---:|---|
| P concordância micro (crédito / pares; empates) | 0,648026 (197 / 304; 32) | 0,648026 | sim |
| P A / D | 0,676259 / 0,624242 | idem | sim |
| P LL / Brier | 0,575470 / 0,187336 | idem | sim |
| LLM (slot QWEN, DeepSeek) micro (crédito / pares; empates) | 0,565789 (172 / 304; 84) | 0,565789 | sim |
| LLM A / D | 0,647482 / 0,496970 | idem | sim |
| LLM LL / Brier | 0,550036 / 0,183758 | idem | sim |
| Jev V2 micro (empates) | 0,419408 (23) | 0,419408 | sim |
| Jev V2.1 micro (empates) | 0,554276 (17) | 0,554276 (`lp2_jev_v2_1`) | sim |
| B2 micro / LL / Brier | 0,634868 / 0,541866 / 0,180280 | idem | sim |
| B3 micro | 0,631579 | idem | sim |
| B1 LL | 0,546027 | idem | sim |
| Pares comparáveis A / D; dias sem pares | 139 / 165; 10 / 6 | 139 / 165; 16 | sim |
| C4: F_A / F_D / I | 0,055757 / 0,075112 / 0,019356 | idem | sim |
| C4: suporte curto / longo por perfil; 1ª exposição | 176 / 182; 42 | idem | sim |
| Ablação: 5 janelas × 5 modelos | ver 3.5 | idem | sim |
| LP1 corrigido P / Jev / Qwen / frequência | 0,630155 / 0,600515 / 0,514175 / 0,614691 | `lp1_reproduction.json` | sim |
| Ledger: total comprometido | **US$ 0,386814572** (613 settled) | soma dos grupos | sim |

O `metrics.json` do V2, gerado antes do V2.1, registra Jev 0,102505 e LLM 0,179591, somando 0,282096. A diferença de US$ 0,104718 para o total do ledger corresponde às 136 chamadas Jev do V2.1.

---

## 6. Recomendações (condições para reavaliar GO)

1. **Jev (N1).**
   - Congelar o contrato V2.1 como configuração do Jev para qualquer execução futura.
   - Reportar o Jev V2 como INVÁLIDO e o V2.1 como suplemento pós-hoc.
   - Adicionar fixtures de direção semântica para Jev e LLM e um critério de não-inversão no smoke e no QA pré-freeze.
2. **Retenção e C4 (N2).**
   - Fazer uma análise de poder offline, com a atenuação de renderização observada (I pretendido → observado ≈ 0,04 → 0,02).
   - Congelar várias trajetórias por perfil (decisão do pesquisador).
   - Manter os limiares e o veredito INCONCLUSIVE do LP2 sem reinterpretação.
   - Avaliar se o perfil A deve ter F esperado ≈ 0 por desenho, o que está documentado.
3. **Ratificações (N3, N8).** O pesquisador precisa decidir explicitamente sobre:
   - o desvio na seleção do LLM;
   - os parâmetros de D;
   - os limiares do C4;
   - a política de co-tags NONE.

   Atualizar `profiles_v2.json` para o status congelado.
4. **Calendário irregular (N6).** Levar o dia decorrido até o engine e o `TrajectoryStore` e testar a geração ponta a ponta, só com mock, antes de propor o L6.
5. **Ablação (N5).** Aumentar âncoras e trajetórias, ou declarar a ablação como apenas descritiva. Reportar tokens não cacheados e o custo sem efeito de cache.
6. **Entregáveis (N7, N10, N12).**
   - Produzir `remediation_matrix_final_ptbr.md` com estado final, evidência e resíduos.
   - Produzir o bundle V2 com o SHA-256.
   - Mostrar empates e a ressalva de domínio no sumário.
   - Fazer a reprodução gravar fora do run.
   - Separar falhas de gate pré-existentes das novas.
7. **Interpretação (N4).** Nenhuma comunicação deve afirmar superioridade de P, do LLM ou do Jev sobre um contador de frequência por subject com base no LP2.

**Prontidão para expansão futura.** A infraestrutura está pronta e auditável:
- contratos só ao alvo;
- métricas e baselines;
- janelas;
- ledgers;
- QA independente;
- reprodução bit a bit de P.

A base científica ainda não está pronta: o contraste de retenção não foi demonstrado no realizado, não há resultado confirmatório do Jev, e há decisões pendentes de ratificação. **L6 continua NÃO AUTORIZADO.** Este parecer não o autoriza em nenhuma hipótese.

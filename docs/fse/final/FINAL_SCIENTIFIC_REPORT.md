# FSE — Relatório científico final (Final Scientific Experiment, benchmark longitudinal de 100 dias)

Run `fse-100d-r2-v1` · BuildArticle · data de execução 2026-12-01 · relatório em pt-BR.
Este relatório consolida evidências para a redação posterior do artigo; não é o artigo e não é revisão por pares externa.

## 1. Status

| Etapa | Status | Evidência principal |
|---|---|---|
| FSE-0 preflight/freeze | COMPLETE | Freeze `fse-100d-r2-v1-freeze-20261201`, SHA-256 `051ac023d0a8f4bd796ec281567cf1ff682571433d01eb331bec337ba766ff02`, commit de código `5a10f97`; adendos financeiros de replay V1 `b7385372…` e V2 `247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90` (D-32, D-34) |
| FSE-1 geração (Haiku) | COMPLETE | 8/8 trajetórias seladas, 594/594 lições, 4.752/4.752 outcomes; gate independente PASS_WITH_NOTES |
| FSE-2 replay | COMPLETE | 594/594 âncoras com os 7 modelos; 594/594 avaliações após commit imutável |
| FSE-3 consolidação | COMPLETE | `fse3/results.json`, 23 tabelas, 12 figuras com dados; reprodução clean-room 2.927/2.927 |
| FSE-4 auditorias | COMPLETE | A integridade PASS; B reprodução numérica PASS (0/826 divergências); C engenharia/finanças PASS; D consultoria crítica SOUND_WITH_CAVEATS; E completude do bundle (ver §10) |

**Technical execution: COMPLETE. Scientific integrity: PASS** (com limitações de processo documentadas em D-40 e §9).

## 2. Escopo efetivamente realizado

- Perfis A (Regular Learner) e D (High Forgetting Learner), parâmetros LP2 intactos; perfil E excluído (D-25).
- Calendários diário (100 lições) e irregular (45 e 52 lições até o dia 100; sem extensão, sem lição forçada nos marcos).
- Duas réplicas por célula (A1, A2, D1, D2 × R1, R2): 8 trajetórias; 4 subjects × 2 exercícios por lição; agendas exógenas; target-only; correção STAPLE objetiva.
- Competidores: P FULL congelado (checkpoint `9ed355c3…`), Jev `jev-1.14.0` (escore ordinal, legenda corrigida prospectivamente), DeepSeek `deepseek/deepseek-v4.1-flash-1017` via DeepInfra fp8 (probabilidade de erro), B0 nulo, B1 prevalência suavizada, B2 frequência histórica suavizada (referência central), B3 α puro.
- Janela causal comum de 10 dias para **todos** os modelos (P e baselines inclusive; `replay/local.py:96-99`), âncora = cada lição.
- Ablação de informação histórica: retirada prospectivamente (D-33; não congelada).
- Haiku exclusivamente como simulador (594 subagentes `lp-student-simulator`, um request cego por subagente).

## 3. Métricas principais (dia 100, interseção comum de 594 âncoras, 1.508 pares comparáveis)

Concordância por pares tie-aware (maior é melhor). Macro = média das 4 células (média das réplicas dentro da célula); micro = pares agregados.

| Modelo | Macro | Micro | Empates de predição | AUC intra-dia | Log loss | Brier |
|---|---:|---:|---:|---:|---:|---:|
| P FULL | **0,5614** | **0,5696** | 368 | 0,5547 | 0,5032 | 0,1555 |
| B2 frequência | 0,5568 | 0,5613 | 693 | 0,5485 | 0,4821 | 0,1537 |
| B3 α puro | 0,5534 | 0,5574 | 693 | 0,5455 | 0,5113 | 0,1571 |
| DeepSeek (prob.) | 0,5404 | 0,5431 | 574 | 0,5342 | 0,4996 | 0,1551 |
| Jev V2.1 (ordinal) | 0,5165 | 0,5275 | 67 | 0,5257 | N/A | N/A |
| B1 prevalência | 0,5000 | 0,5000 | 1.508 | 0,5000 | **0,4789** | **0,1524** |
| B0 nulo | 0,5000 | 0,5000 | 1.508 | 0,5000 | N/A | N/A |

Métricas probabilísticas apenas para modelos com probabilidades válidas; Jev é ordinal e B0 é constante (sem conversão para probabilidade). Cobertura 100% para todos os modelos.

### Por célula (macro dia 100)

| Célula | P | B2 | B3 | DeepSeek | Jev |
|---|---:|---:|---:|---:|---:|
| A1 (A, diário) | 0,5812 | 0,5707 | 0,5655 | 0,5655 | 0,5561 |
| A2 (A, irregular) | 0,5450 | 0,5394 | 0,5394 | 0,5417 | **0,4438** |
| D1 (D, diário) | 0,5911 | 0,5701 | 0,5646 | 0,5460 | 0,5569 |
| D2 (D, irregular) | 0,5284 | 0,5471 | 0,5442 | 0,5085 | 0,5094 |

## 4. Diferenças pareadas e incerteza

Estimativa = diferença das macros; "amplitude R1–R2" = intervalo entre os dois blocos de réplica (com 2 blocos, o bootstrap do código congelado reduz-se exatamente a esse intervalo; **não é IC de 95%** e não há inferência — D-40; `inference_status = NOT_EVALUABLE_NULL_SYMMETRY_UNESTABLISHED`).

| Contraste | ≤ dia 50 | ≤ dia 100 (primário) | amplitude R1–R2 (≤100) | bloco 51–100 | índice de lição ≤45 (suporte comum) |
|---|---:|---:|---|---:|---:|
| P − B2 | +0,0100 | **+0,0046** | [−0,0019; +0,0111] | +0,0001 | +0,0083 |
| P − DeepSeek | +0,0128 | **+0,0210** | [+0,0065; +0,0355] | +0,0281 | +0,0166 |
| P − Jev | +0,0440 | **+0,0449** | [+0,0332; +0,0565] | +0,0300 | +0,0572 |
| P − B3 | +0,0109 | +0,0080 | [+0,0027; +0,0134] | +0,0046 | +0,0112 |

P − B2 por trajetória (≤100): A1-R1 +0,016; A1-R2 +0,005; A2-R1 −0,009; A2-R2 +0,020; D1-R1 0,000; D1-R2 +0,042; D2-R1 −0,014; D2-R2 −0,023. A vantagem de P sobre B2 equivale a 12,5 unidades de crédito em 1.508 pares e decorre de desempates que B2 deixa abertos; nos pares que B2 ordena, B2 é mais preciso (0,614 vs 0,592; auditoria D).

## 5. Longitudinal, retenção e C4

- P − B2: +0,0100 nos dias 1–50 e +0,0001 nos dias 51–100; mesma direção nas duas réplicas e compatível com LP2 (+4,17 pp → −0,87 pp). **Como todos os modelos usam a mesma janela de 10 dias, o declínio não pode ser atribuído à extensão do histórico (H1 não testável no FSE)**.
- Calendário: o desempenho cai no irregular para todos os modelos (P 0,5862 diário vs 0,5367 irregular). Comparações por tempo decorrido misturam volume e espaçamento; o eixo por índice de lição (suporte comum até 45) controla volume.
- C4 (regra original congelada): **MET** no primário D-07 (diário A1/D1, lições 1–50, outcomes observados): F_A = −0,034, F_D = 0,165, I = 0,200, interação estratificada 0,268. MET também na extensão a 100 lições, no irregular agregado e por réplica, exceto irregular R1 observado (INCONCLUSIVE, abaixo do suporte mínimo). Interpretação restrita (auditoria D): C4 funciona como **verificação de manipulação do simulador** (o esquecimento está programado no perfil D, com meia-vida limitada a ~4 dias, coincidente com o limiar "lacuna longa ≥ 4"); não é evidência sobre aprendizes reais. A estratificação efetiva usa 3 estratos (um estrato fica indefinido; auditoria B).

## 6. Divergências do simulador (achado metodológico)

127 de 1.013 erros pretendidos (12,5%) foram renderizados pelo Haiku como respostas aceitas pela correção STAPLE; nenhuma divergência na direção oposta. A taxa de erro observada (886/4.752) é menor que a pretendida em todas as trajetórias. O estado foi atualizado pelos outcomes observados, sem reamostragem (contrato). A hipótese de que isso ocorre "em itens fáceis" não é sustentada pelos dados (auditoria A-6).

## 7. Economia e Pareto

| Modelo | Natureza do custo | Custo | Latência mediana |
|---|---|---|---|
| DeepSeek | reportado pelo provedor (OpenRouter `usage.cost`) | US$ 0,2542 total, ≈ US$ 0,00043/inferência; estimativa por tokens × tarifa promocional congelada US$ 0,368 (o cache de prompt reduz o custo real) | 3,36 s (HTTPS ao vivo) |
| Jev | **desconhecido** (provedor não reporta custo); estimativa tarifária 7.664.949 tokens × US$ 0,042/M = **US$ 0,32** (não é fatura); ledger reteve US$ 1,573 como UNKNOWN_COST | ≈ US$ 0,00055/inferência (estimado) | 0,33 s |
| P FULL | computação local (estimativa, não fatura) | 0,0123 s CPU/predição | 12,6 ms (benchmark local) |
| B2 | computação local | 0,00012 s CPU/predição | 0,11 ms |

- Origem dos valores da tabela: US$ 0,2542 (DeepSeek) e 7.664.949 tokens (Jev) somam todos os envios registrados nos ledgers (Auditoria C §2), incluindo os smokes do FSE-0 e, no DeepSeek, as 2 respostas `CONTENT_COVERAGE` cobradas (os 13 reenvios idênticos foram todos DeepSeek; os 11 HTTP 429 não reportam custo). As tabelas do FSE-3 (`economics_summary.csv`) contam apenas as chaves de request do replay: US$ 0,2529 e 7.650.665 tokens; a diferença de tokens Jev (14.284) é exatamente o smoke sintético de 10 dias.
- Ledger combinado (principal + reenvios D-38): Jev US$ 1,573 comprometido (≤ US$ 2), DeepSeek US$ 0,265 (≤ US$ 2), global US$ 1,838 (≤ US$ 4). 13 reenvios idênticos documentados (11 HTTP 429, 2 `CONTENT_COVERAGE`).
- Contexto: entrada máxima Jev 14.416 tokens (22,5% do limite de 64k), DeepSeek 5.866 tokens; janela de 10 dias limita o crescimento (H3 trivialmente favorável).
- Pareto (desempenho × custo de API observado): P FULL na fronteira; B2 dominado apenas por P; DeepSeek e Jev dominados por P, B2 e B3. Desempenho × latência: P e B2 na fronteira; DeepSeek e Jev dominados. A fronteira de custo é quase degenerada (modelos locais com custo de API zero); custos locais e de API não são faturas comparáveis.
- Custo de geração Haiku (simulação): assinatura Claude Max 5x; custo monetário individual UNKNOWN; ≈ 8,7 milhões de tokens de subagente reportados pelo harness (não confundir com custo de inferência dos competidores).

## 8. Achados por hipótese e pergunta de pesquisa

| Item | Classificação | Base |
|---|---|---|
| RQ1 — modelos leves competem com Jev e LLM? | **Favorável (descritivo, neste simulador)** | P e B2 > DeepSeek > Jev em concordância; P − DeepSeek +0,021 e P − Jev +0,045 com mesmo sinal nas duas réplicas |
| RQ2 — atributos de P agregam valor a frequência/α? | **Inconclusivo vs B2**; fracamente favorável vs B3 e nos dias 1–50 | P − B2 +0,0046 com réplicas de sinais opostos; P pior em log loss/Brier que B1/B2 |
| RQ3 — quantidade/espaçamento/irregularidade | **Inconclusivo** | Ablação retirada (D-33); contraste de calendário confundido com volume |
| RQ4 — qualidade × custo × latência × histórico | **Favorável** para qualidade/custo/latência; inconclusivo para extensão do histórico | Pareto; janela fixa de 10 dias |
| H1 — vantagem P − B2 diminui com histórico extenso | **Inconclusivo** (direção compatível, mecanismo não testável) | +0,0100 → +0,0001; janela fixa |
| H2 — irregularidade/baixa retenção modificam vantagens | Parcialmente favorável (irregularidade); desfavorável/inconclusivo (retenção isolada) | P − B2 negativo em D2; Jev abaixo do acaso no irregular A2 |
| H3 — custos marginais e contexto crescem diferentemente | Favorável, trivialmente (janela limita contexto) | economia por marco |
| C4 | Favorável como verificação de manipulação; sem implicação sobre aprendizes | §5 |

Resultados negativos/inconclusivos explícitos: P não supera B2 de forma robusta; P tem calibração pior que B1/B2; Jev 1.14 fica abaixo do acaso no calendário irregular do perfil A (0,4438) nas duas réplicas, padrão que pode indicar problema semântico/serialização em janelas esparsas e merece investigação exploratória sem novos gastos; DeepSeek não supera baselines leves.

## 9. Limitações

1. Duas réplicas por célula: resultados descritivos; intervalos são amplitudes entre réplicas; nenhuma significância ou equivalência reivindicada.
2. Aprendizes simulados (perfis paramétricos + renderização Haiku); dificuldade de subjects/exercícios sorteada, o que neutraliza conhecimento linguístico prévio das LLMs (viés estrutural contra LLMs; auditoria D).
3. Janela causal de 10 dias para todos os modelos; nenhum modelo usa histórico mais longo.
4. Divergência unidirecional do renderizador (§6); identidade efetiva do Haiku não reportada pelo harness.
5. Perfil D é composto (não isola retenção); C4 reflete a mecânica do simulador.
6. Predições Jev/DeepSeek da lição 1 (histórico vazio) idênticas entre trajetórias e reutilizadas do smoke pré-freeze (D-35); 12 âncoras com janela vazia.
7. Processo: replay e análise-smoke das trajetórias irregulares começaram antes do fim da geração diária e do gate FSE-1 (D-40); o hash do freeze entrou no git após o início da geração (mitigado pelo commit `57e6201` com conteúdo idêntico; auditoria A-1); hashes de replay desatualizados no freeze corrigidos antes de qualquer chamada (D-34).
8. Custos Jev desconhecidos (somente estimativa); precisão do ledger congelado exigiu reconciliação (D-36); tetos dos ledgers de reenvio são verificados a posteriori, não aplicados antes de cada chamada (auditoria C-1).
9. Um par de línguas (inglês → português, STAPLE); licença CC BY-NC; redistribuição requer autorização do pesquisador.

## 10. Integração com evidências anteriores (sem pooling)

- SLAM (dados reais): P validado como preditor; contribuição incremental de atributos decrescente com histórico — consistente em direção com H1, mas o FSE não testa a extensão do histórico.
- LP1: P 0,6302, Jev 0,6005, Qwen 0,5142, B2 retrospectiva 0,6147 (REVISE).
- LP2: micro P 0,6480, B2 0,6349, B3 0,6316, DeepSeek 0,5658; Jev V2 inválido; Jev V2.1 0,5543 **pós-hoc/exploratório**; C4-V2 inconclusivo.
- FSE: primeira evidência prospectiva de Jev com legenda corrigida (0,5165 macro); o ordenamento P ≳ B2 > B3 > DeepSeek > Jev do LP2 se mantém, com margens menores e concordâncias absolutas mais baixas (simulador e agenda diferentes; não comparar níveis absolutos entre experimentos).

## 11. Auditorias (FSE-4)

| Auditoria | Veredito | Destaques |
|---|---|---|
| A — integridade científica | PASS (achados MINOR) | freeze e adendos antes dos dados; causalidade, target-only e paridade verificados (19 âncoras/38 requests); reenvios idênticos e acionados só por HTTP/schema; D-40 registra o olhar intermediário |
| B — reprodução numérica | PASS | 826 comparações independentes, 0 divergências; intervalos de 2 blocos = amplitude das réplicas |
| C — engenharia e finanças | PASS | cadeias dos 4 ledgers íntegras; 1.172 chaves cache ↔ ledger; tetos respeitados; `tests/fse` 789 passed, 1 skipped; 71/71 artefatos congelados íntegros |
| D — consultoria crítica | SOUND_WITH_CAVEATS | rótulo dos intervalos, janela comum de 10 dias, C4 como checagem de manipulação, viés estrutural contra LLMs, Jev abaixo do acaso no irregular |
| E — completude do bundle | ver `FSE4_AUDIT_E_BUNDLE_V3.md` ao lado do ZIP final (não pode estar dentro do ZIP que audita); histórico: V1 INCOMPLETE (empacotamento), V2 INCOMPLETE (R6, `mtime`) — ambos corrigidos | executada sobre o ZIP final |

Relatórios: `audits/FSE1_GATE_REVIEW.md`, `audits/FSE4_AUDIT_A_INTEGRITY.md`, `audits/FSE4_AUDIT_B_REPRODUCIBILITY.md`, `audits/FSE4_AUDIT_C_ENGINEERING_FINANCE.md`, `audits/FSE4_AUDIT_D_CRITICAL.md`. Auditorias internas por subagentes não substituem revisão por pares externa.

## 12. Evidências para o artigo (mapa)

- Methods: `docs/DECISION_LOG.md` (D-25..D-40), `manifest/`, `code/`, `raw/fse1/.../spec.json`, `processed/fse3/results.json` (`scope_notes`, `design`).
- Results: `processed/fse3/tables/performance_models.csv`, `paired_contrasts.csv`, `paired_trajectory_differences.csv`, `longitudinal_groups.csv`, `cumulative_by_*.csv`, `c4_*.csv`, `economics_*.csv`, `pareto_points.csv`; figuras `processed/fse3/figures/fig01..fig12` com CSV subjacente.
- Discussion/Limitations: §§8–10 e auditorias D e A.
- Explorações sugeridas sem novos gastos (auditoria D): teto oráculo a partir do recall latente do simulador; tabela de empates; inspeção dos requests Jev em A2; baseline B2 com desempate por recência.

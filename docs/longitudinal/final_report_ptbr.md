# Relatório final — Piloto longitudinal controlado de dois perfis (P × Jev × Qwen)

Data: 2026-11-30 · Run: `runs/longitudinal-pilot-v1` · Freeze `lp1-freeze-v1` (fingerprint `70e7c740…`, commit `65c7abc`). Revisão independente: `docs/longitudinal/consulting_review_ptbr.md`.

## A. Status executivo

| Marco | Status |
|---|---|
| L0 PREFLIGHT | **COMPLETE**: decisões D1–D17 aprovadas pelo pesquisador em 2026-11-30 |
| L1 IMPLEMENTATION | **COMPLETE**: W1–W9 integrados; 270 testes |
| L2 SMOKE TEST | **COMPLETE**: mock com 50 dias e ao vivo com 3 dias; defeitos SF-1 a SF-5 corrigidos antes do freeze |
| L3 EXPERIMENTAL FREEZE | **COMPLETE**: `data/manifests/lp1_freeze_v1.json` |
| L4 CONTROLLED PILOT | **COMPLETE**: 2 trajetórias × 50 dias, 100 lições, 800 outcomes, 300/300 model-days OK |
| L5 AUDIT AND REVIEW | **COMPLETE**: QA independente 10/10 PASS e consultoria independente |
| L6 | **EXPANSION NOT AUTHORIZED** (não iniciada) |
| **PILOT VERDICT** | **REVISE** |

- **Perfis:** A (regular) e D (esquecimento elevado), uma trajetória cada.
- **Modelos:** P (FULL congelado), Jev (`jev-1.14.0`, Noul ordinal) e Qwen (`qwen/qwen3.5-9b`, DeepInfra bf16).
- **Bloqueios para expansão:** os 5 achados HIGH da consultoria e o critério C4 não atendido (seção G).

## B. Execução paralela

Sete agentes (W1–W7, com W8 junto de W6) rodaram simultaneamente a partir de contratos comuns. Houve ~83 min de trabalho de agentes em ~19 min de relógio, uma concorrência de ~4,4×. W9 (QA) rodou em paralelo ao replay, e a consultoria correu de forma independente. Não houve worktrees por falta de disco (2,1 GB); o isolamento foi por propriedade de módulos, com um único coordenador fazendo commits.

Na execução do L4:
- **Geração:** as 2 trajetórias avançaram em paralelo, com 2 subagentes Haiku por dia e barreira causal diária: 100 lições em 18,7 min e 0 respostas inválidas.
- **Replay:** 2 trajetórias em paralelo, com os 3 adapters concorrentes por dia sobre o mesmo snapshot: 300 inferências em 6,6 min.

Incidentes: colisão de chave de ledger ao re-executar um snapshot (SF-5, corrigida antes do freeze). Não houve 429 nem estouro de orçamento. A equivalência entre execução sequencial e paralela foi provada nos testes W9/W6. Detalhes em `parallel_execution_report_ptbr.md`.

## C. Configuração experimental

- **Simulador:** Claude Haiku 5.5 como subagente `lp-student-simulator`, em modo DESCRIPTOR (o Haiku escreve a tradução a partir de um descritor de domínio; a correção por respostas aceitas do STAPLE decide o y). Durações simuladas pelo código.
- **P:** `runs/p-m2m3-final-v1/model.json` sha `9ed355c3…`, m=10, h=1, C=0,1, X=[α,E*,V,T], com prior e fills de treino. Fingerprints preservados antes e depois do piloto.
- **STAPLE:** en→pt, 21 subjects elegíveis (P30 sem `attributive_adjective`), 4.981 itens, banco `28ab38f7…`.
- **Amostragem:** exógena e pareada (mesma agenda para A e D), seed 20261130, 4 subjects × 2 exercícios = 8 por lição, agenda `560be0b3…`.
- **Histórico:** `lp-history-compact-v2`, sem truncamento, alias opaco do estudante, idêntico para Jev e Qwen.

## D. Resultados científicos (descritivos: 1 trajetória por perfil, sem inferência)

**Agregado dos 2 perfis, 800 observações, visão FULL = interseção (100% de cobertura):**

| Modelo | Log Loss | Brier | Concordância (pares observáveis) | AUC | Cobertura | Custo total | Latência média |
|---|---:|---:|---:|---:|---:|---:|---:|
| P | 0,755 | 0,261 | **0,637** | 0,568 | 100% | US$0,000014 (equiv., premissa) | 11,7 ms |
| Jev | indisponível (ordinal) | indisponível (ordinal) | 0,595 | 0,574 | 100% | US$0,062 (estimado) | 342 ms |
| Qwen | 1,134 | 0,264 | 0,577 (0,514 com empates = 0,5) | 0,568 | 100% | US$0,083 (observado) | 7,75 s |

**Por perfil:**

| Modelo | LL A | Brier A | Conc. A | LL D | Brier D | Conc. D |
|---|---:|---:|---:|---:|---:|---:|
| P | 0,711 | 0,243 | 0,642 | 0,800 | 0,280 | 0,632 |
| Jev | — | — | 0,581 | — | — | 0,608 |
| Qwen | 0,803 | 0,248 | 0,587 | 1,465 | 0,280 | 0,569 |

**Evolução longitudinal:**
- P e Jev melhoram após o dia 20. A concordância de P passa de 0,584 (dias ≤ 20) para 0,679 (dias > 20); a de Jev, de 0,538 para 0,642. O Qwen fica estável: 0,566 e depois 0,586.
- O LL de P cai de 0,986 para 0,602, em parte porque a prevalência observada cai. Isso não é ganho causal.

**Calibração:** P prevê em média 0,299 contra uma prevalência observada de 0,374; no dia 1 prevê 0,078 (prior do SLAM) contra 45–55% observados. Isso é mudança de domínio, não aprendizagem.

**Ressalvas decisivas (consultoria):**
- (i) O Qwen deu exatamente 0,5 em 88% dos subject-days. Em 335 de 388 pares, seu ranking vem do desempate alfabético.
- (ii) Baselines triviais, fora do protocolo congelado e calculadas após os resultados, igualam ou superam os competidores. A prevalência corrente tem LL 0,661 e Brier 0,234; a frequência de erro por subject tem concordância 0,615.
- (iii) Os intervalos day-block das diferenças entre modelos incluem 0.

## E. Resultados operacionais

| | P | Jev | Qwen |
|---|---|---|---|
| Requisições | 0 (local) | 100 | 100 (0 retries) |
| Tokens | — | 1.475.134 de entrada (média de 14,8k/dia; de ~6k no dia 1 a ~22k no dia 50) | 759.282 de entrada, 50.179 de saída, 0 de reasoning |
| Custo | ~US$0,000014 (CPU 1,1 s × premissa c7i.large, não observado) | US$0,0620 (estimado: tokens × US$42/bilhão) | US$0,0835 (observado, OpenRouter) |
| Latência | média 11,7 ms, p95 23 ms | média 342 ms, p95 413 ms | média 7,75 s, p95 12,6 s |

- **Overhead comum:** simulador Haiku via assinatura (US$0 de API; custo econômico não alocado), além de correção, harness e avaliação locais.
- **Gasto externo total:** piloto US$0,145 mais smoke US$0,020 ≈ **US$0,17 de US$2,25 autorizados**.
- **Estimativa de expansão:** cerca de US$0,073 de API por trajetória adicional de 50 dias (Jev US$0,031 + Qwen US$0,042), mais 50 lições Haiku. Por exemplo, 30 trajetórias ≈ US$2,2 de API e ~1.500 lições Haiku.
- **Custos iniciais** (engenharia de dados, treino de P): registro histórico incompleto.

## F. Simulador e avaliação metodológica

- **O Haiku seguiu os descritores quase deterministicamente:** 0% de erro em itens "solid", ~37% em "partial", 58% em "fragile" e 80–93% em "mostly-forgotten". A correção independente divergiu da intenção em vários itens: respostas "erradas" que eram traduções aceitas.
- **Prevalência:** A ficou em 0,3325 (45% → 19% ao longo dos 50 dias); D em 0,415 (55% → 34%). D erra mais e melhora menos, mas ambos ficaram acima das faixas pretendidas.
- **C4 (padrão de esquecimento pré-declarado) NÃO atendido:** erro após intervalo ≥ 4 dias de 0,40 em A e 0,40 em D (n = 25 cada). A sensibilidade só por alvo (não pré-declarada) dá D 0,41 contra A 0,32. A consultoria mostra que o próprio simulador quase não produz o contraste: D esquece em 1–2 dias, e a densidade de co-tags (~4 por exercício) faz a maioria dos intervalos ser de 1 dia.
- **Durações simuladas:** mediana de 20 s (A) e 18,6 s (D).
- **Ameaças à validade:**
  - Dois perfis simulados não são uma população humana.
  - O esquecimento exponencial do simulador é próximo do E* de P.
  - Houve mudança de domínio SLAM → STAPLE para P.
  - O Qwen, sem reasoning, ficou quase degenerado.
  - As tarefas diferem: o Jev responde por subject, e o Qwen produz 21 probabilidades numa saída.

## G. QA e consultoria

- **QA independente (W9):** 10/10 PASS, com recomputação de snapshots, agenda, isolamento, correção (800/800), probabilidades de P (diferença máxima de 3,3e-16), rankings, associações, métricas (78 comparações, diferença 0), ledger e cobertura. Sequencial e paralelo são equivalentes; perturbar os preditores não altera agenda nem histórico.
- **Engenharia:** 270 testes passam, ruff limpo, mypy strict limpo em 52 arquivos e `uv lock --check` OK. Em débito técnico pré-existente, fora deste escopo, ficam 124 arquivos antigos sem `ruff format`.
- **Consultoria: REVISE.** Contagem: 0 CRITICAL, 5 HIGH, 5 MEDIUM, 5 LOW e 6 INFORMATIONAL. C1, C2, C3, C5 e C6 foram atendidos; C4 não.
- **Correções antes do L6** (todas exigem decisão do pesquisador e um novo freeze):
  1. Operacionalizar o C4 e um teste de interação A×D.
  2. Recalibrar o perfil D, o tratamento de co-tags e o espaçamento, e validar offline.
  3. Adotar métricas tie-aware, contagem de empates visível e baselines triviais congeladas.
  4. Decidir sobre o Qwen (reasoning e prompt).
  5. Adicionar contador de tentativas do simulador.
  6. Registrar a ressalva de domínio para as probabilidades de P.
  7. Unificar a premissa de custo de P.
  8. Revisar os rótulos de status.
  9. Definir o número de réplicas por perfil.

Os itens não metodológicos de reprodução já foram corrigidos (o QA não sobrescreve mais o QA selado).

## H. Handoff de artefatos

- **Relatório:** `docs/longitudinal/final_report_ptbr.md`.
- **Freeze:** `data/manifests/lp1_freeze_v1.json` (cópia em `runs/longitudinal-pilot-v1/manifests/freeze_v1.json`).
- **Adapters:** `src/buildarticle/longitudinal/adapters/{p_adapter,jev_adapter,qwen_adapter}.py`.
- **Simulação:** `runs/longitudinal-pilot-v1/simulator/<tid>/`, com requisições e respostas Haiku e os estados privados.
- **Históricos:** `runs/longitudinal-pilot-v1/trajectories/<tid>/events.jsonl` e seal.
- **Predições:** `runs/longitudinal-pilot-v1/predictions/<MODELO>/<tid>.jsonl` e respostas brutas em `raw/`.
- **Métricas:** `runs/longitudinal-pilot-v1/evaluation/metrics.json` e `tables/`.
- **Custos:** `runs/longitudinal-pilot-v1/ledger/` e `analysis/cost_summary.json`.
- **Figuras:** `runs/longitudinal-pilot-v1/evaluation/figures/` (12 figuras, SVG + CSV/JSON).
- **Consultoria:** `docs/longitudinal/consulting_review_ptbr.md`.
- **Bundle:** `data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip`, com SHA-256 em `.zip.sha256`.
- **Reprodução:** `docs/longitudinal/reproduction_ptbr.md`.

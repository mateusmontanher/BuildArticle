# Execução paralela — LP-R / LP2

Fonte dos tempos: `runs/longitudinal-pilot-v2/parallel/workstream_log.jsonl` (UTC) e os
commits do Git (horário local UTC−3). Este documento separa o que de fato rodou em paralelo
do que estava apenas planejado.

## Restrições de recursos

- Havia 3,2 GB livres em disco, o que não permitia worktrees Git por agente. O isolamento foi
  feito por **propriedade de arquivos sem sobreposição**: cada agente recebeu uma lista
  fechada de arquivos e só o coordenador fez commits.
- Uma sessão anterior (Codex) foi interrompida por limite de uso e deixou primitivas V2 sem
  commit. Elas foram preservadas no commit 5030b42 antes de qualquer outra mudança.

## Workstreams, executores e propriedade

| Workstream | Executor | Arquivos próprios | Início–fim (UTC) | Paralelo real |
|---|---|---|---|---|
| W1A/W1B/W4A — simulador, agenda, C4, janelas | coordenador | `simulator/*`, `agenda_v2.py`, `history_windows.py`, `lpr_simulator_*`, `lp2_*` | 20:26 → ~21:14 | sim, junto com W2, W3A e WQA |
| W2A/W2B — métricas, baselines, reprodução LP1 | agente em background | `scientific_v2.py`, `lpr_lp1_reproduce.py` e testes | 20:26:34 → 20:38:32 | sim |
| W3A — adapter LLM e fixtures | agente em background | `adapters/llm_v2.py`, `sensitivity_fixtures_v2.py` e testes | 20:26:34 → 20:38:32 | sim |
| W3B — experimento de desenvolvimento | processo Python com 5 threads (uma por variante) | `llm_dev/*` | 20:54:53 → 20:59:35 | sim (5 variantes simultâneas) |
| W4B — ledgers e instrumentação | coordenador | `ledger_v2.py` (escopo por run), `lp2_gen_step.py` | intercalado | — |
| WQA — QA independente | agente em background | `lpr_independent_qa.py` e testes | 20:58:38 → ~21:11 (pré-freeze); pós-LP2 a partir de 21:42 | sim |
| LP2-GEN — 100 lições | coordenador + 100 subagentes Haiku | `lp2/simulator`, `lp2/trajectories` | 21:14:04 → 21:33:17 | A e D simultâneos em cada rodada; ordem cronológica dentro de cada trajetória |
| LP2 replay P | processo próprio, só P | `predictions/P` | 21:33:32 → 21:33:35 | sim |
| LP2 replay Jev + LLM | processo, 2 workers de trajetória | `predictions/JEV`, `predictions/QWEN` | 21:33:36 → 21:36:34 | sim |
| LP2 ablação (3 threads) | processo | `ablation/` | 21:33:38 → 21:35:42 | sim, concorrente com o replay |
| V2.1 Jev (replay + ablação) | 2 processos | `lp2_jev_v2_1/` | 21:39:36 → 21:40:28 | sim |
| Consultoria independente | agente em background | `consulting_review_v2_ptbr.md` | 21:41:29 → (ver relatório) | sim, junto com o QA pós-LP2 |

## Barreiras de integração e caminho crítico

1. Checkpoint 5030b42, seguido do início das frentes paralelas.
2. Integração de W2 e W3A, depois o plano de desenvolvimento congelado (b09d1c8, antes de
   qualquer chamada ao vivo).
3. Experimento de desenvolvimento e seleção do LLM.
4. Smoke test com 3 lições por perfil, chamadas reais a Jev e DeepSeek e ledger compartilhado.
5. QA independente pré-freeze. Encontrou 2 defeitos; após correção, 12/12.
6. **Freeze V2** (83749c0), antes do primeiro dispatch do LP2.
7. Geração das 100 lições. É o caminho crítico (≈ 19 min), porque cada lição de uma trajetória
   depende do estado privado da lição anterior.
8. Replay de P, Jev e LLM e ablação em paralelo (≈ 3 min).
9. Análise, QA pós-LP2 e consultoria em paralelo, depois o bundle.

## Equivalência sequencial e paralela

- `tests/longitudinal` contém testes de equivalência entre replay paralelo e sequencial
  (W9, LP1), que continuam passando.
- O replay consolidado sobre os três modelos reutilizou 300/300 registros com zero chamadas
  novas, o que confirma idempotência e retomada.
- O QA pós-LP2 recalcula P sequencialmente sobre snapshots e compara com o replay paralelo
  (ver `qa/post_lp2`).

## Incidentes de provedor e de rate limit

- Nenhum HTTP 429 ou 5xx no LP2 (0 retries em P, Jev e LLM).
- No desenvolvimento, a primeira execução foi recusada localmente pelo gate do transporte
  (`LIVE_CALLS_NOT_AUTHORIZED`): zero chamadas e zero custo, evidência preservada em
  `predictions_refused_not_authorized_run1.jsonl`.
- No desenvolvimento (não no LP2), as variantes de ranking direto tiveram outputs inválidos:
  29% no Qwen e 4% na DeepSeek. Nenhuma delas entrou no LP2.

## Commits

5030b42 → b09d1c8 → 5c11eee → cf0ce6e → 83749c0 (freeze V2) → 9303881 → 200767a (freeze V2.1
Jev) → commits finais de análise e bundle.

# FSE-1 — Revisão independente do gate de geração

- Data: 2026-12-01
- Revisor: validador independente (não escreveu o código de geração)
- Script: `scripts/fse1_independent_check.py` (novo; nenhum arquivo existente foi alterado)
- Comando: `.\.venv\Scripts\python.exe scripts\fse1_independent_check.py`
- Relatório JSON: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse1\reports\FSE1_INDEPENDENT_CHECK.json`
- Manifesto: `FSE0_FREEZE.json`, sha256 `051ac023…ff02` (confere com o valor retido, o sidecar e o `HANDOFF_FSE1.json`)

## Método

O script reimplementa a partir dos contratos documentados: JSON canônico, hashes de spec, registro, seal e ledger, cadeia de estado, sorteio de intenção `keyed_uniform` e fórmula de recall. Nenhuma função de verificação do engine foi chamada (`verify_trajectory`, `build_seal_document`, `verify_rows`, `spec_from_document`, `freeze.verify_*`).

Só dois componentes do repositório entram como oráculos: `AcceptedAnswerCorrector` (`lp-correction-v1`) e `load_bank`. Antes do uso, o sha256 de `correction.py`, `staple.py` e `longitudinal/contracts.py` foi comparado com o manifesto congelado. Os 50 artefatos de geração congelados também conferem com a árvore atual.

Controle negativo: o script foi rodado numa cópia em scratch com três adulterações (texto de uma resposta em D1-R1 L7, um `observed_y` em A1-R2 L50 e o contador de um sujeito não-alvo em D2-R1 `state_d010`). O resultado foi FAIL, e as três foram detectadas nas verificações 4, 5, 6 e 8. A cópia sem adulteração deu PASS_WITH_NOTES, idêntica à execução real.

## Veredito por verificação

| # | Verificação | Veredito | Asserções | Anomalias |
|---|---|---|---|---|
| 1 | Vínculo ao manifesto | PASS | 99 | 0 |
| 2 | Calendário/horizonte | PASS | 7.196 | 0 |
| 3 | Agenda/identidade dos exercícios | PASS | 12.482 | 0 |
| 4 | Integridade de resposta/correção | PASS_WITH_NOTES | 35.046 | 0 |
| 5 | Cadeia causal | PASS_WITH_NOTES | 4.142 | 0 |
| 6 | Atualização somente do alvo | PASS_WITH_NOTES | 26.144 | 0 |
| 7 | Ledger de tentativas | PASS | 4.933 | 0 |
| 8 | Seal | PASS_WITH_NOTES | 208 | 0 |
| 9 | Cobertura | PASS | — | — |

**Veredito geral: PASS_WITH_NOTES.** Não há anomalias de integridade. As notas abaixo tratam de limites do que foi possível verificar e de lacunas de documentação.

### Detalhes do que foi verificado

1. **Vínculo ao manifesto.** Para as 8 trajetórias, `spec_sha256` = sha256(JSON canônico da spec sem o campo `spec_sha256`), e esse valor confere com o manifesto e com o HANDOFF. Também conferem:
   - os hashes internos de `elapsed_days` e `agenda`;
   - `initial_state_sha256` contra `state_d000`;
   - seed, banco e identidade contra `design_100day_v1.json`;
   - o sha do design contra `design_file_sha256`.
2. **Calendário/horizonte.** O número de lições bate com o design: 100/100/45/52/100/100/45/52. Os dias são estritamente crescentes, com d1 = 1 e último dia = 100 em todas as trajetórias. Nos calendários diários, os dias são exatamente 1..100. Arquivos `d001..dNNN` e `state_d000..dNNN` são consecutivos, sem arquivos extras. Os timestamps das exposições caem dentro do dia correto e são estritamente crescentes.
3. **Agenda/identidade dos exercícios.** A agenda da spec é igual ao cronograma do design. Cada lição tem 4 sujeitos distintos × 2 exercícios, sem exercício repetido. Nas exposições, `exercise_id`, `subject_id`, `all_tags`, posição e identificadores batem com a agenda. As tags de cada slot conferem com o banco STAPLE. Os ids dos arquivos de request batem com os da lição.
4. **Integridade de resposta/correção.**
   - O sha do arquivo de resposta é igual a `accepted_response_sha256` e às linhas `response_received`/`response_accepted` do ledger nas 594 lições.
   - Cada JSON de resposta tem exatamente 8 entradas, em ordem e com as chaves exatas.
   - A correção STAPLE foi recomputada nas 4.752 respostas: `observed_status`/`observed_y` conferem em todas, e `correction_id` e `response_text_sha256` são reproduzíveis.
   - `request_core_sha256` foi recomputado e confere com o registro e o ledger.
   - O `intended_outcome` do request confere com `intended_y`.
   - As flags de divergência e os contadores (registro e ledger, por posição) são consistentes.
5. **Cadeia causal.**
   - `prev_state_chain_sha256`/`state_chain_sha256` foram recomputados e encadeiam de 0 a n.
   - O sha de cada `state_dk` confere com o registro.
   - No ledger, o `request_written` da lição k vem depois do `lesson_committed` de k−1 em todas as transições.
   - Nos mtimes do sistema de arquivos, o request k é posterior ao registro e ao estado k−1, e a ordem é sempre request ≤ resposta ≤ registro.
6. **Atualização somente do alvo.**
   - Entre `state_d(k−1)` e `state_dk`, só mudam entradas dos 4 sujeitos-alvo, e co-tags nunca mudam.
   - Os deltas de `attempts`/`correct`/`errors` batem com os desfechos observados, e `last_day` é igual ao dia decorrido.
   - O trace privado confere com o registro em `intended`, `observed`, `y` e duração.
   - `gap_days` e `first_exposure` conferem.
   - `recall_target` foi recomputado com erro máximo de 0,0.
   - `intended_correct == (u < p_correct)` com `u` recomputado pelo sorteio com chave.
7. **Ledger de tentativas.** A cadeia de hash está íntegra (seq, prev, row), e a cabeça do ledger confere com o HANDOFF nas 8 trajetórias. As 594 lições foram aceitas na tentativa 1, sem nenhuma rejeição, falha de transporte ou halt. Todo arquivo de request e de resposta tem linha correspondente no ledger, e vice-versa. O ledger termina com uma única linha `sealed`.
8. **Seal.** O conteúdo do seal foi recomputado campo a campo:
   - contagens, `exposures_sha256` e `lesson_records_sha256`;
   - cabeça da cadeia e `divergent_outcomes`;
   - `seal_sha256`, que confere com a linha `sealed` do ledger;
   - sha do arquivo `seal.json`, que confere com `seal_file_sha256` do HANDOFF.

## Cobertura (descritivo do simulador, não é resultado comparativo)

| TID | Lições | Desfechos | Erro pretendido | Erro observado | Divergências |
|---|---|---|---|---|---|
| A1-R1 | 100 | 800 | 0,1462 | 0,1275 | 15 |
| A1-R2 | 100 | 800 | 0,1525 | 0,1225 | 24 |
| A2-R1 | 45 | 360 | 0,1500 | 0,1306 | 7 |
| A2-R2 | 52 | 416 | 0,2019 | 0,1803 | 9 |
| D1-R1 | 100 | 800 | 0,2412 | 0,2162 | 20 |
| D1-R2 | 100 | 800 | 0,2737 | 0,2387 | 28 |
| D2-R1 | 45 | 360 | 0,2694 | 0,2500 | 7 |
| D2-R2 | 52 | 416 | 0,3053 | 0,2644 | 17 |
| **Total** | **594** | **4.752** | 1.013 erros | 886 erros | **127** |

Não houve nenhum NOT_ASSESSABLE.

## Anomalias e notas

- **N1 (científica, não é defeito de integridade).** As 127 divergências vão todas na mesma direção: `intended_y = 1` e `observed_y = 0`. São 127 de 1.013 erros pretendidos (12,5%) que o Haiku renderizou como resposta aceita. Não há nenhum caso no sentido oposto. Por isso a taxa de erro observada fica sistematicamente abaixo da pretendida em todas as trajetórias. O estado é atualizado a partir do desfecho observado, como define o contrato. O efeito deve ser declarado nas análises. Fonte: `coverage.per_trajectory.*.divergence_by_direction` no relatório JSON.
- **N2 (cegamento).** O campo `response_path` de cada request contém o TID no nome do diretório. Isso é por design: o protocolo de arquivo precisa dele, e o guard do engine também o isenta. Todos os outros campos estão livres de TID, seed, tokens de estado privado e ids de exercícios futuros (verificado nas 594 lições). O renderer, portanto, pode ver o TID pelo caminho. Exemplo: `generation\A2-R1\requests\d002_request.json`.
- **N3 (causal).** As linhas de `attempts.jsonl` não têm relógio de parede, por design. A ordem temporal foi provada pela sequência encadeada do ledger e, de forma suplementar, por mtimes, que não são à prova de adulteração. Além disso, `fse1\reports\orchestrator_rounds.log` começa no round 4 (`2026-12-01T15:16:29Z round=4`): os rounds 1–3 não estão registrados.
- **N4 (não verificável de forma independente).** O decaimento não fica materializado no estado: o recall é calculado sob demanda. Os sujeitos não praticados permanecem byte-idênticos (verificado). Os novos valores numéricos de `mastery`/`floor`/`half_life_days` após cada lição **não** foram recomputados, porque isso exige os parâmetros de perfil do simulador. Foram verificados apenas os contadores, `last_day`, o recall pré-lição e o sorteio de intenção.
- **N5 (documentação).** `HANDOFF_FSE1.json` aponta `final_simulation_report` para `fse1\reports\FSE1_REPORT.md`, que não existe. Os diretórios `fse1\attempts` e `fse1\checkpoints` estão vazios.
- **N6 (escopo).** A identidade efetiva do modelo renderizador (`resolved_model_identity: UNKNOWN_UNTIL_REPORTED_BY_HARNESS`) e o custo não são verificáveis a partir das evidências. Esta revisão não faz nenhuma afirmação sobre eles.

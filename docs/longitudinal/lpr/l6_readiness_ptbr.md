# L6 READINESS — NOT EXECUTED

Esta seção documenta o que já existe para a futura expansão fatorial (A1/A2/D1/D2). Nenhuma
inferência L6 foi feita e nenhum resultado fatorial foi gerado. A expansão L6 **não está
autorizada**.

## Capacidades implementadas e testadas localmente

| Capacidade | Onde | Evidência |
|---|---|---|
| Índice de lição, dia decorrido e timestamp distintos | `calendar_v2.LessonTime`, `contracts.serialize_history_calendar_v2` | `test_calendar_v2.py`, `test_calendar_serialization_v2.py` |
| Gap de uso diferente do gap do alvo | `calendar_v2.pre_lesson_gaps` | `test_l6_readiness.py::test_usage_gap_and_target_gap_are_distinct` (dias 1, 2, 6, 7, 12) |
| Esquecimento do simulador em tempo de calendário | `LessonSimulationRequest.elapsed_day`, `lesson.prepare_lesson`, `state.update_after_lesson(elapsed_day=)` | `test_l6_readiness.py::test_retention_decays_with_elapsed_time_not_lesson_index`; QA independente, check 4 |
| Nenhum evento fictício em dias sem lição | simulador e eventos gerados só nas lições | `test_no_events_on_days_without_lessons` |
| E* de P reconstruído pelo tempo decorrido, com alpha, V e T inalterados | `p_adapter` (timestamps) | `test_e_star_uses_elapsed_time_alpha_does_not`; QA independente, check 4 |
| Janelas de calendário e janelas de lição como condições distintas | `history_windows.calendar_window` e `lesson_window` | `test_calendar_and_lesson_windows_are_different_conditions` |
| Mesma agenda nas condições pareadas e outcomes gerados de forma independente | `agenda_v2.paired_exercise_agenda` | `test_paired_conditions_share_schedule_but_not_outcomes` |
| Diagnóstico offline com calendário irregular | `scripts/lpr_simulator_diagnostics.py --calendar irregular` | `final_irregular_calendar_L6_readiness.json` (I médio 0,106; erro A 0,239, D 0,312) |
| Template fatorial | `configs/longitudinal/l6_factorial_template.json` | status `TEMPLATE_NOT_EXECUTED` |

## Pendências antes de qualquer L6

1. Autorização explícita do pesquisador e orçamento próprio.
2. O `TrajectoryStore` e o `HistoryAccess` do engine LP1 ainda derivam o início da lição de
   `lesson_start_seconds(day)`, que assume calendário diário. A geração com calendário irregular
   precisa passar o dia decorrido para o engine e para a validação do store. Os componentes V2
   (simulador, janelas, gaps, serialização e P) já suportam calendário irregular, mas o
   gerador do engine não foi alterado, para não modificar maquinaria congelada do LP1.
3. Um calendário irregular congelado por réplica.
4. Uma nova versão do freeze.

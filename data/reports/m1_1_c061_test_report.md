# C0.6.1 — Relatório de QA

Executado em 23/11/2026 no ambiente local (Windows, `.venv`, Python 3.12).

| Verificação | Resultado |
|---|---|
| `pytest -q` (suíte completa) | **1073 passed** (1045 anteriores + 28 novos de C0.6.1), 0 falhas |
| `pytest tests/test_c061_hybrid.py` | 28 passed |
| `ruff check src tests` | All checks passed |
| `ruff format --check src tests` | 191 files already formatted |
| `mypy` (strict, 198 arquivos) | Success: no issues found |
| `uv lock --check` | exit code 0 (60 pacotes resolvidos, `uv.lock` coerente) |

## Cobertura dos requisitos de teste

| Requisito | Teste(s) |
|---|---|
| Separação de passes; sem vazamento de rótulos do passe 1 | `test_second_pass_is_same_items_same_inputs_no_labels`, `test_leaky_worker_input_is_refused`, `test_worker_input_has_no_outcome_or_student_fields` |
| Chaves de conteúdo semânticas; sem merges inseguros | `test_modality_only_group_is_valid`, `test_unsafe_merges_are_flagged_not_accepted` (prompt, fronteira de token, contexto, idioma), `test_unexpected_modality_combination_is_unresolved`, `test_singleton_is_never_a_merge` |
| Roteamento e controle determinísticos; probabilidade registrada | `test_routing_flags_each_signal`, `test_control_selection_is_deterministic_stratified_and_records_probability` |
| Política congelada antes de comparar com Jev | `test_config_hash_is_stable_and_policy_must_be_frozen` |
| Roteador sem Jev/outcome | `test_routing_never_uses_outcomes_or_jev` (inspeção de código e assinatura) |
| Validação estrita de spans de evidência | `evidence_span_invalid` no roteador; validador C0.6 (`tests/test_c06_haiku_protocol.py`) |
| Isolamento de versão do cache; fingerprint exato | `test_cache_requires_exact_v3_key_and_protocol` (chave obsoleta rejeitada; flat nunca V3) |
| Zero chamadas pagas não autorizadas | `test_package_contains_no_paid_call_path`, `test_budget_plans_are_unauthorized_by_construction` |
| Replay idempotente; sem claim duplicado; sem sobrescrita | `test_second_pass_prepare_is_idempotent_and_reshards`, `test_no_duplicate_claim_and_recovery_after_stop`, `test_pass2_ingest_never_overwrites_pass1` |
| Recuperação após quota esgotada | `test_no_duplicate_claim_and_recovery_after_stop` (release → retryable → novo claim) |
| Múltiplas tags; conflitos não resolvidos | `test_abc_versus_abd_keeps_both_observations`, `test_sonnet_verdicts_update_state_but_keep_observations`, `test_jev_non_classified_does_not_count_as_absence` |
| Sem pares Jev inventados | `test_unpaired_units_are_not_invented` |
| Ledger só leitura; V1–V4 e C0.6 intocados | `test_identity_ledger_is_opened_read_only`; o ledger só é aberto com `mode=ro` (a última modificação do arquivo, 23/11/2026 02:38 hora local, é anterior a esta execução); as linhas `full-v2-pass1` e dos passes do piloto não são reescritas (chave primária `(pass_id, item_hash)`; contagens inalteradas: 200 / 65 / 65) |
| Contagens e hashes estáveis | `test_consolidation_is_deterministic`; `bundle.verify()` e auditoria independente abaixo |

## Auditoria independente do bundle

`python -m buildarticle.data.c061.audit` lê somente o ZIP (e a taxonomia fonte) e verifica: hashes de todos os membros contra o manifest; 32.558 hashes únicos e 22.484 chaves sem merge inválido; 200 resultados do passe 2 com proveniência `haiku_independent_review` e mesmas chaves do passe 1; entradas do passe 2 sem rótulos; log de requisições Jev vazio; planos financeiros não autorizados e gasto 0; hash da política igual ao do manifest; taxonomia idêntica à fonte; 265 unidades consolidadas, sem gold; estados de tag dentro do vocabulário; 69 pares Jev igual ao `metrics.json`. O resultado da última execução está no fim deste arquivo.

```json
{
 "zip": "data\\reports\\m1_1_c061_REVIEW_BUNDLE.zip",
 "checks": {
  "member_hashes_match_manifest": true,
  "no_human_gold": true,
  "equivalence_rows_32558_unique_hashes": true,
  "equivalence_22484_keys_none_invalid": true,
  "production_pair_table_has_200_unique_keys": true,
  "pass2_200_results_valid_provenance": true,
  "pass2_keys_equal_pass1_keys": true,
  "pass2_inputs_have_no_labels": true,
  "jev_requests_log_is_empty": true,
  "no_spend_and_plans_unauthorized": true,
  "routing_hash_consistent": true,
  "taxonomy_unchanged": true,
  "consolidated_265_units_no_gold": true,
  "tag_states_in_vocabulary": true,
  "paired_rows_match_metrics": true
 },
 "all_pass": true
}
```

(15 checagens, todas verdadeiras; `all_pass: true`.)

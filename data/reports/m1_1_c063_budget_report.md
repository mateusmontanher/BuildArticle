# Custos e cotas (C0.6.3)

## Haiku (assinatura; sem cobrança de API)
Execução por delegação nativa `Agent` com `model=haiku`, `effort=high`, em primeiro plano. A MCP do T3 Code (`t3-code`) não conectou neste ambiente, como nos experimentos anteriores.
Identidade do modelo: os workers se declararam `claude-haiku-5-5`; o harness não expõe o ID, então permanece **auto-relatada, não verificada**.

- Invocações de worker: 14 (12 planejadas + 2 retentativas de itens inválidos).
- Itens-classificação novos: 400 (80 Estágio 1 + 320 Estágio 2), todos ingeridos e válidos ao final (`failed_*` = 0).
- `subagent_tokens` somados: 1,458,476; duração somada dos workers: 34.9 min.
- Nenhum limite de cota foi atingido; nada foi estimado em US$ (a assinatura não fatura por token).

| pass_id | shard | tentativa | itens | válidos | inválidos | subagent_tokens | s |
|---|---|---|---|---|---|---|---|
| c063-s1-B-p1 | s1-00 | 1 | 20 | 20 | 0 | 98,761 | 138 |
| c063-s1-B-p2 | s1-00 | 1 | 20 | 19 | 1 | 94,723 | 127 |
| c063-s1-B-p2 | s1-00 | 2 | 1 | 1 | 0 | 66,718 | 30 |
| c063-s1-C-p1 | s1-00 | 1 | 20 | 20 | 0 | 97,766 | 121 |
| c063-s1-C-p2 | s1-00 | 1 | 20 | 20 | 0 | 94,637 | 108 |
| c063-s2-A-p1 | s2-00 | 1 | 40 | 40 | 0 | 114,420 | 201 |
| c063-s2-A-p1 | s2-01 | 1 | 40 | 40 | 0 | 114,791 | 201 |
| c063-s2-A-p2 | s2-00 | 1 | 40 | 40 | 0 | 109,557 | 174 |
| c063-s2-A-p2 | s2-01 | 1 | 40 | 40 | 0 | 118,560 | 223 |
| c063-s2-C-p1 | s2-00 | 1 | 40 | 40 | 0 | 113,922 | 165 |
| c063-s2-C-p1 | s2-01 | 1 | 40 | 40 | 0 | 123,710 | 198 |
| c063-s2-C-p2 | s2-00 | 1 | 40 | 38 | 2 | 119,761 | 190 |
| c063-s2-C-p2 | s2-00 | 2 | 2 | 2 | 0 | 68,326 | 19 |
| c063-s2-C-p2 | s2-01 | 1 | 40 | 40 | 0 | 122,824 | 195 |

## Jev / API paga
- Chamadas Jev (pagas ou sonda): **0**. Gasto novo: **US$ 0,00**.
- Chamadas à API Anthropic fora da assinatura: **0**.

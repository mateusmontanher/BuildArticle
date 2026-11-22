# C0.5.1 — Contabilidade Jev

Plano autorizado com teto de **US$ 0,25** e fingerprint `e59756a47c2310e9a3c256a4e1b6c940b3b98a4e93db341c213abe29d513c20e`. Foram executadas somente as chaves previstas. Nenhum retry foi efetuado.

| Métrica | Valor |
|---|---:|
| Teto conservador do dry-run | US$ 0,244973568 |
| Decisões V1 reaproveitadas do C0.5 | 47 |
| Chamadas tentadas / válidas | 89 / 89 |
| Chamadas novas V1 / V2 | 21 / 68 |
| Falhas / retries / cobranças incertas | 0 / 0 / 0 |
| Tokens de entrada / saída | 186.788 / 17.550 |
| Custo V1 novo / V2 | US$ 0,001610616 / US$ 0,006234480 |
| Custo calculado | **US$ 0,007845096** |
| Utilização / saldo do teto | **3,14% / US$ 0,242154904** |
| Custo por hash canônico processado (68) | US$ 0,000115369 |
| Gastos adicionais no replay offline | US$ 0,00 |

O modelo foi `jev-1.14.0`. A estimativa de pior caso reservou 65.536 tokens por nova chamada. O custo calculado usa os tokens de entrada devolvidos pelo provedor e a tarifa publicada de US$ 0,042 por milhão. Tokens de saída são gratuitos pela tabela. A execução não conciliou o cálculo com extrato financeiro. O ledger C0.5 original segue com 297 chamadas e US$ 0,02279970. [Preço e limites oficiais](https://docs.typesafe.ai/models)

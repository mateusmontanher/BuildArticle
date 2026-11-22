# C0.5 — Jev e contabilidade

O `SKILL.md` da raiz foi lido por completo. O endpoint System One autenticou a chave carregada por `uv --env-file .env` e devolveu resultados do modelo fixado `jev-1.14.0`. As onze perguntas Noul por chamada cobrem dez conceitos e uma verificação de suficiência. Modelo, IDs de resposta, probabilidades e uso foram validados. Proveniência fica no SQLite por chave de classificação, ID de resposta, hash SHA-256 do corpo e conteúdo estruturado validado. [System One](https://docs.typesafe.ai/api/system-one) · [Noul](https://docs.typesafe.ai/primitives/noul)

| Métrica | Resultado |
|---|---:|
| Teto autorizado | US$ 1,00 |
| Teto do plano, com reserva de 65.536 tokens por chamada | US$ 0,817496064 |
| Chamadas tentadas / válidas | 297 / 297 |
| Falhas / retries / cobrança incerta | 0 / 0 / 0 |
| Tokens de entrada informados pelo provedor | 542.850 |
| Tokens de saída informados pelo provedor | 63.558 |
| Custo calculado pelos tokens medidos | US$ 0,02279970 |
| Fração do teto consumida | 2,28% |
| Saldo do orçamento da tarefa | US$ 0,97720030 |
| Cache antes do lote | 0 hits, 297 misses |
| Rerun após o lote | 218 hits classificados, 79 abstenções reutilizadas, 0 novas chamadas |

A sonda inicial consumiu 1.817 tokens de entrada e 214 de saída e resultou em abstenção. A cobrança calculada usa a tarifa oficial de US$ 0,042 por milhão de tokens de entrada. Os tokens de saída são gratuitos segundo a tabela. A conta não foi reconciliada com um extrato financeiro nesta execução. [Preço e limites publicados](https://docs.typesafe.ai/models)

Cada chave usou uma única requisição. O controle evita duplicatas sob concorrência, reserva custo antes de transmitir e conserva a reserva integral se faturamento ficar incerto. O lote está associado ao fingerprint congelado de escopo e de payloads. A chamada leva apenas texto e estrutura linguística do item e as perguntas da taxonomia. O rerun nominal, sem carregar a chave, produziu CSVs byte a byte idênticos.

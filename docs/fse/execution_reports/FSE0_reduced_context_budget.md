# FSE-0 reduzido: contexto e orçamento

Data: 2026-11-30. Fonte vigente: revisão prospectiva no Notion. Nenhuma chamada paga ou inferência de modelo foi feita. Os dados são projeções de requests sintéticos com as agendas reais e tags completas; a fonte e hashes constam no JSON `runs/fse-v1/context/reduced_100_day_projection_v1.json` (SHA-256 b9fb955cf64e3a083431498232458a213d2e5c038556b450177ee4937cb725c4). Reproduzir com `.venv\Scripts\python.exe scripts\fse_reduced_budget_projection.py`.

## Calendários e contagens

Com os calendários e seeds anteriores, selecionando apenas dias ≤100: diário R1=100 e R2=100; irregular R1=45 e R2=52. As agendas são pareadas entre A e D. Resultam 8 trajetórias, 594 lições, 4.752 outcomes, 594 requests lógicos principais por rota paga (1.188 no total). Essas contagens pressupõem os mesmos calendários e agendas selecionados no manifesto revisado; verificar os artefatos definitivos. Pausas não geram lições nem custos. O eixo de índice de lição irregular termina em 45/52, não em 100.

## Contexto e política recomendada

Histórico integral excede os limites padrão de Jev na estimativa (até 120.442 bytes por pergunta, ~96.354 tokens a 0,8 token/byte). Janela comum causal de 10 dias é recomendada prospectivamente para P, B0–B3, Jev e DeepSeek; dados descartados e cobertura devem ser registrados. No conjunto sintético, máximos Jev: 46.073 bytes por request e 20.449 por pergunta, ~36.859 e ~16.360 tokens com fator 0,8, abaixo das margens operacionais de 51.200 e 25.600. DeepSeek: até 21.447 bytes de prompt mais reserva de 4.096 tokens de saída. A janela de 20 dias também passou a estimativa, mas chegou a 25.386 tokens estimados por pergunta, só 214 abaixo da margem de 25.600; 10 dias dá folga maior e evita adotar folga marginal como garantia. FULL local poderá ser reportado apenas como sensibilidade, separada da comparação de informação comum. A seleção continua sujeita à validação independente, implementação comum e freeze.

Os limites públicos de Jev 1.14 são 64k por request e 32k por pergunta; custo de entrada US$0,042/milhão e saída gratuita conforme [TypeSafe](https://docs.typesafe.ai/models), consultado em 2026-11-30. A página também oferece contexto longo de 262k ao mesmo preço por token, porém descreve menor precisão e maior latência; o preflight não assume esse modo, nem seu uso constitui autorização tácita para mudar a rota. A unidade dos limites padrão é inferida pela descrição. A API pública de [endpoints OpenRouter](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4.1-flash-1017/endpoints), consultada em 2026-11-30, listou a rota exata `deepinfra/fp8`, contexto 1.048.576 tokens, entrada US$0,098/milhão, saída US$0,294/milhão e suporte a schema/structured outputs. Isso é evidência pública da rota, não prova de disponibilidade ou limites efetivos da conta nem uma medição do tokenizador. Comprovar no smoke autorizado e interromper antes do envio se o orçamento ou contexto não puderem ser garantidos.

## Orçamento da comparação principal

| Janela | Jev entrada estimada | DeepSeek entrada estimada | DeepSeek saída máxima configurada | Soma | Soma + 20% ilustrativos |
|---|---:|---:|---:|---:|---:|
| 10 dias | US$0,869 | US$0,441 | US$0,715 | US$2,025 | US$2,430 |
| 20 dias | US$1,030 | US$0,628 | US$0,715 | US$2,374 | US$2,848 |
| 5 dias | US$0,781 | US$0,337 | US$0,715 | US$1,833 | US$2,200 |

Fatores: 0,8 tokens por byte do corpo Jev, 0,4 tokens por byte do prompt DeepSeek; máximo de 4.096 tokens de saída DeepSeek por chamada. O fator de 20% é uma reserva de cenário, não teto aprovado nem garantia. Tabelas não incluem ablações, smoke, taxas, alterações de preços, custos desconhecidos ou consumo Claude Code, e não constituem fatura. Repetições, reservas atômicas e custos desconhecidos devem ser registrados no ledger. A autorização atual permite ultrapassar US$3, sem autorizar gasto ilimitado. O teto operacional numérico deve ser aprovado pelo pesquisador caso necessário para habilitar o ledger. A confirmação de retenção desabilitada pelo pesquisador é registrada como tal, não como verificação independente e não como autorização de publicação.

O orçamento do Claude Code é separado: recargas manuais do pesquisador, até R$70 acumulados; não se calcula nem se presume saldo disponível. Não há autorização de migração para API Anthropic. Ablações adicionais não estão incluídas; caso mantidas devem ser orçadas separadamente antes do freeze.
Hashes das agendas completas de origem (não são hashes do prefixo truncado nem do futuro manifesto): R1 `6850012227ea685864f28f992928301f02c76be3c1e83ce26ad12034d6e08e62`; R2 `4450ec70caadf13eac387c5ac3989cfaeef481ca17330fbf17ca7addef95b6ae`. O manifesto prospectivo deve selar os prefixos de cada calendário e os hashes efetivos, pois as contagens acima são verificadas a partir dos calendários sem ainda constituir freeze.

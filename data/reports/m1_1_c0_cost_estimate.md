# C0 — Simulação de custo Jev

**Execução do C0: 0 chamadas, 0 tokens cobrados, US$ 0.** O preço unitário, modelo, tokenizer e limites de contexto do Jev não estão confirmados na identificação disponível. As projeções abaixo usam tamanho UTF-8 de cada payload e aproximação de tokens. A sobrecarga de prompt, taxonomia e formato de resposta é hipotética. A taxa de repetição inclui uma margem para retries e respostas inválidas. As durações supõem throughput efetivo constante.

| Cenário | Candidatos | Passagens | Repetições | Bytes/token | Sobrecarga por tentativa | Tokens médios na 1ª passagem | Tentativas | Tokens de entrada | Tempo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Otimista | 29.303 | 1 | 1% | 5 | 500 | 800,12 | 29.597 | 23.681.032 | 0,82 h a 10 req/s |
| Esperado | 32.558 | 1 | 10% | 4 | 1.100 | 1.450,12 | 35.814 | 51.934.504 | 2,49 h a 4 req/s |
| Pessimista | 32.558 | 2 | 25% | 3 | 2.200 | 2.666,66 | 81.395 | 217.052.568 | 22,61 h a 1 req/s |

A base principal contém SLAM e STAPLE `en_pt`. O cenário otimista supõe exclusão adicional de 10% após revisão de contexto/protocolo e estima o custo usando os payloads maiores entre os candidatos restantes. As quatro outras trilhas STAPLE somariam 32.822.409 / 54.764.214 / 196.195.348 tokens nos três cenários, respectivamente. A hipótese de duas passagens exige uma decisão científica explícita. Um timeout com cobrança incerta exige reconciliação, com retry automático desabilitado na mesma chave.

Se `P_in` for o preço em US$/milhão de tokens de entrada, o termo de entrada nos três cenários é **23,681032 × P_in**, **51,934504 × P_in** ou **217,052568 × P_in**. Como ilustração, a US$ 1/milhão, seriam **US$ 23,68 / 51,93 / 217,05**. O total pode também incluir `tentativas × tarifa_fixa_por_chamada` e `tokens_saida / 1_000_000 × P_out`, conforme o modelo contratado. A simulação não inclui preços verificados para esses componentes.

Os maiores payloads têm 657 bytes no SLAM, 52.886 bytes em STAPLE `en_pt` e 126.082 bytes nas trilhas adicionais. Antes de um piloto, validar contagem e limite de contexto com o tokenizer e o prompt congelados. Alterar a apresentação das referências pode exigir versão distinta do protocolo. Para um eventual piloto pago, propõe-se **teto total de US$ 5**, até **100 chaves únicas**, **125 tentativas** e **500.000 tokens de entrada**. Todos os limites ficam sujeitos a aprovação expressa e validação do preço total com saída e taxas. O teto autorizado nesta execução é US$ 0.

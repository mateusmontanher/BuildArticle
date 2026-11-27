# G6.6 — Tranche I de produção e medição de uso da assinatura

**Data:** 2026-11-27. **Estado: Tranche I COMPLETO** — 5.373/5.373 padrões com erro validados, 0 quarentena. US$ 0 (assinatura; nenhuma API paga, Jev ou crédito). Nada além do tranche aprovado foi executado.

Relatórios: [progresso e checkpoints](../data/reports/c064_g66_tranche1_progress.json) · [uso e throughput](../data/reports/c064_g66_tranche1_usage_analysis.json) · [ponte de lote](../data/reports/c064_g66_tranche1_bridge.json) · [QA independente 18/18](../data/reports/c064_g66_tranche1_independent_check.json).

## 1. Autorização e protocolo

- **Decisões do pesquisador** registradas em [`c064_g66_tranche1_authorization.json`](../data/manifests/c064_g66_tranche1_authorization.json); o manifesto de execução G6.6 passou na trava `dispatch-check`. Elas são:
  - atribuição otimista determinística;
  - Haiku 5.5 com ABSTAIN, e ABSTAIN_PARTIAL como sensibilidade;
  - S0 descritivo;
  - exclusão dos 5 subjects NOT_PRESERVED dos desfechos primários, com registros brutos mantidos;
  - fim dos experimentos Jev;
  - população completa preservada.
- **Condições do provedor** (resolução BLK-3 da Fase II, sem nova investigação contratual):
  - binário Claude Code não modificado, com a assinatura do próprio pesquisador;
  - sem extração de token e sem roteamento a terceiros;
  - limites respeitados: no 429, parar e retomar só após o reset;
  - payloads minimizados;
  - finalidade CC BY-NC acadêmica.
  - Incerteza residual registrada: se um lote de pesquisa conta como uso individual ordinário.
- **Uso a jusante:** as saídas são registros semânticos experimentais. A promoção a rótulo só ocorre no G6.7.
- **Protocolo de execução congelado** após a ponte: `f2461e21…` ([manifesto](../data/manifests/c064_g66_tranche1_execution_protocol.json)), emenda do protocolo v2 proposto `9466f6f0…`.

## 2. Seleção do tranche

- **Inventário reconciliado:** 29.513 padrões (7.434 corretos, 22.079 com erro). Restavam 21.492 classificações de erro fora do cache do piloto.
- **Seleção:** amostragem sistemática com estratificação implícita, intervalo 21.492/5.373 = 4 e início semeado (`g6.6-tranche1-20261127`). Ordenação por:
  - nº de erros;
  - nº de candidatos;
  - comprimento da referência;
  - erros ligados por dependência;
  - quartil de tamanho do payload;
  - faixa de frequência;
  - prior NOT_PRESERVED e prior PARTIAL.
- **Sem uso de saída de classificador.**
- **Representatividade:** variação total ≤ 0,0016 em todas as oito dimensões. O tranche tem 31.180 eventos, de 126.118 na população.
- **Manifesto:** [`c064_g66_tranche1_selection.json`](../data/manifests/c064_g66_tranche1_selection.json), sha restrito `2c083d62…`, reprodutível (reexecução idêntica). Os outros padrões permanecem na população.

## 3. Ponte de lote (lote de 25)

Dois lotes de 25 padrões de auditoria já classificados e adjudicados. A ponte usou só referências históricas, sem nova adjudicação.

| Comparação (50 padrões, 128 linhas subject) | Conjunto de erros igual | Estado igual | Concordância ABSTAIN |
| --- | --- | --- | --- |
| Lote × Haiku individual (G6.3) | 0,88 | 0,958 | 1,000 |
| Lote × referência IA | 0,90 | 0,958 | 1,000 |
| Haiku individual × referência IA (mesmos padrões) | 0,90 | 0,952 | 1,000 |
| Reteste histórico do Haiku individual (20 padrões) | 0,90 | 0,947 | 1,000 |

- 50/50 válidos, identidade exata, posições dentro da referência e nenhuma contaminação.
- O lote empata com o Haiku individual frente à referência e fica dentro da variabilidade de reteste.
- **Lote de 25 aprovado.** Não houve redução para 15, 10 ou 5.

## 4. Formato e configuração

- **`instructions.md`** é compartilhado por lote e traz a tarefa, as restrições, os estados, o esquema e as definições dos subjects do lote, uma só vez.
- **`input.jsonl`** tem uma linha por padrão: payload minimizado completo, com subjects referenciados por ID mais prior e detector.
- **`output.jsonl`** é validado item a item com `parse_output` + `validate_output` contra o próprio padrão. Itens desconhecidos ou duplicados contam como contaminação e param a execução.
- **Prompt:** `g6.6-haiku-batch-prompt-v1`. O contrato semântico, as regras de validação e o retry/quarentena são os do G6.3.
- **Agente:**
  - lotes p0001–p0124: `general-purpose` com `model=haiku`;
  - a partir de p0125 (2ª janela): agente de projeto `g6-batch-classifier` (só Read e Write, `model=haiku`), que o harness passou a carregar no meio da sessão.

  Mudança registrada no limite do lote; tarefa, instruções, modelo e validação idênticos.
- **Canários:** 1 padrão adjudicado a cada 10 lotes, em ledger separado. Nunca viram resultado de produção.

## 5. Produção e checkpoints

| Checkpoint | Validados | Itens pedidos | Inválidos | Retries | Subagentes | Padrões/subagente | Horas desde o 1º lote |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ≥250 | 444 | 448 | 4 | 3 | 18 | 24,7 | 0,13 |
| ≥1.000 | 1.282 | 1.294 | 12 | 11 | 52 | 24,7 | 0,33 |
| ≥2.500 | 2.772 | 2.788 | 16 | 14 | 112 | 24,8 | 0,66 |
| 5.373 | **5.373** | 5.403 | 30 | 30 | 218 | 24,6 | 2,77 (com ~1,4 h de espera do reset) |

- **Throughput ativo:** ~3.500–4.200 padrões/h, com ondas de 8–12 subagentes paralelos de ~2,5–3,5 min cada.
- **Validade:** primária 99,4%; após um retry, 100%.
- **Falhas:** 30 saídas inválidas, todas recuperadas no único retry permitido. Nenhuma falha técnica e nenhuma quarentena.
- **Tipos das inválidas:**
  - ID de subject não candidato: 14. Inclui um lote em que o worker listou todos os subjects da seção compartilhada para 5 itens.
  - Nota de defeito de anotação inconsistente: 5.
  - Esquema: 4.
  - Evidência correta em token incorreto: 3.
  - Estado apoiado sem posição: 2.
  - Evidência de erro em token correto: 1.
  - Item ausente: 1.

  O validador bloqueou todas; nenhuma virou resultado.
- **Desvios de proveniência:** 3 workers corrigiram o próprio arquivo com um Edit depois do Write (mesma classe de desvio da Fase II). O arquivo validado é o final.

## 6. Cota (5 h e semanal)

- **Linha de base:** as percentagens do `/usage` não são observáveis neste host (T3 Code). O pesquisador optou por seguir sem baseline. Nenhuma percentagem foi inferida de tokens.
- **Evento de limite:** HTTP 429 "5-hour limit, resets 6:20pm (America/Sao_Paulo)" durante a onda 11, por volta de 17:00 local.
  - Os 4 agentes atingidos já tinham gravado a saída, que validou normalmente.
  - O despacho ficou parado até o reset às 18:20.
  - Não houve contorno.
- **Janela 1:** terminou no reset das 18:20 e começou por volta de 13:20. Ela também incluiu a orquestração Sonnet anterior desta sessão (micropiloto G6.6).
  - Produção: 50 padrões-ponte + 3.069 padrões em 126 subagentes até o limite.
  - **Limite inferior: ≈ 3.100 padrões por janela de 5 h** (configuração `general-purpose`, janela compartilhada).
- **Janela 2**, após o reset, com agente enxuto: 2.304 padrões em ~40 min, **sem atingir limite**.
- **Limite semanal:** não observado nem medido. É a principal incerteza.

## 7. Tokens e eficiência (transcripts dos subagentes)

| Por padrão validado | Fase II (1 padrão/agente) | Lote `general-purpose` | Lote agente enxuto |
| --- | --- | --- | --- |
| Criação de cache | ~34.500 | 4.310 | 3.769 |
| Leitura de cache | ~130.000 | 6.491 | 2.053 |
| Saída | ~3.700 | 1.978 | 2.139 |
| Total por subagente | ~168 mil | ~317 mil (25 padrões) | ~196 mil (25 padrões) |

- **Ganho por padrão:** ~8× em criação de cache, ~20–60× em leitura e ~1,8× em saída.
- **Duração por subagente:** ~163 s (`general-purpose`) e ~191 s (agente enxuto).
- **Orquestrador Sonnet 5.5,** desde o 1º lote, em 47 mensagens:
  - 21,9 M tokens de leitura de cache;
  - 0,70 M de criação;
  - 0,11 M de saída.

  O volume vem do contexto acumulado da sessão, relido a cada onda. É uma fração relevante do consumo e o principal alvo de otimização.

## 8. QA científica e estrutural

- **QA independente 18/18.** Checou:
  - seleção e sha;
  - escopo = seleção;
  - nenhum padrão correto classificado externamente;
  - exatamente 1 sucesso por padrão;
  - cada saída armazenada revalidada contra o próprio padrão;
  - ≤ 1 retry;
  - nenhuma quarentena;
  - identidade `claude-haiku-5-5` em todos os 218 transcripts;
  - nenhuma contaminação;
  - nenhuma chave proibida nas entradas;
  - canários separados;
  - checkpoints registrados.
- **Canários:** 22 padrões adjudicados.
  - Concordância ABSTAIN: 0,983 (58/59). Limiar de parada: 0,90.
  - Conjunto de erros igual à referência: 0,955.
- **Saídas** (23.503 linhas subject):
  - ERROR_SUPPORTED: 6.397;
  - CORRECT_SUPPORTED: 9.311;
  - AMBIGUOUS: 578;
  - NOT_PRESERVED|UNOBSERVED: 6.313.
- **Cobertura ABSTAIN dos subjects primários:** 0,825. A sensibilidade ABSTAIN_PARTIAL mantém só os 6.397 rótulos de erro.
- **Os 5 subjects NOT_PRESERVED:** 3.758 linhas, todas `UNOBSERVED` sob ABSTAIN. Ficam preservadas como registros brutos e excluídas dos desfechos primários, como decidido.
- **Integridade:** nada foi sobrescrito. Estados brutos ficam no ledger restrito; adjudicações, taxonomia, partições, população e eventos corretos determinísticos estão intactos. Não houve materialização G6.7.

## 9. Inventário atualizado

| | Padrões |
| --- | --- |
| Erro com candidatos | 21.748 |
| Já classificados no piloto G6.3 | 256 |
| **Tranche I (validados)** | **5.373** |
| **Restantes** | **16.119** |

## 10. Estimativa para concluir o G6.6

**Base medida:**
- ≥ ~3.100 padrões por janela de 5 h, com janela compartilhada e configuração antiga;
- ~3.500–4.200 padrões/h ativos;
- 24,6 padrões por subagente.

**Projeção (16.119 padrões):**

| Cenário | Janelas de 5 h | Tempo ativo | Calendário |
| --- | --- | --- | --- |
| Conservador (3.100/janela) | ~5,2 | ~4,5 h | ~1–2 dias, se a cota semanal permitir |
| Com agente enxuto + orquestrador em sessão nova (estimado 4.000–5.000/janela) | ~3,2–4 | ~4 h | ~1 dia |

- **Incertezas:**
  - limite semanal não medido;
  - fração da janela 1 gasta antes do tranche;
  - peso relativo Sonnet × Haiku na cota;
  - complexidade dos padrões, embora o tranche represente a população.
- **Comparações:**
  - A1/A2: 10.255 classificações em 454 subagentes, 22,6 por agente, com itens muito menores. O lote atual tem densidade igual, com payloads maiores.
  - Execução individual da Fase II: ~236 padrões por janela, que levava à **estimativa anterior de ~91 janelas**. Agora são **~3–5 janelas**, uma melhoria de cerca de 20×.
  - Contingência paga (Batch API Haiku): ~US$ 6–11 para os 16.119, escalado do Gate B. Não autorizada e não necessária.

## 11. Recomendação

1. **Concluir o G6.6 pela assinatura em 3 tranches** (≈ 5.373 cada; o último com 5.373), em sessões novas.
   - Agente `g6-batch-classifier`, lote de 25, ondas de 12–16 subagentes.
   - Orquestrador com contexto mínimo: só o comando `wave`.
   - Mesmo protocolo `f2461e21…` e mesma seleção estratificada sobre os restantes.
2. **Pedido ao pesquisador:** uma captura do `/usage` (5 h e semanal) antes e depois do próximo tranche. É a única forma de medir a fração semanal.
3. Manter canários a cada 10 lotes e as mesmas travas de parada.

## 12. Commits e reprodutibilidade

- **Código:**
  - [`batch.py`](../src/buildarticle/data/c064/g6/batch.py);
  - [`g6_g66_tranche.py`](../scripts/g6_g66_tranche.py) (`authorize`, `select`, `prepare`, `ingest`, `bridge-report`, `freeze`, `wave`, `checkpoint`, `status`);
  - [`g6_g66_tranche_analysis.py`](../scripts/g6_g66_tranche_analysis.py);
  - [`g6_g66_tranche_independent_check.py`](../scripts/g6_g66_tranche_independent_check.py);
  - agente [`.claude/agents/g6-batch-classifier.md`](../.claude/agents/g6-batch-classifier.md);
  - testes `tests/test_c064_g6_batch.py`.
- **Retomar:**
  ```
  $env:PYTHONPATH="scripts;src"
  .venv\Scripts\python.exe scripts\g6_g66_tranche.py status
  .venv\Scripts\python.exe scripts\g6_g66_tranche_independent_check.py
  ```
- **Dados restritos** (não rastreados): `data/processed/m1_1_c064_g6/restricted/g66/tranche1/` (ledgers de produção, ponte e canário; diretórios de execução; seleção).
- **Bundle sanitizado:** `data/reports/m1_1_c064_G66_TRANCHE1_BUNDLE.zip`, com sha na mensagem do commit.

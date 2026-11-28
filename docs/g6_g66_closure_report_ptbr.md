# G6.6 — Fechamento da atribuição de produção na população completa

**Data:** 2026-11-28. **Estado: G6.6 FECHADO.**

- Todos os 29.513 padrões têm status terminal explícito.
- 21.492/21.492 classificações restantes foram validadas nos Tranches I–IV.
- 0 quarentena e 0 saída ausente.
- **US$ 0** (assinatura via Claude Code; nenhuma API paga, nenhum crédito, nenhum Jev).
- O G6.7 **não** foi materializado.

Artefatos:
- [reconciliação independente (35/35)](../data/reports/c064_g66_closure_reconciliation.json);
- [manifesto de fechamento e insumos G6.7](../data/manifests/c064_g66_closure_manifest.json);
- QA por tranche: [I](../data/reports/c064_g66_tranche1_independent_check.json), [II](../data/reports/c064_g66_tranche2_independent_check.json), [III](../data/reports/c064_g66_tranche3_independent_check.json) e [IV](../data/reports/c064_g66_tranche4_independent_check.json), cada um com 21/21;
- progresso, cota e checkpoints por tranche: `data/reports/c064_g66_tranche{1..4}_progress.json`.

## 1. Metodologia (inalterada)

- **Modelo e formato:**
  - Haiku 5.5 (`claude-haiku-5-5`) em lotes de 25;
  - agente enxuto `g6-batch-classifier` (só Read e Write);
  - prompt `g6.6-haiku-batch-prompt-v1`;
  - contrato `g6-attribution-output-v1`.
- **Atribuição:**
  - correção otimista determinística para eventos totalmente corretos;
  - ABSTAIN como política primária, ABSTAIN_PARTIAL como sensibilidade;
  - S0 só descritivo;
  - NP5 (os 5 subjects NOT_PRESERVED): registros brutos mantidos, excluídos dos desfechos primários.
- **Retry e quarentena:** a política do G6.3 (no máximo 1 retry por padrão).
- **O que não mudou:** contrato, taxonomia, partições e protocolo. Nenhum experimento novo.
- **Tranches II–IV:**
  - seleção estratificada reprodutível sobre os 16.119 restantes, semente `g6.6-tranches2-4-20261127`, com os mesmos critérios do Tranche I;
  - manifestos `c064_g66_tranche{2,3,4}_selection.json`, com sobreposição zero entre tranches;
  - autorização registrada em [`c064_g66_tranches2_4_authorization.json`](../data/manifests/c064_g66_tranches2_4_authorization.json).
- **Orquestração:** determinística pelo comando `wave`, que ingere os lotes, reabre os lotes sem saída, faz o checkpoint e lista os próximos lotes. Ondas de até 20 subagentes, sem raciocínio Sonnet por padrão.

## 2. Reconciliação completa (independente do driver)

| Status terminal | Padrões |
| --- | --- |
| Correto determinístico (y=0 otimista) | 7.333 |
| Sem candidatos: evento correto | 101 |
| Sem candidatos: evento com erro | 331 |
| Reuso do piloto G6.3 (revalidado) | 256 |
| Validado no Tranche I | 5.373 |
| Validado no Tranche II | 5.373 |
| Validado no Tranche III | 5.373 |
| Validado no Tranche IV | 5.373 |
| **Total** | **29.513** |
| Saída ausente, revalidação falha, quarentena ou falha técnica | **0** |

- **Partição de rotas:** a partição congelada (21.748 com erro e candidatos, 7.333 corretos e 432 sem candidatos) foi rederivada de cada padrão a partir da máscara e dos candidatos, com 0 divergências.
- **Cobertura da rota semântica:** piloto ∪ T1–T4 = rota semântica exata, sem interseção. A união T1–T4 é igual ao inventário restante de 21.492.
- **Revalidação:** cada saída do piloto e dos tranches foi revalidada contra o próprio padrão, com `parse_output` + `validate_output` (esquema, candidatos e posições). Houve 0 falhas.
- **Pilotos fora da rota semântica:** 129 saídas do piloto em padrões corretos ou sem candidatos **não** foram reusadas. A rota determinística prevalece, e nenhum padrão correto foi reclassificado externamente.
- **Eventos de treino por rota:**
  - semântica: 128.219;
  - determinística: 360.869;
  - sem candidatos: 33.646.

  Outros 12.904 eventos ficaram sem padrão por quarentena herdada do censo G6.6. São anteriores a esta fase e ficam fora da população de 29.513.

## 3. QA

- **Por tranche:** 21/21 em todos os quatro, cobrindo:
  - seleção e sha;
  - escopo do ledger;
  - 1 sucesso por padrão;
  - revalidação;
  - ≤ 1 retry;
  - identidade do modelo;
  - contaminação;
  - autocorreções preservadas;
  - chaves proibidas;
  - canários;
  - checkpoints.
- **Fechamento:** 35/35, com SQL direto e sem importar o driver. Verificou:
  - inventário e partição;
  - NP5 igual aos priors da taxonomia;
  - reuso do piloto;
  - sha das seleções;
  - disjunção dos tranches;
  - status terminal de todos os padrões;
  - modelo;
  - contaminação;
  - canários;
  - chaves proibidas;
  - pesos de evento;
  - custo zero em todos os ledgers.
- **Modelo:** os 872 transcripts de produção identificam só `claude-haiku-5-5`. As 20 entradas `<synthetic>` são as mensagens HTTP 429 do harness, não respostas de modelo.
- **Contaminação:** 0. Houve 1 linha final vazia espúria em T2 (sem subject), registrada.
- **Autocorreções:** 6 lotes; todos mantêm o Write inicial bruto junto do arquivo final validado.
- **Canários:** 87 padrões adjudicados (88 tentativas, 1 inválida com retry).
  - Concordância ABSTAIN: **0,991** (212/214). Limiar de parada: 0,90.
  - Conjunto de erros igual: 0,931.
- **Validade:**
  - 109 saídas primárias inválidas em 21.601 itens pedidos, ou seja, **99,5%** de validade primária;
  - todas recuperadas no único retry, para **100%** de validade final.
  - Tipos:
    - subject não candidato: 36;
    - item ausente: 33;
    - esquema: 13;
    - nota de defeito inconsistente: 11;
    - evidência correta em token incorreto: 7;
    - evidência de erro em token correto: 5;
    - estado apoiado sem evidência: 3;
    - subject ausente: 1.

## 4. Resultados de atribuição (agregados)

- **Linhas subject semânticas:** 92.186 (piloto + T1–T4). Por estado:
  - ASSESSABLE|CORRECT: 34.987;
  - NOT_PRESERVED|UNOBSERVED: 25.329;
  - ASSESSABLE|ERROR: 23.249;
  - PARTIAL|CORRECT: 2.940;
  - PARTIAL|ERROR: 2.309;
  - ASSESSABLE|AMBIGUOUS: 2.286;
  - INSUFFICIENT_EVIDENCE|UNOBSERVED: 726;
  - PARTIAL|AMBIGUOUS: 277;
  - PARTIAL|UNOBSERVED: 83.
- **Primário ABSTAIN (sem NP5), rota semântica:**
  - y=1: 25.558;
  - y=0: 37.927;
  - abstenção: 13.625.
- **Rota determinística:** 24.867 linhas y=0, mais 4.623 linhas NP5 mantidas e excluídas.

| Cobertura (linhas com rótulo 0/1) | Por padrão | Por evento |
| --- | --- | --- |
| Rota semântica, ABSTAIN | 0,823 | 0,838 |
| Rota semântica, ABSTAIN_PARTIAL (só y=1) | 0,331 | 0,278 |
| Todas as linhas candidatas (semântica + determinística) | 0,866 | 0,953 |

- **Padrões com ao menos 1 rótulo primário:**
  - rota semântica: 21.429/21.748 (98,5%);
  - população inteira: 97,5% (os 432 sem candidatos não têm linhas).
- **NP5:**
  - 15.076 linhas semânticas, todas UNOBSERVED sob ABSTAIN;
  - 4.623 linhas determinísticas;
  - todas preservadas e excluídas dos desfechos primários.
- **Sinalizações de evento:**
  - erro fora da taxonomia: 9.035;
  - erro não atribuível: 5.163;
  - evidência insuficiente: 1.582;
  - possível defeito de anotação: 1.318.
- **Suporte por subject:** detalhado em `per_subject_support` (padrões e eventos; y=1, y=0 e abstenção). Há 32 subjects primários.
  - **Mais sustentados (y=1 por padrão):**
    - tense_aspect.present_simple: 6.446;
    - verb_forms.person_number_agreement: 4.924;
    - determiners.articles: 3.003.
  - **Suporte de erro muito baixo:** clause_structure.relative_clauses (2 y=1, 1 y=0) e pronouns.reflexive_constructions (8 y=1). O G6.7 deve tratá-los como de suporte insuficiente; o limiar é decisão do pesquisador.

## 5. Uso, throughput e cota

| Tranche | Subagentes | Ativo (execução dos agentes) | Padrões/h ativo | Relógio (1º lote → último ingest) | Eventos 429 | Concordância dos canários |
| --- | --- | --- | --- | --- | --- | --- |
| I | 218 | 1,15 h | 4.670 | 2,77 h | 1 (reset 18:20) | 0,983 |
| II | 218 | 0,79 h | 6.765 | 4,50 h | 1 (reset 23:20) | 0,981 |
| III | 218 | 0,79 h | 6.783 | 4,90 h | 1 (reset 04:20) | 0,988 |
| IV | 218 | 0,81 h | 6.659 | 11,04 h (inclui ~6 h parado após o reset) | 1 (reset 09:20) | 0,991 |
| **Total** | **872** (+2 da ponte) | **3,54 h** | **~6.070** | 23,4 h | **4** | — |

- **Tokens** (transcripts dos subagentes, incluindo canários): 188,1 M no total.
  - Por subagente: criação de cache 95,3 mil, leitura de cache 66,4 mil, saída 53,5 mil.
  - Por padrão validado: 3.865, 2.692 e 2.172, respectivamente.
- **Cota:**
  - O limite de 5 h foi atingido 4 vezes, cerca de 1 vez por tranche (~5.400 padrões por janela).
  - Em cada vez: o despacho parou, as saídas em voo foram reconciliadas no ingest seguinte e a retomada só aconteceu após o reset.
  - Em todos os eventos, os agentes atingidos já tinham gravado `output.jsonl`, e houve 0 reenvio.
  - Não houve contorno nem laço de espera ativa.
- **Limite semanal:** não foi atingido. As percentagens do `/usage` não são observáveis neste host, e nenhuma foi inferida.
- **Gasto:** US$ 0. Em todos os ledgers G6.6 (produção T1–T4, canário e ponte), a cobrança é `subscription`, com custo e reserva iguais a zero.

## 6. Quarentenas e bloqueios

- **Quarentenas:** nenhuma. Também não houve falha técnica, saída ausente ou reservas em voo.
- **Bloqueios:** nenhum para o G6.6.
- **Pendências do pesquisador** (anteriores e não bloqueantes para o fechamento):
  - uso a jusante das saídas Haiku como rótulos (termos do provedor);
  - fase de avaliação para validação e teste.

## 7. Prontidão para o G6.7 (não materializado)

O manifesto de fechamento descreve os insumos:

- **Rotulagem semântica:** projeção ABSTAIN das 21.748 saídas validadas (piloto 256 + T1–T4 21.492), com ABSTAIN_PARTIAL como sensibilidade.
- **Rotulagem determinística:** y=0 para todo candidato dos 7.333 padrões corretos.
- **Sem candidatos:** 432 padrões, sem linha. Isso não é exclusão.
- **Exclusão do primário:** NP5.
- **Junção:** `event_index.pattern_fp → terminal_status → saídas`, só com estudantes de treino. O sha do arquivo `terminal_status` está no manifesto.
- **Proibido:**
  - desfechos de validação e teste;
  - S0 como rótulo;
  - reclassificar padrões corretos.

**Estado: PRONTO, NÃO MATERIALIZADO.** O G6.7 precisa de autorização própria.

## 8. Reprodutibilidade

```
$env:PYTHONPATH="scripts;src"
.venv\Scripts\python.exe scripts\g6_g66_tranche.py --tranche 4 status
.venv\Scripts\python.exe scripts\g6_g66_tranche_independent_check.py 4
.venv\Scripts\python.exe scripts\g6_g66_closure.py
```

- **Código:**
  - [`g6_g66_tranche.py`](../scripts/g6_g66_tranche.py) (`--tranche N`, `wave`, `note`, `backfill`, `select-rest`, `freeze-continuation`);
  - [`g6_g66_tranche_independent_check.py`](../scripts/g6_g66_tranche_independent_check.py);
  - [`g6_g66_closure.py`](../scripts/g6_g66_closure.py).
- **Dados restritos** (não rastreados): `data/processed/m1_1_c064_g6/restricted/g66/tranche{1..4}/` e `g66/closure/terminal_status.json`.
- **Bundle sanitizado:** `data/reports/m1_1_c064_G66_CLOSURE_BUNDLE.zip`, com sha na mensagem do commit.

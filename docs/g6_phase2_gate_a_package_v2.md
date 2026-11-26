# G6.3 — Pacote consolidado do Researcher Gate A (revisão final, v2)

**Estado: AGUARDANDO DECISÃO DO PESQUISADOR.** Nenhuma inferência externa executada, nenhum
dado restrito transmitido, gasto incremental US$ 0, nenhum acesso a estudantes reservados ou à
Population B, G6.6 não executado.

| | Protocolo |
| --- | --- |
| Proposto (v2) | `data/manifests/c064_g6_phase2_protocol_proposed_v2.json` — fingerprint **`2a86f9d1e4530319da6e7dce6bf46919c414dc585c42d298c323791301a77982`** |
| Histórico (v1, inalterado) | `data/manifests/c064_g6_phase2_protocol_proposed.json` — `a8b12778…b113` (substituído; não aprovar) |

Fingerprint = SHA-256 do JSON canônico do objeto `protocol` (gerado por
`scripts/g6_phase2_gate_a_protocol_v2.py`, que recusa rodar se o v1 tiver mudado). Contabilidade
exata: `data/reports/c064_g6_phase2_request_accounting_v2.json`; regras em
`src/buildarticle/data/c064/g6/adjudication.py` (testes: `tests/test_c064_g6_adjudication.py`).

**Preservado sem alteração:** implementação de 132992a, baseline 38/38, populações, semente,
split desenvolvimento/auditoria, alocação ∝ √eventos, amostra probabilística + dirigida, 40
repetições por classificador, contratos e minimização de payload, critérios pré-registrados,
hipótese de reconciliação S0 (`g6-s0-reconciliation-v1-PROPOSED`), taxonomia v2.1 e
elegibilidade definitiva.

## 1. Condições dos provedores (verificadas em fontes públicas em 2026-11-26)

| Item | Fonte pública | Situação na conta |
| --- | --- | --- |
| Haiku 5.5 | `claude-haiku-5-5`, US$ 0,10/0,50 por MTok; API sob Commercial Terms (eficácia 2025-06-17), sem treino em Customer Content | **Não verificado**: elegibilidade da organização na Console, chave do projeto e limite mensal de gasto |
| Canal de assinatura | Free/Pro/Max/Ultra regidos pelos Consumer Terms; limites "assumem uso ordinário e individual" | **Não usado** para inferência automatizada |
| Jev | `jev-1.14.0` listado como *Current* em docs.typesafe.ai/models (US$ 42 por bilhão de tokens de entrada; saída gratuita); `jev-latest`/`jev-preview` são aliases dele e **não serão usados**; aviso de descontinuação prometido com 30 dias | **Não verificado**: `GET /v1/models` da conta (chamada sem custo, não feita) |
| Endpoint TypeSafe | `POST https://api.typesafe.ai/v1/systemone`; `GET /v1/models` (openapi.json) | — |
| ZDR TypeSafe | Help Center (atualizado ~2026-11-03): "turn on zero data retention… free for every organization"; porém a página de modelos remete detalhes de ZDR "para clientes enterprise" e o MCA não menciona ZDR — **redação inconsistente** | **Não verificado**: ativação na organização |
| Compartilhamento voluntário de consultas | Programa opt-in (blog jev-1.14); ausente do MCA | **Não verificado**: desligado |
| Recarga automática | MCA §8.2(a): recarga automática de créditos é opt-in | **Não verificado**: desligada |

Nenhuma configuração de conta é declarada verificada. Evidência exigida antes da execução:
captura/exportação das configurações (ZDR ativo, compartilhamento desligado, recarga desligada,
saldo pré-pago), resposta de `GET /v1/models` listando `jev-1.14.0`, e limite mensal de gasto
na Console Anthropic ≤ teto aprovado.

## 2. Compatibilidade contratual (leitura dos textos públicos; não é parecer jurídico)

| Termo | Texto relevante | Avaliação |
| --- | --- | --- |
| Anthropic Commercial Terms §D.4 | Veda acessar os Serviços para construir produto concorrente, "including to train competing AI models"; §B: o cliente é dono dos Outputs | Rótulos fracos para um preditor educacional não concorrente **não são vedados pelo texto** → COMPATÍVEL NO TEXTO, sujeito à confirmação da finalidade não concorrente |
| Anthropic Consumer Terms §3 | Item 7: veda acesso automatizado/por script "except… via an Anthropic API Key or where we otherwise explicitly permit it"; item 2: veda desenvolver produtos concorrentes "including to develop or train any AI or ML… models" | Planos de consumo **BLOQUEADOS** para classificação e adjudicação |
| TypeSafe MCA §2.3(b) | Veda usar os Serviços ou qualquer Output para "model distillation", para "train a model to imitate the output of the Services" ou para desenvolver produto similar/concorrente | Um modelo treinado com rótulos de atribuição do Jev pode ser lido como "treinado para imitar o output". A ausência de intenção de destilar **não basta** → **BLOQUEADOR NÃO RESOLVIDO** |
| TypeSafe MCA (outros) | §2.3(j) limites de uso; §2.3(m) sem violar direitos de terceiros; §4.1 telemetria derivada de Customer Data "in perpetuity"; §4.2 Output cedido ao cliente; "Order" inclui checkout do site | Retenção/telemetria é risco residual (ZDR mitiga) |
| SLAM | Dataverse doi:10.7910/DVN/8SWHNO v4 (2019-02-13), **reverificado hoje**: CC BY-NC 4.0; citação Settles, Brust, Gustafson, Hagiwara, Madnani (2018), indicar transformações | Uso não comercial de pesquisa a confirmar pelo pesquisador; a licença não trata de processamento por terceiros — processar para a finalidade não comercial do licenciado não é vedado pelo texto |

**Bloqueadores registrados (não contornados):**

* **BLK-1** — MCA §2.3(b) × uso de saídas do Jev como supervisão fraca. Opções: confirmação
  escrita da TypeSafe; ou restringir o Jev a **avaliação comparativa apenas** (sem que suas
  saídas virem rótulos de treino).
* **BLK-2** — evidências da conta TypeSafe (ZDR, compartilhamento desligado, recarga desligada).
* **BLK-3** — evidências da conta API Anthropic (elegibilidade, chave, limite de gasto).
* **BLK-4** — rota do adjudicador (ver §4).
* **BLK-5** — confirmação da finalidade não comercial de pesquisa (CC BY-NC).

## 3. Amostra (confirmada, inalterada)

Semente `g6.3-pilot-seed-31ace6106f4f166bb5458b1698da9ab1`; split por hash, auditoria 1/2.
Probabilística: 320 padrões (auditoria 180 erro + 60 corretos; desenvolvimento 60 + 20).
Dirigida (sem probabilidade de inclusão): ≤ 44 auditoria + ≤ 27 desenvolvimento. Repetição: 40
padrões de auditoria (20 + 20) uma vez por classificador. Probabilidades de inclusão
inalteradas; repetições e escalonamentos não as alteram.

## 4. Contabilidade exata de pedidos

**Classificadores** (por modelo; os dois modelos recebem payloads idênticos):

| Tipo | Por modelo | Total (2 modelos) |
| --- | ---: | ---: |
| Inferências primárias (padrões únicos, limite superior) | 391 | 782 |
| Repetições | 40 | 80 |
| **Inferências nominais** | **431** | **862** |
| Margem de retry (⌈10% × 431⌉; máx. 2 tentativas por chave) | 44 | 88 |
| **Teto de tentativas** | **475** | **950** |

O teto vinculante é por modelo (475); 950 = 2 × 475. O valor 949 do relatório de desenho é
⌈10% × 862⌉ + 862 — mesmo orçamento, arredondado globalmente, não é outro limite.

* **Haiku:** 1 pedido Messages API por tentativa (o raciocínio é interno, não é pedido).
* **Jev:** 1 `POST /v1/systemone` por tentativa. As *questões* dentro de um pedido **não são
  pedidos**: padrão com erro = 3 × subjects + 4 (média ≈ 16,6; máx. 34); padrão correto =
  2 × subjects + 2 (média ≈ 10). Cobrança só por tokens de entrada.
* **Adjudicação: contada à parte, nunca entra nos 950.**

| Tipo de pedido de adjudicação | Unidades | Pedidos |
| --- | ---: | ---: |
| Calibração (desenvolvimento: 15 erro + 5 corretos) | 20 | 40 |
| Teste-reteste cego da calibração | 5 | 10 |
| Auditoria probabilística (semântica, base de desenho) | 240 | 480 |
| Auditoria dirigida (diagnóstica, sem π) | ≤ 44 | ≤ 88 |
| Linhas alteradas pela S0 (família *statistical-assisted*, separada) | ≤ 40 | ≤ 80 |
| **Primários (estágio 1 + estágio 2 por unidade)** | **349** | **698** |
| Escalonamentos MEDIUM (teto 15% das unidades, refaz os 2 estágios) | ≤ 53 | ≤ 106 |
| Retries de adjudicação (≤ 10% dos primários, 1 por pedido) | — | ≤ 70 |
| **Limite superior de pedidos de adjudicação** | | **874** |

Esperado: 18 escalonamentos, 35 retries → 769 pedidos. Chamada não inferencial: `GET /v1/models`
(sem custo).

## 5. Protocolo de adjudicação revisado (`g6.3-adjudication-protocol-v2-PROPOSED`)

* **Modelo:** `claude-opus-5-5`, adjudicador independente e cego (não é 3º classificador).
* **Esforço:** LOW por padrão; MEDIUM só se o **estágio 1** (cego às saídas dos
  classificadores) marcar `escalate=true` com motivo de lista fechada
  (`competing_construction_correspondence`, `lexical_or_orthographic_ambiguity`,
  `multi_error_interaction`, `definition_boundary_case`) — logo o escalonamento não pode
  depender de divergência entre classificadores. A unidade é refeita em MEDIUM; o registro LOW
  é mantido e o MEDIUM é final. Nunca HIGH/XHIGH/MAX. >15% de escalonamento → halt.
  `max_tokens`: 4.096 (LOW), 8.192 (MEDIUM).
* **Procedimento (inalterado em substância):** estágio 1 só com o payload → julgamento próprio
  por subject; estágio 2, na mesma conversa, saídas A/B em ordem semeada sem nomes de provedor →
  avaliação nas 7 categorias pré-registradas.
* **Concisão:** saída JSON por esquema estruturado, só enums + 1 nota ≤ 200 caracteres;
  instruções congeladas e cacheáveis; sem evidência repetida; sem *fallback* de modelo; recusa
  registrada e repetida uma vez no mesmo modelo (> 5% → halt).
* **Segmentos e checkpoints:** S-CAL (25 unidades de desenvolvimento) → S-AUD-P (240) → S-S0
  (≤ 40) → S-AUD-D (≤ 44). Chave idempotente `sha256(fp | unidade | estágio | esforço |
  tentativa)` no ledger restrito; chave concluída nunca é reenviada; unidade com estágio 1 pronto
  retoma no estágio 2.
* **Calibração (S-CAL):** mede validade de esquema, taxa de escalonamento, concordância
  teste-reteste e **consumo observado por unidade**; nunca entra nas estimativas de auditoria;
  ajuste de prompt após S-CAL ⇒ protocolo v3 com novo fingerprint.
* **Regra de cota:** antes de cada segmento, consumo projetado (a partir de S-CAL) ≤ saldo
  restante − reserva de **25%** (faixa 20–30%, a confirmar). Caso contrário: parar e propor
  redução; retomar após o reset semanal só com consentimento. Nunca contornar limites.
* **Redução estatisticamente defensável (pré-registrada):** (1) dirigidos para 2 por tag;
  (2) S0 para 20; (3) auditoria probabilística por subamostra em duas fases, células
  estrato × concordância A/B: discordâncias primeiro, concordâncias à mesma taxa, ≥ 2 por célula
  não vazia, **piso 146 unidades** (regra do limite superior ≤ 2× o limiar de 5%, efeito de
  desenho 2); probabilidade de 2ª fase n/N conhecida, estimador de dupla expansão.
* **Famílias de observação separadas:** semântica-apenas (auditoria) vs *statistical-assisted*
  (S0); rótulos suaves nunca promovidos a desfechos confirmados; comparação S0/S1 não reaberta.

**Rota do adjudicador (BLK-4):**

| Rota | Condição | Medida de consumo |
| --- | --- | --- |
| PLANO (cota semanal) | Só plano **Team/Enterprise** (Commercial Terms) **e** confirmação de que adjudicação em lote via subagentes do Claude Code é uso ordinário permitido; agente sem ferramentas, modelo `opus`; identidade autodeclarada | ≈ 19,4 M tokens esperados / 32,8 M pior caso, dos quais ~16 M de sobrecarga de harness **assumida** (20 k/pedido) — a calibração mede a real e converte em % do medidor semanal |
| API (monetária) | Só com autorização explícita de gasto; **nunca** como fallback automático | Ver §6 |

Com plano de consumo, nenhuma rota de plano é admissível. Sem nenhuma rota aprovada, a
adjudicação fica bloqueada e o G6.4 só pode retornar INCONCLUSIVE (ou depender de revisão humana).

## 6. Avaliabilidade interlínguas e reconciliação

* **Abstenção aceita:** subjects sem construção inglesa defensável recebem desfecho
  supervisionado ausente; rótulos de presença *source-only* preservados; taxonomia e
  elegibilidade intocadas. Os 4 candidatos preliminares afetados (`copula_selection`,
  `gender_number_agreement`, `formal_informal_address`, `preposition_article_contraction`)
  aparecem, com contagens, em todo diagnóstico de cobertura e elegibilidade.
* **Validação no piloto:** julgamento de avaliabilidade do estágio 1 × cada decisão de
  abstenção/NOT_PRESERVED, por subject com IC Wilson 95%; confirmada só com ≥ 10 casos e
  concordância ≥ 0,90, senão segue PROPOSTA.
* **S0:** hipótese preservada; observações semânticas e assistidas estatisticamente separadas.

## 7. Gastos esperados, pior caso e teto (US$)

| Item | Esperado | Pior caso | Teto proposto |
| --- | ---: | ---: | ---: |
| Jev (≤ 475 tentativas) | 0,11 | 0,40 | 2,00 |
| Haiku via API (≤ 475 tentativas) | 0,86 | 2,39 | 3,00 |
| Adjudicador Opus 5.5 via API, LOW (se autorizado) | 26,57 | 129,99 sem teto¹ | 45,00 |
| **Total** | **≈ 27,54** | **limitado pelo teto** | **50,00 (rígido)** |
| Adjudicador via plano (se BLK-4 resolvido) | 0 incremental (cota) | 0 | — |

¹ Todos os 874 pedidos no `max_tokens`; inatingível porque o ledger reserva o pior caso antes de
cada pedido e para no teto. Antes: v1 esperava US$ 36 / teto US$ 75 (adjudicação esforço padrão,
1 pedido por unidade). Tokens do adjudicador são **assumidos** até a calibração; tamanhos de
payload são medidos. Preços a reconfirmar na aprovação. Sem adjudicador: ≈ US$ 1 / US$ 2,8.

## 8. Decisões solicitadas ao pesquisador

1. Aprovar (ou alterar) o protocolo v2 **`2a86f9d1…7982`** (o v1 `a8b12778…` fica histórico).
2. Haiku via API Anthropic elegível: fornecer evidência da conta (BLK-3) e chave apenas no
   `.env` (nunca versionada).
3. Jev `jev-1.14.0`: fornecer evidências da conta (BLK-2) e decidir BLK-1 — (a) obter
   confirmação escrita da TypeSafe, ou (b) Jev apenas como comparador de avaliação, sem gerar
   rótulos de treino.
4. Rota do adjudicador Opus 5.5 (BLK-4): PLANO (exige Team/Enterprise + confirmação) ou API
   (autorização explícita de gasto) ou adiar a adjudicação.
5. Reserva operacional: 25% (ou outro valor entre 20–30%).
6. Tetos: Jev US$ 2; Haiku US$ 3; adjudicador-API US$ 45; total rígido US$ 50.
7. Confirmar finalidade não comercial de pesquisa e atribuição SLAM (BLK-5) e autorizar a
   transmissão do payload minimizado aos provedores aprovados.
8. Aceitar a política de abstenção e a regra de redução pré-registrada (piso 146).
9. Revisão humana de 60 padrões de auditoria (sim/não).

Fontes lidas em 2026-11-26: help.typesafe.ai/articles/5974925716; typesafe.ai/legal/mca;
api.typesafe.ai/openapi.json; docs.typesafe.ai/models; docs.typesafe.ai/introduction;
typesafe.ai/blog/jev-1-14; anthropic.com/legal/commercial-terms;
anthropic.com/legal/consumer-terms; code.claude.com/docs/en/legal-and-compliance; API do
Dataverse para doi:10.7910/DVN/8SWHNO.

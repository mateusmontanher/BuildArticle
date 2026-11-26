# G6.3 — Pacote de decisão do Researcher Gate A (autorização do piloto)

**Estado: AGUARDANDO DECISÃO DO PESQUISADOR.** Nenhuma referência, máscara ou evidência restrita
foi transmitida; gasto incremental US$ 0. Protocolo proposto:
`data/manifests/c064_g6_phase2_protocol_proposed.json`, fingerprint
**`a8b12778b782d3ed84494cc778e73e6a82554e7994f2391f71f36a975ee9b113`** (SHA-256 do JSON
canônico do objeto `protocol`). A aprovação deve citar esse fingerprint; qualquer alteração gera
nova versão.

Baseline da Fase I verificada: PASS 38/38 (`docs/g6_phase2_baseline_integrity.md`).

## 1. Modelos propostos

| Papel | Proposta | Identidade |
| --- | --- | --- |
| Classificador 1 | Haiku — canal **H-API** `claude-haiku-5-5` (recomendado) ou H-SUB (alias `haiku` via Agent tool, bloqueado) | H-API: campo `model` verificável; H-SUB: só autodeclaração |
| Classificador 2 | Jev (TypeSafe System One) — **fixar** `jev-1.13.0` (produção) ou `jev-1.14.0` (preview; pin histórico do projeto) | resposta deve ecoar o modelo fixado |
| Adjudicador independente (não é 3º classificador) | `claude-opus-5-5` via API, cego à origem | campo `model` |

## 2. Condições de processamento

Ver `docs/g6_phase2_provider_authorization_matrix.md`. Resumo: H-SUB bloqueado até confirmar tipo
de conta e cláusula de uso automatizado (Consumer Terms §3; AUP de 2026-11-12); H-API sob termos
comerciais (sem treino, 30 dias); Jev sem treino com Input, retenção sem prazo declarado, opt-in
de "jaggedness" a confirmar desligado, MCA não lido; licença SLAM CC BY-NC 4.0 verificada em
2026-11-24 (releitura de hoje falhou), finalidade não comercial a confirmar.

## 3. Payload (campos enviados e excluídos)

Enviados, por padrão exato: tokens da referência (forma, UPOS, morfologia/fPOS, relação, head),
máscara, posições incorretas, vizinhanças, enunciado espanhol, definições congeladas dos subjects
candidatos, prior de correspondência, posições dos detectores locais, versões. Excluídos e
verificados em código: IDs de aluno/evento, histórico, S0/S1, tempo/dias/sessão/cliente/país,
multiplicidade/frequência, partição, validação/teste, Population B
(`docs/g6_phase2_classifier_io_spec.md`). Medição local de todos os payloads reais:
`data/reports/c064_g6_phase2_payload_sizes.json` (ver §9).

## 4. Amostra experimental proposta

* Semente pré-registrada `g6.3-pilot-seed-31ace6106f4f166bb5458b1698da9ab1`; split por hash do
  padrão, fração de auditoria 1/2.
* Erro (população `1842ab89…`, 18 estratos): auditoria 180, desenvolvimento 60; alocação
  ∝ √eventos, mínimo min(4, N_h); IC 95% pareado por padrão ±9,3 p.p. (p=0,5) e ±5,6 p.p.
  (p=0,1) no total estratificado; estratos pequenos com "take-all" dentro do split.
* Corretos (população nova `da6029cd…`, 6 estratos formato × labels): auditoria 60,
  desenvolvimento 20.
* Dirigidos (sem probabilidade de inclusão; relatados à parte): 5 por tag na auditoria (44) e 3
  no desenvolvimento (27). Tradução, ambiguidade lexical/ortográfica e evidência insuficiente
  serão categorias diagnósticas post hoc da revisão cega, não estratos pré-amostrais.
* Repetição: 40 padrões de auditoria (20 erro + 20 corretos) uma vez por modelo.
* Revisão humana: 60 padrões de auditoria, se o pesquisador puder; senão AI_ADJUDICATED_ONLY.

## 5. Separação desenvolvimento/auditoria

Splits disjuntos por construção; sobreposição por exercício canônico/enunciado reportada.
Prompt, esquema e regras só se ajustam com resultados de desenvolvimento; qualquer ajuste gera
protocolo v2 com novo fingerprint e preserva os resultados v1. A auditoria nunca alimenta ajuste.

## 6. Critérios de qualidade pré-registrados

Estruturais: ≥ 95% válidos após retry; 0 IDs inválidos aceitos; falhas técnicas ≤ 5%.
Evidência (amostra probabilística de auditoria, adjudicação cega): atribuição de erro sem
suporte ≤ 10%; acerto sem suporte ≤ 10%; projeção interlínguas incorreta ≤ 5%; 0 explicações
fabricadas aceitas; aprovação só se o limite superior de 95% ≤ 2× o limiar. Consistência:
concordância exata de conjuntos na repetição ≥ 0,80 (vazio/vazio = 1, com taxa de vazios
conjuntos reportada). Regra C_e por subject: validada só com ≥ 10 casos adjudicados e precisão
≥ 0,90 (Wilson inferior ≥ 0,75). Seleção do classificador pela qualidade de evidência, nunca por
cobertura, número de erros ou concordância entre modelos; sem aprovado → INCONCLUSIVE.

## 7. Protocolo de avaliabilidade

`docs/g6_phase2_assessability_protocol.md` e `docs/g6_phase2_correct_event_assessability.md`.
Achados pré-piloto: 4 dos 27 candidatos preliminares (copula_selection,
gender_number_agreement, formal_informal_address, preposition_article_contraction) não têm
correspondente na referência inglesa (182.039 incidências em eventos corretos e 85.432 em
eventos com erro ficam sem desfecho supervisionado); só 22,7% dos eventos corretos têm todos os
subjects com construção detectada; 6.747 de 7.434 padrões corretos exigem validação semântica.

## 8. Volume máximo do piloto

≤ 391 padrões únicos (320 probabilísticos + ≤ 71 dirigidos); por modelo 431 inferências
(incl. 40 repetições), ≤ 475 tentativas com retry (máx. 2 por chave); 2 modelos ≤ 950
tentativas; adjudicação ≤ 324 (240 auditoria probabilística + ≤ 44 dirigidos + ≤ 40 linhas
alteradas por S0).

## 9. Custos incrementais (esperado / pior caso)

Base: tamanhos **medidos localmente** em todos os 29.513 padrões (0 falhas de minimização):
tarefa Haiku média 16,2 KB (máx. 26,4 KB); corpo Jev média 23,8 KB (máx. 57,2 KB); 4,2
subjects candidatos por padrão em média. Tokens/byte 0,25 (esperado) e 0,35 (pior caso).
Preços a reconfirmar na aprovação.

| Item | Tentativas | Esperado | Pior caso | Teto proposto |
| --- | ---: | ---: | ---: | ---: |
| Jev (US$ 42/bilhão entrada; saída não cobrada no histórico) | 453 / 475 | US$ 0,11 | US$ 0,40 (reserva conservadora do ledger: US$ 1,31) | US$ 2 |
| Haiku via API (US$ 0,10 / 0,50 por MTok; saída inclui raciocínio, 3k esperado, `max_tokens` 8.192 no pior caso) | 453 / 475 | US$ 0,86 | US$ 2,39 | US$ 3 |
| Haiku via assinatura (H-SUB) | 453 / 475 | US$ 0 (≈ 475 pedidos de cota) | US$ 0 | — |
| Adjudicador Opus 5.5 via API (US$ 4 / 20 por MTok; ~7k entrada e 4k saída esperados; `max_tokens` 8.192) | ≤ 324 | US$ 35 | US$ 70 | US$ 70 |
| **Total** | | **≈ US$ 36** | **≈ US$ 73** | **US$ 75 (rígido)** |

Custos de revisão humana não monetários; computação local desprezível. Sem o adjudicador, o
piloto comparativo custa ≈ US$ 1 (esperado) / US$ 2,8 (pior caso).

Projeção preliminar de produção (G6.5 a recalcular com o piloto): R1 = 22.079 padrões de erro +
até 6.747 padrões corretos que exigem semântica, +10% de retry ≈ 31,7 mil tentativas. Haiku-API
≈ US$ 60 esperado / US$ 159 pior caso; Jev ≈ US$ 8 / US$ 27; Haiku-assinatura US$ 0 com ≈ 31,7
mil pedidos de cota. Não é orçamento de produção — só ordem de grandeza.

## 10. Retry, quota e halt

Máx. 2 tentativas por (padrão, modelo, repetição); depois quarentena. Ledger restrito com
reserva transacional, escopo congelado, idempotência e teto por provedor. Halts: teto atingido;
payload que falhe a minimização (imediato); violação de esquema > 20% ou falha técnica > 20%
após ≥ 30 pedidos; explicações fabricadas > 5%; identidade de modelo divergente; HTTP 429
(pausa, sem contornar); comportamento inesperado ou violação de protocolo.

## 11. Revisão independente

Adjudicador cego (Opus 5.5 via API): primeiro julga o payload sozinho; depois avalia as saídas
A/B em ordem aleatória semeada, sem nomes de provedor. Rótulos AI_ADJUDICATED vs
HUMAN_REVIEWED; concordância com IA nunca é reportada como acurácia; ninguém recupera a resposta
real do aluno — avalia-se se a atribuição é justificada pela evidência observável.

## 12. Limitações e riscos não resolvidos

Resposta do aluno indisponível; referência pós-resposta; correspondência de construção ≠
alinhamento de instância; detectores sobre parse automático; avaliação sem referência humana se
não houver revisão humana; Jev sem justificativa textual (comparação de qualidade de explicação
assimétrica); risco de circularidade S0 → rótulos inferidos → P; risco residual de
reidentificação não avaliado formalmente; dependência de termos de provedor não totalmente
verificáveis publicamente.

## 13. Decisões solicitadas ao pesquisador

1. Aprovar (ou alterar) o protocolo `a8b12778…`.
2. Canal Haiku: H-API (exige `ANTHROPIC_API_KEY` no `.env`, nunca versionada) ou H-SUB (exige
   confirmação de conta comercial e de que o uso em lote é permitido).
3. Versão Jev fixada (`jev-1.13.0` ou `jev-1.14.0`) e confirmação do opt-in desligado/MCA.
4. Autorizar a transmissão de referências + máscaras + evidência mínima a cada provedor
   aprovado, com finalidade não comercial e atribuição SLAM.
5. Adjudicador Opus 5.5 via API (ou alternativa) e teto.
6. Tetos: Jev US$ 2; Haiku-API US$ 3; adjudicador US$ 70; teto rígido total US$ 75.
7. Revisão humana de 60 padrões (sim/não).
8. Confirmar priors NOT_PRESERVED (5 subjects sem supervisão nesta direção) como regra do piloto.

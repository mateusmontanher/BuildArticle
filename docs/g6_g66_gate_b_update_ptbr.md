# G6.6 — Gate B atualizado: atribuição determinística de acertos e micropiloto Jev especializado

**Data:** 2026-11-27. **Base:** `37ec096` + `d479179` (G6 Fase II completa). **Gasto do micropiloto:** US$ 0,0072 (TypeSafe). Nenhuma inferência Anthropic/OpenAI.

**Estado:**
- Experimento A (hipótese otimista para eventos totalmente corretos): **implementado, validado, dry run populacional reconciliado.**
- Experimento B (Jev especializado): **executado; conclusão UNFAVORABLE** pelos critérios congelados.
- G6.6 **não executado.** Aguarda aprovação deste Gate B.

Toda referência semântica é adjudicação por IA (Opus 5.5 / GPT‑6.2 Sol), não verdade humana. QA independente: **28/28**. Testes novos: 26.

Relatórios: [`c064_g66_optimistic_correct.json`](../data/reports/c064_g66_optimistic_correct.json) · [`c064_g66_jev_micropilot.json`](../data/reports/c064_g66_jev_micropilot.json) · [`c064_g66_micropilot_independent_check.json`](../data/reports/c064_g66_micropilot_independent_check.json).

## 1. Implementação determinística e QA

Módulo [`optimistic.py`](../src/buildarticle/data/c064/g6/optimistic.py), política `g6.6-hybrid-attribution-v1-optimistic-correct`.

| Rota do evento | Regra |
| --- | --- |
| Todos os rótulos de token = 0, com candidatos | `y=0` para todo subject candidato, sem classificador externo |
| ≥ 1 token incorreto | atribuição semântica + ABSTAIN (só `ERROR_SUPPORTED`→1 e `CORRECT_SUPPORTED`→0) |
| Rótulo ausente, não binário ou lista vazia | quarentena; nada é inferido |
| Sem candidatos | evento preservado, sem observação |

**Proveniência.** Cada rótulo carrega `label_source = OPTIMISTIC_DETERMINISTIC_CORRECT`, a versão da política e o contexto semântico bruto **inalterado**: prior de correspondência, detector local e estado/avaliabilidade histórica com a fonte. Também traz ressalvas explícitas: `PRIOR_NOT_PRESERVED`, `PRIOR_PARTIAL`, `CONSTRUCTION_NOT_DETECTED`, `RAW_NOT_PRESERVED`, `RAW_PARTIAL`, `RAW_UNOBSERVED`, `RAW_AMBIGUOUS`.

O `y=0` otimista **nunca** é gravado como `CORRECT_SUPPORTED`, adjudicação humana, domínio verificado ou competência translinguística. Nenhuma classificação ou adjudicação histórica foi sobrescrita.

**Testes:** detecção de evento correto, rejeição de rótulos inválidos/ausentes (`None`, `2`, `-1`, `0.0`, `bool`, texto), expansão, preservação de estados brutos, proveniência, ABSTAIN para eventos com erro, idempotência e ausência de acesso a desfechos reservados.

## 2. Classificações externas eliminadas (reconciliação exata)

| Inventário | Esperado | Medido |
| --- | --- | --- |
| Padrões semânticos únicos | 29.513 | **29.513** |
| Padrões totalmente corretos | 7.434 | **7.434** (7.333 com candidatos, 101 sem) |
| Padrões com erro | 22.079 | **22.079** (21.748 com candidatos, 331 sem) |
| Classificações eliminadas | ~7.267 | **7.267** |
| Classificações de erro restantes | ~21.492 | **21.492** (256 já no cache do piloto) |

Os 66 padrões corretos já classificados no piloto também recebem o rótulo determinístico. As saídas Haiku deles ficam como referência.

## 3. Cobertura supervisionada e distribuição por subject

**Amostra A.3** — 50 padrões corretos probabilísticos da auditoria (12 Opus, 38 GPT), 160 linhas subject:

| Política | Cobertura `y=0` | Ponderada por padrão | Ponderada por evento |
| --- | --- | --- | --- |
| ABSTAIN (referência IA) | 0,794 (127) | 0,772 | 0,802 |
| ABSTAIN_PARTIAL (referência) | 0,794 | 0,772 | 0,802 |
| ABSTAIN (Haiku) | 0,794 | 0,772 | 0,802 |
| ABSTAIN (Jev original) | 0,750 | 0,740 | 0,752 |
| **Otimista determinística** | **1,000** (160) | 1,000 | 1,000 |

- **33 correções novas, todas onde a referência julgou `NOT_PRESERVED|UNOBSERVED`.**
  - 23 com prior `NOT_PRESERVED`: cópula 14, concordância de gênero 7, tú/usted 2.
  - 10 sem esse prior: concordância pessoa‑número 8, artigos 1, pretérito imperfeito 1.
- **Outras ressalvas nas atribuições:** avaliabilidade parcial na referência em 8 (já `y=0` sob ABSTAIN), prior parcial em 106 e construção não detectada localmente em 40. Nenhuma `AMBIGUOUS`.
- **Nenhum defeito de implementação:** nenhum evento com erro foi incluído e a proveniência é íntegra.

**Dry run populacional A.4** — treino, 1.815 estudantes, sem dataset materializado:

| Medida | Valor |
| --- | --- |
| Eventos históricos afetados (corretos com candidatos) | 360.869 |
| Observações subject `y=0` projetadas | 1.149.066 |
| Linhas subject de eventos com erro (pendentes de classificador) | 486.255 |
| Participação determinística nas linhas subject | 70,3% |
| Estudantes com observações determinísticas | 1.815/1.815; mediana 535 (p5 258, p95 1.371) |
| Participação determinística por estudante | mediana 0,72 (p5 0,51; p95 0,87) |
| Excluídos | 12.904 eventos em quarentena; 33.646 sem candidatos, preservados sem observação; 0 padrões com rótulos inválidos |

| Ressalva nas linhas determinísticas | Linhas | % |
| --- | --- | --- |
| `PRIOR_PARTIAL` | 761.971 | 66,3 |
| `CONSTRUCTION_NOT_DETECTED` | 406.494 | 35,4 |
| `PRIOR_NOT_PRESERVED` | 182.039 | 15,8 |
| sem ressalva | 155.037 | 13,5 |

**Consequência material para decisão.** Os 5 subjects com prior `NOT_PRESERVED` recebem só `y=0` e nunca `y=1`, porque nos eventos com erro ficam `UNOBSERVED` e ABSTAIN se abstém. São cópula (98.788), concordância de gênero (57.234), tú/usted (23.706), contração (2.277) e subjuntivo (34). O rótulo desses subjects é degenerado: o P aprenderia "nunca erra". A ressalva está em cada rótulo, então o G6.7 pode excluí‑los sem recomputar. **Isto é decisão do pesquisador (item D2).**

## 4–5. Jev especializado × Jev original × Haiku (avaliação congelada)

**O que muda em relação ao contrato G6.3** ([`jev_specialized.py`](../src/buildarticle/data/c064/g6/jev_specialized.py)):
- perguntas `noul` binárias por par (subject × token incorreto), no lugar da escolha abstrata de estado;
- várias posições de erro por subject;
- prior `NOT_PRESERVED` resolvido deterministicamente, sem perguntar ao Jev;
- correção exige resposta positiva explícita e posição;
- conflito ou incerteza (0,3–0,7) vira `AMBIGUOUS`;
- estado compacto, com rótulo `error` por token.

**Amostra.** 40 padrões de erro adjudicados, enriquecidos por cotas: 10 de desenvolvimento e 30 de avaliação.
- Semente `g6.6-jev-micropilot-20261127`; sha da amostra `64f95c9e…`.
- **Protocolo congelado antes da avaliação:** `e797d021…`, com hash do código, limiares, mapeamento e critérios.
- O desenvolvimento não levou a mudança no contrato (3 divergências; ver §6).

**Avaliação** — 30 padrões, 101 linhas subject:

| Métrica | Especializado | Haiku | Jev original |
| --- | --- | --- | --- |
| Precisão de erro (micro) | 0,914 | 0,971 | 0,935 |
| Revocação de erro | 0,914 | **0,971** | 0,829 |
| F1 de erro | 0,914 | **0,971** | 0,879 |
| Conjunto de erros exato | 26/30 (19/23 sem vazios conjuntos) | 28/30 (21/23) | 23/30 (16/23) |
| Jaccard (união não vazia) | 0,862 | 0,942 | 0,746 |
| Erros sem suporte / perdidos | 3 / 3 | 1 / 1 | 2 / 6 |
| `CORRECT` onde a referência diz erro | 0 | 0 | 0 |
| `AMBIGUOUS` / `UNOBSERVED` | 11 / 21 | 3 / 24 | 23 / 16 |
| Cobertura ABSTAIN (referência 0,733) | 0,683 | 0,733 | 0,614 |
| Concordância ABSTAIN | 0,985 (66/67) | 1,000 | 1,000 |
| Reversões ref 0→1 / 1→0 | 1 / 0 | 0 / 0 | 0 / 0 |
| Defeitos translinguísticos | 0 | 0 | 0 |

- **Pareado especializado − Haiku:** F1 por padrão −0,054, IC bootstrap [−0,132; 0,000]. Conjuntos exatos discordantes 0 × 2 (McNemar p = 0,5).
- **Pareado especializado − Jev original:** +0,090 [−0,042; +0,234]; discordantes 4 × 1.
- **Por adjudicador:**
  - Opus (7 padrões): especializado = Haiku, F1 1,0.
  - GPT (23 padrões): especializado 0,889 contra 0,963 do Haiku.
- **Desenvolvimento** (10 padrões): especializado 0,957, Haiku 0,952, Jev original 0,909.

**Critérios congelados:**

| Critério | Resultado | Passa? |
| --- | --- | --- |
| Validade das respostas | 100% | sim |
| Concordância ABSTAIN ≥ 0,95 | 0,985 | sim |
| Queda de F1 de erro vs Haiku ≤ 5 pp | **−5,71 pp** | **não** |
| Queda de revocação ≤ 5 pp | **−5,71 pp** | **não** |
| Queda de cobertura ≤ 5 pp | −4,95 pp | sim (no limite) |
| `CORRECT` sem suporte | 0 | sim |
| Projeção translinguística | 0 | sim |

São 30 padrões enriquecidos, então não há base para equivalência nem para inferioridade estatística. A diferença é de 2 linhas de erro em 35.

## 6. Erros materiais e limitações

1. **Construção repetida em tokens corretos e incorretos**, ou dividida entre um auxiliar incorreto e uma forma correta. Os casos são o pronome sujeito em duas orações, o progressivo, o present perfect e, no desenvolvimento, o artigo repetido. O especializado atribui erro; a referência julga `AMBIGUOUS` ou `CORRECT`. Isso gera a única reversão 0→1 (pronome sujeito).
2. **Erros perdidos em cópula plural** (frase com sujeito plural + `are` + adjetivo). O Jev negou que `are` realiza o presente simples, embora os critérios incluam a cópula, e deixou a concordância na faixa incerta. Em `'m`, a probabilidade de erro de 0,67 ficou abaixo do limiar.
3. **Perda de cobertura.** Uma resposta incerta (0,31–0,59) sobre um token incorreto **não relacionado** bloqueou `CORRECT_SUPPORTED` em 4 linhas. É o custo da regra conservadora.

Os três pontos são ajustáveis numa v2, mas não podem ser reavaliados no mesmo conjunto de avaliação.

**Subconjuntos exploratórios** (não validados): padrões com um só candidato empatam com o Haiku (9/9). Eles são apenas 1.309 dos 21.492 restantes (6%), então **não há rota híbrida justificada.**

## 7. Throughput e gasto medidos

| | Especializado (medido) | Jev original (G6.3, medido) | Haiku (G6.3, medido) |
| --- | --- | --- | --- |
| Requisições HTTP por padrão | 1 | 1 | 1 agente (~3 turnos) |
| Perguntas Jev por padrão | 13,1 (eval) | 14,1 | — |
| Bytes da requisição | 16,0 KB | 19,8 KB | ~2 mil tokens de payload + ~165 mil tokens de harness |
| Tokens de entrada por padrão | 4.180 | 5.195 | — |
| Respostas válidas / retries | 40/40 / 0 | 426/426 | 99% após retry |
| Latência | 291 ms (mediana 293, máx. 336) | não registrada | ~236 por janela de 5 h |
| Custo por padrão | US$ 0,000180 | US$ 0,000184 | US$ 0 (cota) |

- Gasto do micropiloto: US$ 0,0072.
- Gasto TypeSafe acumulado: US$ 0,0857, dentro do teto V3.2 de US$ 1,00.
- Todas as respostas ecoaram `jev-1.14.0`.
- Engenharia: um módulo de contrato e um driver, sem nova credencial.

## 8. Custo e duração estimados (21.492 padrões de erro)

| Rota | Custo | Duração | Base |
| --- | --- | --- | --- |
| Jev especializado | US$ 4,25 | ~1,9 h sequencial | medido, extrapolado, +10% retry |
| **Haiku 5.5 Batch API** | **US$ 8–15** | horas (assíncrono, ≤ 24 h) | estimativa do Gate B escalada de 26.472 para 21.492 padrões |
| Haiku 5.5 API sem lote | US$ 16–28 | horas | idem |
| Haiku por assinatura | US$ 0 | ~91 janelas de 5 h (≥ 455 h) | medido no G6.3; inviável |

A economia do Jev (~US$ 4–11) não é substancial diante da queda de qualidade e do BLK‑1 aberto.

## 9. Recomendação

1. **Adotar a política híbrida** para G6.6–G6.7: otimista determinística nos eventos totalmente corretos e semântica com ABSTAIN nos eventos com erro.
2. **Classificador de produção: Haiku 5.5 pela Batch API** sobre os 21.492 padrões de erro. O Jev especializado é **UNFAVORABLE**. Segue o otimizar‑por‑lotes do Gate B anterior.
3. **Teto proposto: US$ 30**, reduzido de US$ 50 pela eliminação das 7.267 classificações.

## 10. Autorizações pendentes

- **D1. Haiku API:**
  - (a) credencial de API (hoje só há assinatura);
  - (b) teto de gasto;
  - (c) emenda de canal e validação‑ponte em ~40 padrões adjudicados (< US$ 0,10);
  - (d) uso a jusante dos rótulos Haiku.
- **D2. Subjects `NOT_PRESERVED`** (§3): excluir dos rótulos de treino no G6.7, recomendado; ou manter `y=0` como hipótese.
- **D3. Jev:** BLK‑1 continua aberto. As saídas do micropiloto são experimentais e não são rótulos.
- **D4. Opcional:** testar uma v2 do contrato especializado (correções de §6) numa amostra de avaliação nova. Há 147 padrões adjudicados não usados; custo < US$ 0,01. Só se o pesquisador quiser manter o Jev como alternativa.

## 11. Protocolo de produção revisado

[`c064_g66_production_protocol_v2_proposed.json`](../data/manifests/c064_g66_production_protocol_v2_proposed.json), fingerprint `9466f6f0a15cb5386ff05e1d128c187dc598d33014a29703518cf33b6b530ffb`. Estado: **PROPOSED_NOT_AUTHORIZED**.

- Tabela de rotas restrita: sha `26f7dc58…`.
- `scripts/g6_g66_production.py` aceita `"population": "full_training_hybrid_v1"` no manifesto de autorização. Nesse caso, o escopo de despacho é exatamente o dos 21.492 padrões de erro, com verificação do sha da tabela. Padrões corretos nunca entram.

## 12. Reprodução e bundle

```
$env:PYTHONPATH="scripts;src"
.venv\Scripts\python.exe scripts\g6_g66_optimistic_correct.py all
.venv\Scripts\python.exe scripts\g6_g66_jev_micropilot.py select|models|run --split dev|freeze-eval|run --split eval|analyze
.venv\Scripts\python.exe scripts\g6_g66_micropilot_independent_check.py
.venv\Scripts\python.exe scripts\g6_g66_protocol_v2.py
.venv\Scripts\python.exe scripts\g6_g66_micropilot_bundle.py
```

- **Dados restritos** (não rastreados): `data/processed/m1_1_c064_g6/restricted/g66/` (`routes_optimistic_v1.json`, `jev_micropilot/`).
- **Bundle sanitizado:** `data/reports/m1_1_c064_G66_MICROPILOT_BUNDLE.zip` (sha na mensagem do commit).
- **Preservado:** artefatos da Fase II, taxonomia, partições e população congelada sem alteração.

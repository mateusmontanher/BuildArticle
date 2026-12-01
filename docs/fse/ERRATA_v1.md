# Errata v1 — correções de documentação e de entrada em artefatos LP1/LP2 (não reescritos)

Data: 2026-11-30. Escopo: achados de inspeção do FSE-0.0. **Nenhum artefato congelado foi editado.**
Cada item cita o arquivo pelo SHA-256 atual, para que a correção seja rastreável. A correção vale
como registro, não como nova versão de freeze.

## E-01 — Meia-vida de P: documentação diz 7 dias, o modelo congelado usa 1 dia

| Campo | Valor |
|---|---|
| Afirmação errada | "P's recency feature uses a fixed 7-day half-life" |
| Onde aparece | `configs/longitudinal/profiles_v2.json` (SHA-256 `c833febe37156d768632f2539ef38ec7cb62be2f9f65f447250732d3756be20f`), linha 11; `data/manifests/lp2_freeze_v2.json` (SHA-256 `b59e6ff7e3d7aea10a0c2d95abe94de3b74a792e037fba90714c56997a514d17`), linha 465; `data/manifests/lp2_freeze_v2_1_jev.json` (SHA-256 `e6e7997b01ec382ee073cb8260d613f67d998399c06be9cd013f6d494ee53f19`), linha 485 |
| Valor correto | h = 1 dia. Evidências: `runs/p-m2m3-final-v1/model.json` contém `"h": 1` (SHA-256 do checkpoint `9ed355c359c9f63c6ef9fd23ca3b195529f78ae10de50cd083ec87a29852cd19`); `lp2_freeze_v2.json` linha 426 registra `"h": 1.0`; `p_adapter.py` verifica (m, h, C) = (10, 1, 0.1) quando o SHA do checkpoint é usado (linhas 184-187); a fórmula é E* = 1 − 2^(−Δt/h) (`src/buildarticle/data/c2/features.py:28-36`). |
| Origem do 7 | Valor provisório das fases C1/C2/V0: `configs/default.toml` (SHA-256 `f1d2695f9d541d97ba65ef41e80a170f87c3bc8c35dc77beb2dbc3d57b3d63bb`), linhas 147-149, e `data/manifests/c1_contract_v1.json` (SHA-256 `b3e39852b0c634ade97d558dfb4259d3f0458a0eea1f4a3b5fed03ceeb217647`), linha 27. |
| Efeito nos resultados | Nenhum sobre os números do LP1/LP2: o cálculo usa h = 1 de forma consistente, e o erro é só textual. |
| Ação FSE | P no FSE é carregado pelo caminho com verificação de hash (h = 1, m = 10, C = 0,1). O `configs/default.toml` (m = 5, h = 7) **não** é usado pelo FSE. |

## E-02 — Legenda do desfecho ausente no payload calendar-v2 do DeepSeek (achado N7)

| Campo | Valor |
|---|---|
| Afirmação | O prompt do DeepSeek diz que os campos são "explicados na sua legenda" (`src/buildarticle/longitudinal/adapters/qwen_adapter.py`, SHA-256 `cd0625299944fd82767883ad71124b4cc6c663c318e8604175b0da88080f6ab6`, linhas 76-78). |
| Realidade | O payload `calendar-v2` serializa `"outcome": e.y` (0, 1 ou null) sem nenhuma legenda (`src/buildarticle/longitudinal/contracts.py`, SHA-256 `47a8915348f2155f22aefdd89d2252d1b7efe9734adeda47ea8439f0fcbccebf`, linhas 323-379). O caminho LLM usa o serializador nu (`src/buildarticle/longitudinal/adapters/llm_v2.py`, SHA-256 `7a15061ca1a048a14fbc4ae027471c1c0237cded09c8d6d69c464775d494f820`, linhas 494-498). |
| Configuração LP2 | `configs/longitudinal/lp2_llm_config.json` (SHA-256 `79c878f538d06d643c39606a579db72e77109a59581482b1339626c59ae7cbce`): `"history_serialization": "calendar-v2"`. |
| Efeito | O braço DeepSeek do LP2 tem o mesmo tipo de defeito de legenda do Jev V2 (N1 da matriz LP-R), que a matriz não registrou para o DeepSeek. O efeito sobre a concordância do DeepSeek (0,566 micro; 0,497 no perfil D) é **desconhecido**. O braço deve ser rotulado "legenda ausente" em qualquer relatório. |
| Comparações afetadas | P × DeepSeek e B2 × DeepSeek do LP2 não são comparações de entradas equivalentes; o Jev V2.1 (com legenda) e o DeepSeek (sem legenda) também não. |
| Ação FSE | Serialização única `fse-history-calendar-v1-legend`, com legenda explícita para os dois competidores pagos, congelada antes de qualquer previsão FSE (ver `docs/fse/DECISION_LOG.md`, D-15). O braço LP2 do DeepSeek não é reexecutado nem reescrito. |

## E-03 — Itens conhecidos que não afetam o FSE

- `src/buildarticle/longitudinal/evaluation.py:601-602` desempata precision@K por ID do subject, o que a regra V2 proíbe. O FSE usa somente `scientific_v2`. As conclusões V2 do LP2 já usam `scientific_v2`.
- `profiles_v2.json` continua com `status: PROPOSED_NOT_FROZEN` no arquivo, apesar de o freeze (`lp2_freeze_v2.json`) referenciá-lo pelo hash. O FSE copia os valores dos perfis A e D por valor e registra o SHA-256 de origem.
- O `DEFAULT_INFRA_PRICING` de `src/buildarticle/longitudinal/ledger.py:642-653` (0,04048 USD/vCPU-h, marcado não verificado) difere da premissa de custo do freeze (0,044625 USD/vCPU-h). O FSE usa somente o custo de CPU medido, com a premissa declarada à parte.

## Registro

Nenhum arquivo congelado foi alterado por este errata. Qualquer mudança futura exige nova versão de freeze e entrada no `docs/fse/DECISION_LOG.md`.

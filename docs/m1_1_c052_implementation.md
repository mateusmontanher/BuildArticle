# C0.5.2 — Classificação hierárquica Jev, descoberta open-set e paridade SLAM/STAPLE

Preserva C0 (`46bfdc6`), C0.5 (`b2e4c1b`) e C0.5.1 (`cd1027a`). Nenhum rótulo V1/V2 foi reescrito. [Especificação M1.1](https://app.notion.com/p/4205ccb50fb881a2b2eadc1ea75cfdd5) · [ADR-0016](adr/ADR-0016-c052-hierarchical-taxonomy-and-system-one-contract.md)

## Artefatos versionados

| Artefato | Caminho |
|---|---|
| Taxonomia congelada (11 domínios, 38 subdomínios) | `data/taxonomy/pedagogical-hierarchical-c0.5.2-v1.json` |
| Crosswalk V1/V2 → V3 | `data/taxonomy/pedagogical-crosswalk-c0.5-to-c0.5.2-v1.json` |
| Código | `src/buildarticle/data/c052/` (`taxonomy`, `protocol`, `sampling`, `plan`, `executor`, `discovery`, `retrieval`, `export`, `bundle`, `report`, `commands`) |
| Testes | `tests/data/c052/` (offline; respostas do Jev simuladas) |
| Relatório e pacote | `data/reports/m1_1_c052_report.md`, `data/reports/m1_1_c052_REVIEW_BUNDLE.zip` |

## Comandos

```powershell
uv run python -m buildarticle.data c052-prepare            # offline; congela coorte, STAPLE, plano e fingerprint
uv run --env-file .env python -m buildarticle.data c052-run --approved-plan <fingerprint> [--max-requests N]
uv run python -m buildarticle.data c052-bundle             # escreve e valida o ZIP único
```

`c052-run` exige o fingerprint do plano congelado (aprovação financeira explícita), `JEV_API_KEY` no ambiente, grava em um ledger próprio (`c052_requests`, `c052_results`) dentro do cache de identidade e não repete requisições. `--max-requests 1` executa uma sonda de schema.

## Contrato do System One (verificado)

Corpo = `model`, `state`, `questions` (+ `assets`). Sem `context`. A taxonomia viaja em `instructions`/`criteria`; o `state` só tem a evidência (mesmo esquema para SLAM e STAPLE, adaptador de evidência distinto). Respostas: `noul` (probabilidade) e `choice` (opção, confiança, probabilidades). Preço 42 nano-USD por token de entrada (US$ 42 por bilhão = US$ 0,042/Mtok; erratum de 23/11/2026); saída gratuita.

## Amostras congeladas

- **SLAM:** 10 estudantes do treino (5 en_es + 5 fr_en), pessoas disjuntas de C0.5 e C0.5.1, pareamento guloso pela forma do histórico da coorte C0.5.1, semente 20261124, sem outcomes.
- **STAPLE en_pt:** 50 itens da partição `train` em estratos de pistas superficiais × faixa de traduções aceitas.
- **Âncoras:** 68 itens do plano C0.5.1 com V1 e V2 em cache.

## Plano e regra de redução

Prioridade: STAPLE (V3) → âncoras (V3 + ablação plana) → itens elegíveis da coorte nova (V3) em ordem estratificada por hash. Blocos inteiros são adicionados enquanto o limite **pessimista** acumulado ficar ≤ teto proposto de US$ 0,25. V1/V2 ausentes para a coorte nova **não** são solicitados; o custo estimado de completá-los é reportado. Mudança de taxonomia, amostras ou protocolo altera o fingerprint e invalida a aprovação.

## Limitações

Taxonomia provisória sem referência humana; scores não calibrados; sem V1/V2 para STAPLE; vocabulário temático fora de escopo; agrupamento lexical não mede competência.

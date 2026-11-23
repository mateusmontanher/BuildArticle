# M1.1 Gate C0.5.3 — V4 spaCy + Jev (implementação)

**Status:** Etapa A (offline) completa. **Etapa B executada em 23/11/2026** sob autorização expressa do pesquisador (teto US$ 0,15, plano de fingerprint `2141274c54ecfdefd182e6a6d50338317ce572a7850bc250ef56ed0fadbf4c46`): 201 itens, 381 requisições, 0 falhas, US$ 0,0734. Comparação V3×V4 **inconclusiva** (cobertura idêntica 129/201; ver [conclusões](m1_1_c053_stage_b_findings.md)). C1/C2 pendentes; M1 parcial. Decisões: [ADR-0017](adr/ADR-0017-c053-spacy-evidence-in-the-jev-state.md).

## Comandos

```text
uv run python -m buildarticle.data c053-prepare     # offline: spaCy em todos os itens, amostra e plano selados
uv run python -m buildarticle.data c053-bundle      # offline: grava e valida data/reports/m1_1_c053_REVIEW_BUNDLE.zip
uv run python scripts/audit_c053.py                 # auditoria independente (relê o ZIP, refaz o spaCy, confere baseline)
uv run --env-file .env python -m buildarticle.data c053-run --approved-plan <fingerprint> [--max-requests N]   # PAGO
```

`c053-run` só executa com o fingerprint **exato** do plano selado (`data/processed/m1_1_c053/plan.json`, impresso por `c053-prepare` e em `budget_report.md`), com `JEV_API_KEY` no ambiente e depois de autorização financeira expressa do teto proposto. Autorizações do C0.5, C0.5.1 e C0.5.2 não se transferem. Zero retentativas; falha, cobrança incerta ou estouro de reserva param a execução; replay sem chamadas.

## Módulos (`src/buildarticle/data/c053/`)

| Módulo | Papel |
|---|---|
| `linguistics.py` | pipelines treinados, verificação de capacidade, tokens, sinais, ausência honesta, impressão digital, visão compacta para o Jev |
| `state.py` | V4 = estado V3 + `linguistic_analysis`; `assert_controlled`; detector de vazamento; versões de cache |
| `executor.py` | ledger `c053_*`, cache de análises insert-once, `Runner` desabilitado por padrão, replay |
| `corpus.py` | universo (398 itens), passada spaCy com cache, amostra pareada estratificada |
| `plan.py` | dry-run financeiro, curva custo × itens, fingerprint |
| `structural.py` | descoberta morfossintática (H3) e comparação com o baseline lexical |
| `export.py`, `bundle.py`, `report.py`, `commands.py`, `response.py` | tabelas, ZIP e validador, relatórios, CLI, convenções STAPLE |

## Resultados offline (descritivos, sem referência humana)

- 4 pipelines (`*_sm` 3.8.0, spaCy 3.8.18) com parser, lemmatizer e morfologia; 398 itens (348 SLAM + 50 STAPLE), 796 segmentos analisados em ≈ 1 s; segunda passada com 100% de cache e resultado idêntico.
- Amostra pareada congelada: 201 de 355 itens com V3 (129 classified, 56 ambiguous, 16 out_of_taxonomy); 43 itens SLAM sem V3 ficam fora da comparação.
- Plano V4: 402 requisições no máximo; teto pessimista US$ 0,146; esperado ≈ US$ 0,065 (V3 real nos mesmos itens: US$ 0,048); teto **proposto** US$ 0,15 (não é autorização).
- Descoberta: ver `report.md` do bundle; conclusão preliminar e não confirmatória.

## Invariantes verificados (testes e auditoria)

mesma pergunta/opções/limiares que o V3; apenas `linguistic_analysis` difere; sem `context`; sem outcomes, aluno ou histórico no estado; modelos corretos por idioma; papéis separados; texto original e offsets preservados; análise determinística entre lotes; cache sensível a modelo/versão/código; V1/V2/V3 e ledgers anteriores byte a byte inalterados; paid disabled por padrão; nenhum cluster aprovado; STAPLE sem análise das demais traduções e sem alterar o catálogo.

# G6.8 — Auditoria independente e fechamento técnico de G6

**G6.7 COMPLETE com exceção de QA. G6.8 tecnicamente COMPLETE.** G6 fica tecnicamente encerrada no regime local, restrito e experimental. O fechamento cobre a integridade dos dados e preserva a pendência de uso dos outputs Haiku em treinamento.

## Formatação e decisões aplicadas

Usei a decisão mais recente das seções 21.9.1, 21.10.1 e 21.11, juntamente com a especificação canônica e o roadmap. As anotações históricas de status no roadmap antecedem o fechamento técnico local. [C0.6.4](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48) · [Especificação canônica](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e) · [Milestones](https://app.notion.com/p/41e5ccb50fb8817e9eb1e3ce631d4a0b)

A comparação isolada de `2516a5e` e `58d231e` com Ruff 0.17.6 e a mesma configuração encontrou 123 arquivos versionados com diagnósticos idênticos. O checkout original tem finais de linha mistos em `tests/test_g66_production.py`. O blob versionado do arquivo é idêntico nos dois commits. Outros três arquivos herdados apresentaram diferenças nos edits propostos pelo Ruff devido aos finais de linha. A reaplicação dos mesmos bytes locais dos quatro arquivos aos dois baselines, após verificação de que só as quebras de linha diferem, reproduziu a lista de 124 diagnósticos e seus hashes no checkout. Nenhuma violação foi introduzida, agravada ou resolvida pela G6.7. A exceção se limita a essas violações herdadas. O gate global continua **FAIL** e os arquivos preexistentes permanecem sem edição. [Comparação completa](../data/reports/c064_g68_format_baseline.json) · [Exceção formal](../data/reports/c064_g68_format_exception.json)

## Reconciliação e invariantes

| Rota | Padrões | Eventos |
| --- | ---: | ---: |
| Semântica | 21.748 | 128.219 |
| Correta determinística | 7.333 | 360.869 |
| Sem candidatos | 432 | 33.646 |
| Quarentena estrutural herdada | — | 12.904 |
| Total | 29.513 | 535.638 |

A auditoria leu a projeção congelada de treino e reconstituiu independentemente a identidade e a rota de cada evento a partir dos tokens, do grafo e da associação A1. Os 1.815 estudantes pertencem à partição de treino Policy B. As partes temporais de origem do provedor foram preservadas como proveniência. A auditoria verificou os hashes do split, da tabela autorizada, dos ledgers, da taxonomia e dos demais insumos protegidos. A projeção de tokens reproduziu o SHA-256 lógico `6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938`.

As 18 verificações passaram. Incluem vínculo exato evento–estudante–padrão–subject, integridade SQLite, chaves e view, unicidade, multiplicidade, status terminal, correspondência à evidência dos ledgers, contrato de posições de evidência e metadados originais. As saídas semânticas válidas são 256 do piloto e 5.373 de cada tranche I–IV. Não houve discrepância de população nem defeito bloqueante ou importante de integridade. O passivo de formatação é uma ocorrência menor documentada. [Invariantes e fingerprints](../data/reports/c064_g68_invariants.json) · [Reconciliação da população](../data/reports/c064_g68_population.json)

A serialização canônica recalculada em leitura produziu `114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc`, o mesmo valor do manifesto e das duas execuções G6.7. O banco materializado foi preservado. Os testes com fixtures da G6.7 cobrem execução idempotente, interrupção, recuperação e proteção de fontes reservadas.

## Políticas, missingness e dependência

Foram verificadas **1.635.321** observações brutas e **1.302.828** primárias (79,67%). Dos desfechos primários, **1.191.423** são acertos (91,45%) e **111.405** são erros (8,55%). Há 967.027 acertos otimistas e 224.396 acertos semânticos sob ABSTAIN. A atribuição otimista vem de máscaras integralmente zero em eventos estruturalmente válidos e conserva o julgamento semântico ausente. Os estados ambíguos e não observados permanecem sem y no primário. S0 permanece descritivo.

As **332.493** exposições sem outcome se dividem em 267.471 exclusões NP5, 9.453 ambiguidades e 55.569 registros não observados fora de NP5. Antes da máscara, os 141.001 estados `UNOBSERVED` incluem 85.432 registros NP5. Outros 182.039 registros NP5 preservam o y operacional determinístico pré-máscara. Os 33.646 eventos sem candidatos e os 12.904 em quarentena têm status explícito e zero observações. A quarentena foi mais frequente no primeiro quintil da ordem relativa de replay (4,65% dos eventos, contra 1,54% a 2,05% nos outros quintis). O relatório fornece contagens e denominadores por erro original e quintil, por subject e concentração por estudante.

A alternativa existente que combina ABSTAIN_PARTIAL com a mesma política otimista e a máscara NP5 tem 967.027 acertos, 111.405 erros e 65,95% de cobertura. A remoção da máscara na combinação ABSTAIN + otimista acrescentaria 182.039 acertos operacionais e levaria a cobertura a 90,80%. A comparação conservadora anterior é restrita a 50 padrões corretos adjudicados por IA. Naquele recorte de 160 linhas, 127 tinham acerto sob a referência conservadora e 160 sob a projeção otimista sem máscara. Esses números de amostra foram recuperados do relatório anterior, enquanto os totais populacionais foram recalculados diretamente do SQLite. [Sensibilidade e denominadores](../data/reports/c064_g68_sensitivity.json)

O total de candidatos por evento varia de 0 a 10. Entre os 485.038 eventos com algum desfecho primário, a fração de erro muda de 8,55% com peso uniforme por observação para 8,99% com peso total unitário por evento. A comparação é descritiva. As observações irmãs permanecem agrupadas por evento e estudante. A mediana é 752 observações brutas por estudante (P25 570, P75 1.065). [Suporte longitudinal e concentração](../data/reports/c064_g68_longitudinal.json)

## Temporalidade e isolamento

O replay mantém a ordem Policy B e a ordem de origem. Foram preservados 394.147 indicadores de empate com o evento precedente e 522.842 tempos de resposta. Faltam 12.796 tempos. O tipo de sessão está disponível, com zero identificadores de sessão na população. As decisões sobre empates, fronteiras de lição e sessões para R, tempos ausentes e exposições sem y continuam para C1/C2. A referência e a atribuição são evidência pós-resposta separada dos campos temporais. A auditoria verifica os pré-requisitos de reconstrução causal.

As consultas usaram o banco local e a projeção já autorizada de treino. Nenhuma fonte de outcomes reservados foi aberta. O guard demonstra controle no nível da aplicação e os dados produzidos reconciliam exatamente com a lista autorizada. O mecanismo não equivale a isolamento do sistema de arquivos ou do processo. STAPLE entra no pacote G7 apenas como disponibilidade agregada de anotações A2 por subject.

## Insumos para G7

Os relatórios cobrem os 38 subjects congelados. Entre os 27 candidatos preliminares, quatro subjects NP5 ficaram sem ambas as classes primárias. Nove subjects fora da lista preliminar apresentaram ambas as classes. `relative_clauses` tem 2 acertos, 2 erros e 2 estudantes com erros. `reflexive_constructions` tem 3.532 acertos, 11 erros, 8 padrões com erro e 5 estudantes com erros. A tabela de 10, 20, 30, 50 e 100 separa padrões, eventos, estudantes com erro e estudantes com outcomes primários em pelo menos dois dias observados. Nenhum desses números fixa elegibilidade. P usa parâmetros globais compartilhados. [Suporte dos 38 subjects](../data/reports/c064_g68_subject_support.json) · [Pacote de decisão G7](../data/reports/c064_g68_g7_decision.json)

## QA, reprodução e próximos passos

Passaram 1.822 testes pytest, Ruff lint, mypy strict e `uv lock --check`. O relatório de QA registra os códigos de saída e o FAIL global de formatação com exceção. O ZIP sanitizado contém apenas código, protocolos, testes sintéticos e agregados enumerados. A validação confere inventário, CRC, hashes internos e valores exatos de identificadores em campos de texto, além de marcadores de credenciais. [Resultados de QA](../data/reports/c064_g68_quality_gates.json) · [Manifesto de fechamento](../data/manifests/c064_g68_closure_manifest.json)

```powershell
uv run python scripts/g6_g68_format.py
uv run python scripts/g6_g68_integrity.py
uv run python scripts/g6_g68_statistics.py
uv run python scripts/g6_g68_close.py gates
uv run python scripts/g6_g68_close.py close
```

A próxima decisão é G7, com revisão da escassez de erros, da concentração e da disponibilidade separada de SLAM e STAPLE. O regime experimental e a pendência do provedor continuam aplicáveis ao uso dos outputs Haiku em treinamento. A auditoria não fez chamadas de inferência, transmissão de registros ou ajuste de modelos.

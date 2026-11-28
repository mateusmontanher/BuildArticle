# G6.7 — Materialização de observações por estudante, evento e subject

**G6.7 está PARTIAL.** O dataset local experimental foi materializado integralmente. A verificação de formatação do repositório continua com 124 arquivos preexistentes fora do escopo. A revisão v1 e seus artefatos estão disponíveis para a auditoria G6.8.

## Decisão e fontes congeladas

A política executada é a seção 21.9.1 da [especificação C0.6.4](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48). Ela autoriza a projeção otimista determinística para candidatos de eventos estruturalmente válidos e integralmente corretos, atualizando a regra anterior da seção 21.9. A [especificação canônica](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e) conserva a distinção entre o histórico supervisionado offline e o alvo pedagógico de uma tentativa online. A anotação da página canônica que ainda descreve G6 como não iniciada antecede o fechamento técnico da G6.6.

A base é o commit `2516a5eb6f23794ca2c1171bcf902f765519610f`. O fingerprint lógico do manifesto de fechamento é `59be616566ef487ac1e66469d26c41f9bb5fe7f9b986929444de5f5de2d4bbb6`. Os 23 fingerprints físicos fechados conferem, incluindo índice, padrões, rotas, status terminal, ledgers e quatro protocolos. O ZIP de fechamento passou CRC e SHA-256 `6372e6cd9b7c9f6d229c2ba755a34004d1194cabd412ed67a51b5f160ada6d02`. O [manifesto v1](../data/manifests/c064_g67_manifest.json) registra também a taxonomia v2.1, anotações A1, o mapa do piloto, metadados G1, partição B, projeção de tokens, autorizações e configuração G6.7.

A autorização do pesquisador para esta execução complementa as autorizações G6.6, revalidadas contra fingerprints dos protocolos. O processamento fica sob `RESTRICTED_LOCAL_EXPERIMENTAL`. A materialização só lê artefatos locais e serve à auditoria. A restrição sobre desenvolvimento de serviços concorrentes nos termos da Anthropic foi considerada para esse escopo. O uso a jusante dos outputs Haiku em treinamento permanece pendente, assim como as condições registradas nos protocolos originais. Não houve chamada de inferência, transmissão de registros ou gasto incremental. [Termos de uso da Anthropic, §§3–4](https://www.anthropic.com/legal/consumer-terms)

## Arquitetura

O SQLite v1 restrito está em `data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3`. A tabela `events` contém o inventário de reconciliação de todos os eventos. A tabela `observations` contém vínculos únicos evento × subject, com FKs compostas para a identidade do evento e a evidência do padrão. A view `subject_observations` reúne os campos de evento, anotação, evidência, supervisão e proveniência. A normalização evita repetir textos de evidência e anotações em todos os eventos. O hash da referência usa a sequência ordenada das superfícies dos tokens do provedor. O identificador canônico do exercício vem da projeção G1.

A construção verifica os hashes antes de ler os artefatos congelados, revalida os outputs com o contrato G6 e refaz o fingerprint do padrão de cada evento autorizado com a associação A1 original. A pertinência à partição B e a identidade do evento, aluno, ordem e partição de origem são verificadas antes da decodificação do payload. A leitura de outcomes usa exclusivamente a projeção G6 de treino pelo guard existente. A pertença a treino é definida pela partição do projeto. A partição original do provedor é mantida como proveniência. O banco STAPLE permanece separado. Os dados têm origem no Duolingo SLAM 2018 e mantêm a atribuição e a finalidade acadêmica não comercial registradas para CC BY-NC 4.0.

## Reconciliação da população e supervisão

| Rota | Padrões | Eventos | Observações brutas | Primárias |
| --- | ---: | ---: | ---: | ---: |
| Semântica | 21.748 | 128.219 | 486.255 | 335.801 |
| Correta determinística | 7.333 | 360.869 | 1.149.066 | 967.027 |
| Sem candidatos | 432 | 33.646 | 0 | 0 |
| Quarentena estrutural herdada | — | 12.904 | 0 | 0 |
| Total | 29.513 | 535.638 | 1.635.321 | 1.302.828 |

Os 535.638 eventos pertencem a 1.815 estudantes. A rota semântica inclui 256 saídas do piloto e 5.373 em cada tranche I–IV. O piloto conserva o alias `haiku` e a versão de prompt gravados no ledger. Nos tranches, o identificador confirmado no fechamento é `claude-haiku-5-5`. O censo preserva os motivos de quarentena estrutural, com 11.205 referências a posição de cabeça inexistente, 1.594 ciclos com cabeça no próprio token e 105 eventos com ambas as categorias de defeito. Eventos sem candidatos têm status explícito e zero observações.

| Projeção | y=0 | y=1 | Sem y no denominador |
| --- | ---: | ---: | ---: |
| ABSTAIN sem máscara, rota semântica | 224.396 | 111.405 | 150.454 |
| ABSTAIN com NP5, rota semântica | 224.396 | 111.405 | 150.454 |
| ABSTAIN_PARTIAL, rota semântica, antes ou depois da máscara | 0 | 111.405 | 374.850 |
| Otimista sem máscara, rota determinística | 1.149.066 | 0 | 0 |
| Otimista com NP5, rota determinística | 967.027 | 0 | 182.039 |
| Primária combinada | 1.191.423 | 111.405 | 332.493 |

Entre os registros primários, 91,45% são corretos e 8,55% errôneos. As três contagens esperadas do fechamento foram reproduzidas com delta zero. As 332.493 observações sem outcome primário continuam como exposições. Na rota semântica, 9.453 são `AMBIGUOUS` e 141.001 são `UNOBSERVED`. As exclusões NP5 somam 267.471, sendo 85.432 semânticas (já sem y) e 182.039 determinísticas. Restam 65.022 exposições sem y fora de NP5. A [reconciliação agregada](../data/reports/c064_g67_aggregate.json) discrimina os denominadores.

Os cinco IDs NP5 foram lidos do protocolo congelado e comparados aos priors `NOT_PRESERVED`. Registros, anotações, exposições, evidências e projeções pré-máscara foram preservados. A projeção determinística mantém o julgamento semântico nulo e registra o y operacional em campo próprio. Priors e posições dos detectores locais permanecem metadados descritivos de correspondência. S0 não participa dos outcomes.

## Suporte e integridade temporal

O [relatório por subject](../data/reports/c064_g67_subject_support.json) registra padrões, eventos, estudantes, outcomes por origem e projeção, estados, cobertura, histogramas por estudante, concentração e limitações interlínguas. `relative_clauses` conserva 4 observações de 3 padrões e 4 estudantes, com 2 erros e 2 acertos primários. `reflexive_constructions` conserva 4.993 observações de 418 padrões e 1.700 estudantes, com 11 erros e 3.532 acertos primários. Os limiares e a elegibilidade definitiva pertencem à G7.

O evento retém a coordenada de dias original, dias como valor numérico, empates, ordem de origem, ordem de replay Policy B, tipo de sessão e tempo de resposta quando disponível. O corpus forneceu tipo de sessão, mas não um identificador de sessão para esta população. Todas as observações irmãs compartilham o mesmo evento e estudante. A reconstrução causal deve calcular o estado pré-evento antes de incorporar o grupo inteiro. Resultados da projeção e evidência da referência são informação pós-resposta.

## Execução e QA

```powershell
uv run python scripts/g6_g67.py materialize
uv run python scripts/g6_g67.py audit
uv run python scripts/g6_g67_bundle.py
```

A escrita ocorre em banco de staging no mesmo volume, com verificação de chaves e publicação atômica sem sobrescrever uma revisão existente. Reexecuções constroem um banco temporário inteiro e comparam o fingerprint lógico canônico com o da revisão publicada. O fingerprint abrange metadados de proveniência, anotações, padrões, eventos e observações ordenados. O ZIP sanitizado contém somente código, testes sintéticos, configuração, relatório, manifestos, agregados e hashes internos. Os registros locais são restritos e permanecem fora do Git.

A execução inicial levou 250,22 s, com cerca de 798 MiB de pico de memória residente observada e 935.211.008 bytes de SQLite. A segunda execução integral levou 193,22 s e verificou o mesmo fingerprint, preservando o banco publicado. O fingerprint lógico foi `114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc`.

A QA independente consulta SQLite e os ledgers em modo somente leitura, sem importar o materializador ou as funções de projeção. O [relatório de QA](../data/reports/c064_g67_independent_reconciliation.json) documenta 12 verificações aprovadas de cobertura, identidade, evidência, projeções e cardinalidade. O pytest passou com 1.817 testes, incluindo 11 casos G6.7. Ruff lint, formatação dos arquivos G6.7, mypy strict em 522 arquivos e `uv lock --check` passaram. O comando global `ruff format --check .` apontou 124 arquivos preexistentes.

As observações irmãs são estatisticamente correlacionadas. A projeção otimista é supervisão fraca e a concordância dos classificadores não estabelece correção humana. Avaliação da hipótese, compatibilidade com a atualização online de alvo único, ponderação, sessões de aprendizado e tratamento de exposições sem outcome pertencem às etapas posteriores. A G6.8 dispõe da revisão v1, inventário, suporte e reproduções locais para a auditoria.

# G7 — Verificação independente da proposta

A QA calcula as seis métricas por subject diretamente nas tabelas congeladas `events`, `observations` e `pattern_subjects`, sem importar as funções de cálculo dos três agentes. A leitura do SQLite é imutável e local. Antes de ler a camada de observações, a QA confere cada evento contra a população Policy B de treino e valida o split pelo hash do manifesto. O verificador usa o algoritmo de serialização congelado da G6 para conferir o fingerprint lógico e o esquema SQLite, sem reproduzir a atribuição.

## Verificações

- 38 IDs, 27 candidatos preliminares (22 compartilhados, cinco exclusivamente SLAM), nove `BANK_ONLY` e dois com suporte insuficiente. A taxonomia inclui 32 IDs com as duas classes primárias.
- 1.635.321 pares subject × evento, com 1.302.828 pares primários (1.191.423 acertos e 111.405 erros). Zero pares duplicados, violações de chave estrangeira ou ocorrências NP5 em supervisão primária.
- Reconciliação por ID das seis métricas, dos cinco limiares em ambos os cenários, das contagens por classe e das listas de inclusão. Totais por rota, estudantes, eventos e padrões distintos estão no relatório JSON da QA direta.
- Reconciliação dos cinco eixos e dos 38 totais A2 com a baseline. As máscaras são conjuntos exaustivos de incluídos e excluídos por eixo. A de treino exige a máscara independente de observabilidade do dataset. Nenhum registro foi removido.
- O crosswalk, a taxonomia, o split, o store source-only, os relatórios G6.8 e a cadeia de manifests foram verificados pelos fingerprints publicados para esses insumos. Os quatro hashes físicos A1/A2 e a reconciliação com a anotação vigente constam na análise de banco.
- A QA de fronteira cobre suporte zero, ausência de classe, exatamente k, k−1, concentração extrema e limites estritos das flags, BANK_ONLY, SLAM-only, NP5, `attributive_adjective` e 24/25 chaves de banco.
- Nenhuma leitura de outcomes de validation/test ou Population B. Os acessos às fontes de resultados se limitaram à projeção materializada do treino. A leitura A1/A2 foi exclusivamente source-only. Nenhuma classificação ou inferência de dados foi solicitada.

## Reprodutibilidade e gates

Os três agentes reproduziram suas matrizes com bytes idênticos. A integração gera os mesmos hashes para a matriz conjunta, o manifesto e as cinco máscaras com os mesmos insumos. O ZIP usa inventário com SHA-256 por membro e metadados de arquivo determinísticos. O pacote contém tabelas agregadas, IDs de subjects e documentação.

| Verificação | Resultado |
| --- | --- |
| `pytest` | 1.832 testes aprovados, incluindo os 10 casos G7 |
| `ruff check .` | Aprovado |
| `python -m mypy --strict` | Aprovado em 533 arquivos |
| `uv lock --check` | Aprovado |
| `ruff format --check .` | 124 diagnósticos, exatamente os mesmos autorizados na exceção G6.8. Nenhuma violação nova |
| `git diff --check` | Aprovado. Nenhum arquivo preexistente versionado foi alterado |

Para reproduzir, execute os três scripts de análise (`scripts/g7_support.py`, `scripts/g7_concentration.py` e `scripts/g7_bank.py`), depois `scripts/g7_independent_qa.py` e `scripts/g7_proposal.py`. A baseline canônica é o insumo compartilhado congelado para esta proposta.

[QA direta em JSON](../data/reports/c064_g7_independent_source_qa.json) · [Exceção herdada](../data/reports/c064_g68_format_exception.json)

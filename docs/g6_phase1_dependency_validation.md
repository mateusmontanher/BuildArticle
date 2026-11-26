# G6 — integridade das dependências

A [especificação oficial SLAM](https://sharedtask.duolingo.com/2018) associa o head aos dois dígitos finais do ID do token; 0 denota raiz. O provedor declara uso de SyntaxNet e reconhece a possibilidade de erros de parsing. A release local 4.0 informa correção anterior de alinhamento de pontuação, sem garantir integridade perfeita.

A auditoria usa um mapa explícito posição do ID → posição interna, sem presumir equivalência. Em todos os 535.638 eventos projetados, as posições são únicas, ordenadas e consecutivas; não há heads ausentes/não inteiros nem divergências entre rótulo de raiz e head 0. Foram identificados 12.904 eventos inválidos: 11.205 apenas com head apontando para posição ausente, 1.594 apenas com ciclo de autoapontamento e 105 com ambos. No total, 11.310 eventos têm head ausente e 1.699 têm autoapontamento/ciclo; os conjuntos se sobrepõem. A auditoria anterior subcontava 105 ciclos por encerrar a análise após detectar head fora do intervalo.

Os 12.904 eventos incluem 3.918 com erro e 8.986 integralmente corretos; 5.021 são reverse_tap e 7.883 reverse_translate. Não se identificou defeito de indexação ou campo de dependência ausente na projeção. Um head inexistente ou autoapontamento é um defeito estrutural observado no registro, mas sua causa precisa (parser, preparação pelo provedor, ou outra) não é inferível a partir dos dados disponíveis. Nenhuma reparação inequívoca foi demonstrada: manter os eventos e masks para análises agregadas e abster-se/quarentenar a extração de grafos nesses casos.

Relatório agregado: `data/reports/c064_g6_graph_audit.json`; código: `src/buildarticle/data/c064/g6/graph_audit.py`. A validação não prova correção linguística de árvores que passam nas verificações estruturais.

A reconciliação independente `scripts/g6_graph_source_reconcile.py` releu os arquivos do provedor pelo leitor autorizado e comparou ID, head e relação de cada token com a projeção restrita: 535.638 eventos e 1.699.654 tokens, zero divergências de identidade ou grafo. Isso exclui diferenças introduzidas na materialização desses campos; não identifica a causa no pipeline original do provedor.

Após conversão explícita dos IDs e nova quarentena, o inventário permaneceu com 522.734 eventos utilizáveis, 29.513 padrões, 22.079 padrões com erros e 112.901 reutilizações potenciais entre os 134.980 eventos com erro utilizáveis. Os números permanecem condicionados ao contrato de alinhamento e ao input de classificação, ainda não aprovados.

# G6.3 — estrutura candidata de amostragem

Este documento prepara o piloto, sem definir seu tamanho, modelo, custo ou autorização de envio.
Não há chamadas externas nesta fase. A unidade é o padrão semântico exato e versionado, após
auditar seu contrato e excluir ou marcar estruturas em quarentena. Eventos e estudantes não são
fundidos; a multiplicidade de eventos é conservada em uma camada local restrita.

Antes do piloto, congelar população elegível, identidade do padrão, semente aleatória, proporção
entre desenvolvimento e auditoria, estratificação probabilística, tamanhos por estrato e critérios
de aceitação. A função `g6.pilot.sample` exige esses parâmetros e divide os padrões por hash antes
de qualquer seleção. Os conjuntos de desenvolvimento e auditoria não compartilham padrões. A
seleção probabilística é sem reposição em cada estrato; com uma semente pré-registrada gerada
uniformemente, a inclusão condicional ao conjunto é `n/N`. Guardar população e seleção para
ponderação e incerteza. A semente, os tamanhos, os pesos e a fração não são escolhidos aqui.

Separadamente, preparar estratos dirigidos para padrões single-label e multilabel; múltiplos
tokens incorretos; interações de dependência; dificuldades de alinhamento entre idiomas; subjects
raros; alta multiplicidade; ambiguidade lexical ou ortográfica; ausência de labels e evidência
insuficiente. Um padrão pode integrar mais de um estrato dirigido e também a amostra
probabilística; registrar cada vínculo e não atribuir probabilidade de inclusão ao componente
dirigido. Manter a identidade de estrato probabilístico mutuamente exclusiva. Usar o componente
probabilístico para inferência representativa; apresentar diagnósticos dirigidos separadamente.

Os manifests com IDs de padrões e multiplicidades são restritos e não entram no bundle público.
Relatórios agregados podem incluir contagens por estrato sem conteúdo de referência, máscaras ou
identificadores de alunos. Antes de qualquer processamento externo, solicitar autorização própria
para referências e máscaras, estabelecer condições dos provedores e retenção, limites de custo,
critério de interrupção e revisão independente. Definir critérios de avaliação e separar decisões
de política antes do piloto; o método de reconciliação estatística e a seleção de política
permanecem para avaliação posterior.

## População candidata materializada (agregada)

`g6.population` aplica este desenho à projeção autorizada: 22.079 padrões de erro utilizáveis (134.980 eventos) em 18 estratos probabilísticos mutuamente exclusivos (formato × labels 0/1/2+ × tokens incorretos 1/2/3+) e 9 estratos dirigidos sobrepostos; tradução/alinhamento, ambiguidade lexical/ortográfica e evidência insuficiente são declarados não deriváveis localmente. Limiares de raridade e alta multiplicidade são propostos, não aprovados. Apenas contagens e o fingerprint da população (`1842ab89…`) são publicados em `data/reports/c064_g6_pilot_population_aggregate.json`; a lista de padrões permanece em memória/restrita. Nenhuma semente, fração, tamanho ou amostra foi fixado.

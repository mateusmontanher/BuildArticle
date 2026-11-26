# G6.3 — pacote de prontidão e decisões pendentes

**Estado: NÃO AUTORIZADO e ainda não demonstrado tecnicamente pronto.** A infraestrutura local de G6 prepara amostragem e contratos; não há adaptador externo validado, amostra congelada, revisão cega implementada ou autorização para enviar referências e máscaras. Nenhuma chamada de classificação foi executada.

## População e esforço

Na convenção de head confirmada e na identidade provisória atual, há 134.980 eventos com erro estruturalmente utilizáveis e 22.079 padrões distintos com erro. Uma chamada sem cache por evento representaria 134.980 inferências, e o agrupamento exato permitiria até 112.901 reutilizações nesse universo. Trata-se de teto hipotético de chamadas únicas nesse subconjunto caso cada padrão precise de uma inferência; não é o tamanho de piloto, custo previsto ou decisão de roteamento. Ficam fora desse número 3.918 eventos com erro em quarentena e 396.740 eventos corretos, que exigem análise própria de avaliabilidade. Não há indicação de que todas as categorias source-only sejam avaliáveis na referência inglesa. A população final pode mudar após validação da identidade e do alinhamento.

A proposta de amostragem em `docs/g6_phase1_pilot_sampling.md` separa desenvolvimento e auditoria por padrão, usa componente probabilístico com pesos e componente dirigido explicitamente identificado. Os estratos dirigidos incluem um e vários subjects, múltiplos erros, dependências, tradução, raridade, alta multiplicidade, ambiguidade ortográfica/lexical, ausência de labels e evidência insuficiente. Definir e registrar previamente semente, universo, fração e tamanho; nenhum tamanho ou estimativa monetária é escolhido nesta fase. A carga efetiva depende dos tamanhos aprovados, repetições, modelos, falhas e revisões humanas.

## Condições anteriores a qualquer piloto

A resposta incorreta efetivamente produzida pelo estudante não está disponível; a
referência correta mais próxima é selecionada depois da submissão. Não existe no
corpus um alinhamento verificado entre os tokens do enunciado espanhol e os da
referência inglesa. Os labels source-only indicam presença no enunciado, sem provar
que o mesmo fenômeno é avaliável na referência ou que causou o erro.

São candidatos locais ao planejamento os padrões de treino com referência, máscara
binária e estrutura íntegra, incluindo casos dirigidos de ausência de labels ou
insuficiência de evidência para avaliar abstenção. A inclusão no piloto não significa
que o erro seja atribuível. Grafos em quarentena não podem alimentar extração de
dependências como se fossem válidos; erros sem evidência suficiente, fenômenos
interlínguas não alinhados, fora da taxonomia e falhas técnicas exigem abstenção ou
tratamento diagnóstico explícito, nunca acerto automático.

1. Autorização específica do pesquisador para envio externo das referências pós-resposta e máscaras de erro; aprovações source-only e a leitura local de treino não autorizam esse envio.
2. Confirmar identidade e disponibilidade dos modelos, provedores, região, licença, retenção/reuso, minimização, processamento de dados, limites de requisições e custo, além de um teto financeiro e critérios de parada. O orçamento incremental atual permanece US$ 0. Não enviar identificadores de aluno, datas ou históricos.
3. Fechar e validar o schema efetivo e o alinhamento fonte→referência; registrar critérios para evidência insuficiente, erro fora da taxonomia, possível defeito de anotação e falha técnica. Referência é selecionada após a resposta e não prova o erro produzido pelo aluno nem serve como feature pré-resposta.
4. Congelar amostras distintas e metodologia de avaliação antes da inferência. Propor revisão linguística independente e cega à origem da saída; concordância entre modelos não é acurácia. Quando houver referência humana apropriada, estimar erros frente a ela.
5. Obter aprovação prévia para critérios de aceitação: validade de IDs e referências a tokens, integridade estrutural, cobertura e abstenção, conjuntos atribuídos e sua estabilidade, ambiguidade, erros não atribuíveis e fora da taxonomia, estratos raros e custo/falhas. Os limiares ainda não estão definidos nem aprovados.

## Decisões posteriores

G6.4 deve avaliar validade semântica, vieses e comparação das cinco políticas e do auxílio estatístico, sem tratar desempenho de token como validação de subject. A seleção da política, a eventual agregação token→subject e imputação experimental não foram congeladas. G6.5 deve estimar o volume real, tokens, custos, falhas e limites após o piloto, e solicitar decisão para qualquer escala. G6.6–G6.8, G7 e treinamento permanecem fora da autorização atual.

## Atualização de encerramento da Fase I

Volumes por cenário (sem custo monetário, que depende de tokens e preço medidos no piloto): R0 134.980 chamadas sem cache; R1 22.079 com cache exato; R2 21.748 restringindo a padrões com labels (331 sem label vão para abstenção/diagnóstico); R3 21.744 restringindo a candidatos preliminares — apenas sensibilidade, não recomendado. 387.754 eventos corretos utilizáveis (7.434 padrões) não exigem classificador de erro, mas exigem regra validada de avaliabilidade. A infraestrutura técnica local da Fase I está completa; continuam pendentes exclusivamente as decisões do pesquisador listadas acima (autorização de envio, provedor/condições, amostra e semente, limiares de aceite, orçamento e teto).

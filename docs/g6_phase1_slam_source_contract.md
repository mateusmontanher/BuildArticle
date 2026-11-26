# G6 Phase I — contrato SLAM e limites da evidência

Este documento não contém frases, estudantes, máscaras ou respostas individuais. Ele descreve
fontes públicas e o código local; não substitui a auditoria quantitativa de estruturas.

## Evidência de origem

O artigo do fornecedor, [Settles et al. (2018), seções 2.3–2.4](https://aclanthology.org/W18-0506/),
informa que a resposta do estudante é alinhada à referência correta mais próxima entre respostas
aceitáveis. A seleção usa distância de edição; os rótulos das posições da referência são 0 para
correspondência correta e 1 para erro. A resposta efetiva do estudante não foi incluída no corpus
da tarefa. Assim, nem a palavra errada nem o tipo de erro são recuperáveis apenas do rótulo binário.
O artigo informa que capitalização, pontuação e acentos são ignorados no pareamento de tokens.

A escolha da referência depende da resposta observada. Sua forma e suas anotações são evidência
pós-resposta; não são automaticamente uma entrada disponível antes da resposta, uma intenção
pedagógica conhecida ou prova da causa gramatical. Inserções, omissões, ortografia e outras
divergências não devem ser distinguidas sem evidência adicional.

O fornecedor descreve as colunas de POS, morfologia, relação e cabeça como features do conjunto
Universal Dependencies, produzidas pelo Google SyntaxNet sobre a referência alinhada. O POS é uma
representação universal de estilo UD, não uma garantia de conformidade com a versão atual do
inventário UPOS; a coluna morfológica pode conter `fPOS`, distinta da coluna POS. Preservar os
valores originais sem supor que toda a morfologia é verificável ou correta. A especificação local
do parser conserva essas cinco colunas, sem lema ou análise da produção do aluno.

O [changelog do corpus](../datasets/CHANGELOG.md) documenta que a release 4.0 adicionou o
enunciado mostrado ao estudante nos formatos `reverse_translate` e `reverse_tap` e corrigiu um
erro anterior de alinhamento de pontuação com o parser UD. Isso não garante integridade perfeita
em todos os grafos da release atual. Os documentos descrevem árvores de referência e não uma
correspondência token a token entre enunciado espanhol e referência inglesa. Não transferir
propriedades gramaticais entre traduções sem evidência verificável.

## Mapeamento e pontos ainda abertos

O [parser local](../src/buildarticle/data/slam/parser.py) documenta IDs de token de 12 caracteres,
com prefixo de sessão/exercício e posição sequencial, e colunas de rótulo inline no treino do
provedor ou em arquivo `.key` nos demais arquivos. O [contrato G1](../src/buildarticle/data/c064/g1/contract.py)
registra `en_es`, enunciado em espanhol e referência em inglês. O formato do fornecedor usa cabeça
0 para raiz e referências de posições iniciadas em 1; a conversão para posições internas iniciadas
em 0 ainda requer auditoria independente contra os dados autorizados, incluindo estruturas
inválidas, raízes múltiplas, ciclos e dependências não resolvidas. Não corrigir grafos ambíguos.

O inventário G6 atual é **provisório**: conserva o campo morfológico bruto como evidência e põe
grafos inválidos em quarentena. A presença de um subject no enunciado não comprova que a
construção exista ou seja avaliável na referência; nem a correção de um token identifica o domínio
de um subject. A etapa de classificação futura deve permitir abstenção, erro fora da taxonomia e
possível defeito de anotação, mantendo a observação de exposição separada do outcome inferido.

# C0 — Auditoria de identidade

## Evidência disponível

SLAM fornece por bloco o ID nativo da ocorrência, o formato e a sequência anotada de palavras de referência. Os formatos `reverse_translate` e `reverse_tap` trazem também `# prompt:`. As colunas com etiquetas de erro e os arquivos de chaves sustentam o alvo M1. Elas não são texto da resposta do aluno nem evidência da identidade. `listen` disponibiliza tokens de referência sem áudio ou enunciado equivalente. O lote local não oferece distrações do word bank, a interface original ou o objetivo curricular da atividade. Por isso, o C0 considera escuta insuficiente e usa os pares observados de enunciado/referência como candidatos de tradução.

SLAM teve zero IDs nativos repetidos nas três trilhas do release local. Isso permite a ligação por ocorrência à versão M1 local. O contrato deixa espaço para divergência de conteúdo sob um mesmo ID em outro extrato ou partição. STAPLE usa um ID para o enunciado, e lista várias alternativas e pesos sob esse ID. Conferimos que os registros blind realmente repetem enunciados gold nos cinco pares. A estabilidade medida é restrita ao material disponível. Alterar o conjunto de traduções pode mudar o SHA-256 mesmo que o identificador de enunciado permaneça igual. O STAPLE não fornece tentativas individuais, erros ou estudantes.

## Falsos merges

- Uma assinatura M1 de exercício de seleção em inglês na trilha `en_es` (`8db48dcd…`) cobre três enunciados em espanhol. Dois deles usam saudações associadas a períodos diferentes do dia, embora a referência seja igual. O C0 preserva os hashes `10daadf9…` e `ef734906…`. Usar só tokens ou o enunciado predominante apagaria essa informação.
- Um par observado de tradução de uma expressão sobre uma fruta tem os mesmos textos e aparece em `reverse_tap` e `reverse_translate`. São distintos no C0 (`0d542976…` e `e9790792…`). Modalidade, direção e tipo da referência também impedem equiparar automaticamente SLAM a STAPLE.
- Um exercício inglês sobre relação familiar (`9502103b…`) aparece com duas assinaturas UD M1, mas o enunciado, a modalidade e os tokens são iguais. O hash C0 reúne o conteúdo observado. Pode haver diferenças de instrução, distratores, foco curricular ou pontuação omitida da referência que o corpus não permite testar. A equivalência semântica e a possibilidade de compartilhar um subject permanecem condicionadas ao protocolo e à validação futura.

## Falsos splits

- Diferenças documentais de NFC, espaçamento horizontal, ordem de alternativas e alternativas repetidas produzem a mesma representação. O teste com acento decomposto verifica esse comportamento byte a byte.
- Capitalização, pontuação, negação, contrações, segmentação, modalidade e conjuntos de traduções distintos continuam a separar itens. Isso pode dividir paráfrases pedagógicas válidas. O C0 prefere preservar essas distinções a apagar evidência. Na instância real acima, as duas saudações poderiam compartilhar um subject amplo, mas preservam identidades distintas.
- Nenhum grupo STAPLE observado reutilizou o mesmo enunciado normalizado e direção com conjuntos distintos de alternativas. O caso continua protegido pelos testes sintéticos. Os 5.000 vínculos blind são evidência real de reúso entre arquivos, com preservação da referência gold.
- Encontramos zero conflitos de identidade sob um mesmo ID no escopo analisado. Um teste sintético injeta conteúdo divergente e verifica que ambos os vínculos ficam em quarentena, enquanto ocorrências independentes sobrevivem.

Os exemplos com texto e payload completo ficam no artefato local `data/processed/m1_1_c0/evidence-review-local.json`. A auditoria examina fidelidade à evidência, fontes de erro e fronteiras da identidade. Identidades iguais atestam igualdade do payload observado. Taxonomia comum, qualidade de subjects, mudança de domínio e desempenho dos modelos exigem avaliação própria.

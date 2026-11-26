# G6.2 — contrato de atribuição experimental

O atribuidor recebe contexto de referência, máscara ordenada, candidatos do enunciado,
evidência de alinhamento e versão de protocolo. Ele não recebe identidade ou histórico
do estudante. Os candidatos linguísticos completos precedem qualquer filtro de
elegibilidade. A referência escolhida após a resposta é evidência pós-resposta;
ausência da produção do aluno impede identificar univocamente a causa do erro.

Cada resultado distingue evidência direta e relacional por posição, avaliabilidade,
interpretações concorrentes, evidência insuficiente, erro fora da taxonomia, erro não
atribuível, possível defeito de anotação e falha operacional. A validação rejeita
IDs não candidatos, posições inválidas e conclusões semânticas em falhas técnicas.
A vizinhança determinística inclui o token com erro, governador, dependentes e irmãos;
ela não transfere o estado do token a seus vizinhos. Grafos inválidos são rejeitados.

Os estados fracos são ERROR_SUPPORTED, CORRECT_SUPPORTED, AMBIGUOUS e UNOBSERVED.
Presença no enunciado registra exposição, não prova avaliação nem acerto. No módulo
`aggregation`, cada evento e subject tem no máximo um estado agregado, mas preserva
todas as ocorrências, interpretações, evidências e proveniência. A precedência de erro
é apenas candidata: erro sustentado prevalece; sem erro, ambiguidade prevalece sobre
acerto sustentado. A falha técnica bloqueia agregação e nunca vira observação.

As projeções O_FULL, O_EVAL, ABSTAIN, PESSIMISTIC e ABSTAIN_PARTIAL permanecem
análises de sensibilidade experimentais. A última produz somente erros sustentados
em eventos com erro; em eventos integralmente corretos produz apenas acertos
sustentados para subjects avaliáveis. Nenhuma política está aprovada para produção.

A interface de reconciliação local preserva separadamente o resultado semântico e
probabilidades históricas com contagens, representação, normalização e proveniência
temporal. Uma estimativa opcional exige método explícito, não altera a evidência nem
produz observação final automaticamente. Nenhuma fórmula token→subject foi aprovada;
avaliar validade, cobertura, calibração e vieses no G6.4 antes de propor uma regra.
Resultado semântico reutilizável permanece independente do histórico individual.

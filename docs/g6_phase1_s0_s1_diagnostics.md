# G6.1-S — diagnóstico comparativo complementar

O replay usa 1.699.654 observações pareadas de 1.815 estudantes, Unicode NFC sem alteração de caixa, prior Beta(1,1) comum e snapshot atômico por aluno e dia. A leitura da projeção é condicionada ao fingerprint de conteúdo `6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938`. O grupo de POS é descritivo: categorias são identificadas no conjunto de treino inteiro, mas não entram no histórico causal além do POS da própria chave S1. O empate por dia é mais conservador do que a ordem original G1.

| Métrica | S0 | S1 |
|---|---:|---:|
| Brier micro | 0,158951 | 0,160806 |
| Log loss micro | 0,480860 | 0,484963 |
| Brier macro por aluno | 0,163797 | 0,165556 |
| Log loss macro por aluno | 0,493002 | 0,496884 |
| Cold start | 40,803% | 42,336% |
| n ≥ 1 | 59,197% | 57,664% |
| n ≥ 3 | 40,703% | 39,630% |
| n ≥ 5 | 33,147% | 32,332% |
| n ≥ 10 | 23,640% | 23,044% |
| n ≥ 20 | 15,146% | 14,767% |
| suporte médio / mediana | 9,87 / 1 | 9,58 / 1 |
| chaves aluno-token | 612.694 | 642.941 |
| mediana de chaves por aluno | 300 | 314 |

Entre 2.151 formas distintas, 343 têm mais de uma categoria POS observada. Essas formas representam 618.163 observações: Brier S0 0,160936 e S1 0,166037; log loss 0,488538 e 0,499820. Nas 156.752 observações em que as probabilidades diferem, Brier é 0,085549 versus 0,105667. Não há vantagem média de S1 nesse grupo descritivo. A especificidade acrescenta 30.247 chaves aluno-token (4,94%).

Calibração por decil está no JSON agregado. No intervalo [0,5, 0,6), a correção observada é 85,15% para S0 e 85,22% para S1, enquanto as probabilidades médias são aproximadamente 0,5005 e 0,5004; esse intervalo é dominado pelo prior de início a frio, portanto a subestimação não demonstra por si só defeito no prior escolhido. Suportes e escores por faixa estão no JSON.

Bootstrap pareado por aluno (1.000 réplicas, seed 6201), diferença S1−S0: IC 95% Brier [0,00179785; 0,00191095]; log loss [0,00397218; 0,00425189]. `scripts/g6_independent_bootstrap.py`, com replay separado e reamostragem dos alunos, reproduziu os extremos exatamente; a verificação compartilha o mesmo desenho e não substitui avaliação humana independente.

Custo em uma execução local Windows: 64,08 s incluindo leitura, verificação e cálculos, 26.524 observações/s, pico de working set do processo 840.339.456 bytes (inclui memória de outros objetos do processo), e arquivo restrito 507.678.720 bytes. Não é benchmark isolado de cada braço. Nenhuma chamada paga. O tempo depende de hardware e carga.

Recomenda-se **S0 como candidato** à avaliação G6.4: S1 apresenta pior Brier e log loss global e no grupo de múltiplos POS, menor cobertura e maior fragmentação. Ambos permanecem preservados. A avaliação mede correção histórica condicional à referência selecionada após a resposta, não prova deploy pré-resposta nem valida atribuição de subjects. Arquivo completo: `data/reports/c064_g6_comparison_complete_diagnostics.json`.

A comparação pareada por estudante também favoreceu S0: 93,55% dos estudantes tiveram Brier médio menor com S0, 6,28% com S1 e 0,17% empataram; para log loss, respectivamente 91,96%, 7,88% e 0,17%. A mediana da diferença individual S1−S0 foi 0,001816 em Brier e 0,004142 em log loss. Os quantis completos estão no JSON, sem resultados individuais. Na execução atualizada, o processo levou 64,15 s, com pico de working set de 839.925.760 bytes e 26.495 tokens/s; essas medidas continuam incluindo validação e ambos os braços.

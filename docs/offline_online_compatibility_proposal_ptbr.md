# Compatibilidade offline multilabel × online alvo único — proposta para decisão do pesquisador

**Status: PROPOSTA, não aprovada.** O C0.6.4 §21.11 exige formalizar esta compatibilidade antes do treino científico. Nenhuma equação de P, Q ou SGD foi alterada. Nenhum treino científico foi feito.

## O problema

- **Offline (SLAM, G6).** Um exercício gera várias observações correlacionadas por subject na camada G6.7 (`EventSubjectRecord`). Pela política ABSTAIN, só `ERROR_SUPPORTED` vira y = 1 e só `CORRECT_SUPPORTED` vira y = 0. Os demais estados ficam mascarados.
  - O y de cada subject é um rótulo **atribuído** por IA, não ouro.
  - Um único evento pode atualizar vários subjects.
- **Online (plataforma, spec §4).** Cada tentativa tem exatamente um `target_content`.
  - O y é a correção binária do exercício inteiro, creditada ao alvo.
  - Apenas o histórico do alvo é atualizado.
  - Há um passo SGD por lição, com uma observação por tentativa.

Diferenças:

1. **Estimando.** Offline, P_{u,c,t} estima "probabilidade de erro atribuído ao subject c no próximo evento que expõe c". Online, o y é um proxy no nível do exercício.
2. **Histórico de features.** Offline, α/T/V/R de vários subjects mudam no mesmo evento. Online, muda só o alvo.
3. **Dependência.** Observações irmãs de um evento não são independentes.

## Opções

| Opção | O que muda | Vantagem | Risco |
| --- | --- | --- | --- |
| **A (recomendada para o benchmark)** | Benchmark científico 100% offline, com o mesmo estimando atribuído para P, Transformer e LLM. A plataforma mantém o contrato online da spec, sem alteração, e é declarada demonstração, não evidência. | Mesmo alvo, mesmos snapshots e mesmos estudantes nos três braços (spec §7). Nenhuma equação muda. | Assimetria treino×produção documentada como limitação. Os pesos-base offline aprendem um estimando diferente do proxy online. |
| B | Aplicar na plataforma uma atribuição equivalente. Os word banks dão correção por token, permitindo atribuição determinística por subject. | Aproxima treino e produção. | Exige validar a regra de atribuição no domínio STAPLE. Altera o fluxo online, o que exige nova decisão. |
| C | Treinar offline só com eventos de um único subject observado. | Compatível com alvo único. | Seleção forte: 71,8% dos eventos SLAM são multilabel. Viés por formato e por comprimento. |

## Relação com a sequência canônica

Esta decisão precede o treino (C0.6.4 §21.11) e orienta a materialização G6.7 e a reconstrução cronológica das features α/E\*/T/V/R. Protótipos de modelos, harness e plataforma feitos durante o protocolo acelerado foram arquivados (branches `archive/accelerated-*`) e não são entregáveis canônicos; nada nesta proposta depende deles.

## Decisão pedida

Aprovar A, B ou C, ou outra opção, e confirmar duas regras:

1. o primário é a ponderação uniforme por linha subject, com 1/k como sensibilidade;
2. `lesson_ref` corresponde à sessão SLAM.

Até a decisão, os modelos só treinam com fixtures sintéticas.

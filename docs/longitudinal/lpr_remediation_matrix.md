# LP-R — matriz inicial de remediação

Fonte: `consulting_review_ptbr.md`. Todos os itens estão abertos; código ou testes isolados não constituem resolução. Evidência final, verificação independente e limitações devem ser preenchidas em LP-R5.

| ID | Severidade | Evidência e causa original | Frente e remediação proposta | Verificação necessária | Estado / limitação |
|---|---|---|---|---|---|
| H1 | HIGH | Empates de Qwen desfeitos por ID; 335/388 pares empatados | R2: crédito 0,5 e preservar escores | Reproduzir associações e fixtures independentes | Aberto; primitivas V2 não integradas |
| H2 | HIGH | C4 não operacionalizado no freeze e rotulado pré-declarado posteriormente | R1/R5: definir gap, suporte e limiares antes do freeze | Auditoria temporal do manifesto | Aberto; limiares pendentes |
| H3 | HIGH | Ausência de baselines prequenciais na comparação | R2: nula, prevalência, frequência e alpha | Prefixos e fórmulas verificados independentemente | Aberto; primitivas não integradas |
| H4 | HIGH | Agenda e dinâmica não demonstraram contraste de retenção | R1: diagnósticos e agenda exógena | Múltiplas seeds e suporte por gap, subject e prática | Aberto; sem evidência de contraste V2 |
| H5 | HIGH | Qwen quase constante apesar do sinal no smoke | R3: experimento pré-definido e seleção informativa | Diversidade, sensibilidade, ordem e custo | Aberto; sem experimento externo |
| M1 | MEDIUM | Tentativas do simulador ausentes | R4: ledger de tentativas completo | Reconciliar chamadas, falhas e retries | Aberto |
| M2 | MEDIUM | LL sensível a clipping e mudança de domínio | R2: métricas e ressalvas explícitas | Recalcular com clipping congelado e estratificações | Aberto |
| M3 | MEDIUM | Simulador fora das faixas pretendidas | R1: diagnosticar prevalência e dinâmica | Suporte e plausibilidade por perfil | Aberto |
| M4 | MEDIUM | Decomposição da tarefa difere entre modelos | R3: documentar e testar representações | Paridade e sensibilidade a serialização | Aberto |
| M5 | MEDIUM | AUC mistura posições entre dias | R2: concordância como primária, AUC secundária definida | Verificação dos universos e empates | Aberto |
| L1 | LOW | Premissas divergentes de custo de P | R4: fonte única e custo medido/estimado | Reconciliação independente | Aberto |
| L2 | LOW | Status contraditórios no freeze | R5: estados inequívocos no V2 | Auditoria de manifesto | Aberto |
| L3 | LOW | Duração simulada reflete estado latente | R1: documentar e avaliar risco de vazamento | Inspeção e análise de sensibilidade | Aberto |
| L4 | LOW | Identidade do simulador autodeclarada | R4: evidência de provedor e chamadas | Verificar registros disponíveis | Aberto |
| L5 | LOW | Comandos de reprodução sobrescrevem run | R5: saída separada e hashes antes/depois | Executar reprodução em cópia | Aberto |

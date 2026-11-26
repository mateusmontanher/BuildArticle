# G6.0 — dicionário e linhagem v1

O leitor autorizado vincula cada evento e estudante à tabela Policy B antes de decodificar os rótulos binários. A origem é SLAM en_es release 20190204; provenance do split do provedor permanece metadado, não autorização. Os arquivos de origem são mistos e seus bytes são percorridos sequencialmente. O guard é de aplicação, não de sistema operacional.

| Campo | Origem e interpretação |
| --- | --- |
| ID de evento e estudante | Derivados dos identificadores observados do provedor; vinculados à tabela Policy B e armazenados apenas localmente. |
| ID e ordem do token | Observados no arquivo; os dois dígitos finais fornecem posição do token. Ordem e unicidade foram verificadas. |
| Forma da referência | Observada; integra a resposta correta mais próxima da submissão, escolhida após a resposta. |
| POS, morfologia, relação e head | Observados na análise automática da referência pelo provedor; POS de estilo UD, morfologia preservada em bruto. Head 0 é raiz; outros heads apontam para posição do ID. |
| Rótulo binário | Observado inline ou em key segundo partição do provedor; 0 corresponde a acerto e 1 a divergência na referência alinhada. Somente alunos e eventos de treino do projeto são decodificados. |
| Formato, sessão, dias | Observados no cabeçalho do provedor. A ordem de replay deriva da seleção G1/Policy B; empates por aluno e dia são agrupados para o replay estatístico conservador. |
| Enunciado | Observado no campo prompt da release 4.0; espanhol para o recorte. A referência é inglesa e não há alinhamento automático de propriedades gramaticais. |
| Lema e resposta efetiva do aluno | Não disponíveis no contrato do corpus utilizado. A máscara não identifica a palavra incorreta nem a causa do erro. |

Linhagem: arquivos originais + tabela congelada de membership → leitor filtrado → projeção restrita de treino → auditoria, identidade de padrões e replay local → relatórios agregados sanitizados. A projeção mantém IDs, formatos e outcomes locais; nenhum deles é enviado ao classificador externo. A identidade semântica é separada de ID de aluno e ranking histórico. A referência selecionada após resposta é somente evidência pós-resposta, não feature pré-resposta ou intenção pedagógica.

Consulte `g6_phase1_dependency_validation.md` para anomalias de grafos, `g6_phase1_slam_source_contract.md` para fonte e limitações e `g6_phase1_attribution_contract.md` para assessabilidade e abstenção. Ausência de mapeamento entre línguas permanece evidência ausente, não autorização para transferir fenômenos ou presumir acerto.

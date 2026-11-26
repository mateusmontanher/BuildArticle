# G6 Phase I — QA independente

O protocolo e fingerprints G5.2-R foram verificados em leitura de metadados. Testes sentinela demonstram filtragem anterior à decodificação no caminho do leitor, incluindo partições mistas, identidades divergentes e falhas transacionais; isso não prova isolamento contra código que contorne o guard.

Um verificador independente de padrões reconstrói payloads e máscaras, compara igualdade por hash, multiplicidades e totais; verifica a identidade implementada, não equivalência semântica interlínguas. A reconciliação autorizada com fonte conferiu IDs e grafos da projeção. Um replay separado reproduziu Brier, log loss e cold start micro; outro reproduziu o bootstrap com mesmo desenho e seed. Esses resultados não validam julgamentos linguísticos ou rótulos de referência humanos.

Falhas registradas: auditoria original ignorou ciclos quando coexistiam heads ausentes (corrigida); execução inicial de comparação fora do guard de aplicação para projeção de treino autorizada foi interrompida; BOM em Python fez pytest falhar e foi removido. A fonte não fornece resposta efetiva nem mapeamento linguístico confiável, e a evidência de alinhamento do payload atual é ausente. Isso limita assessabilidade e generalização do cache.

Pendências incluem comprovar integralmente todos os estratos e requisitos originais, revisar pacote e scan, e executar gates após as últimas mudanças. Não promover política ou G6.3. Detalhes técnicos e resultados estão nos documentos de grafo, estatística, acesso e checkpoint.

## Complemento de encerramento (2026-11-26)

As pendências acima foram fechadas por verificadores que não importam os módulos verificados: `scripts/g6_independent_closure_check.py` (estratos de evento por todas as dimensões, contagens núcleo, população de padrões, estratos probabilísticos/dirigidos, limiares propostos, fingerprint da população, roteamento, quantis por aluno, extração de vizinhanças; 21/21 PASS) e `scripts/g6_independent_replay_full_check.py` (macro Brier/log loss, acurácia, cobertura n≥1/3/5/10/20, quantis e média de suporte, faixas de suporte, chaves armazenadas, frações pareadas por aluno; 19/19 PASS). Ambos conferem o fingerprint `6ed4f9b2…` da projeção. Os mesmos limites se aplicam: igualdade computacional não valida julgamentos linguísticos.

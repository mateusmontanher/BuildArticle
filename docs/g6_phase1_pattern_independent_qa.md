# G6 — verificação independente de padrões

A reconstrução independente em `scripts/g6_independent_pattern_check.py` não importa o inventário, a implementação da identidade ou o validador de grafos. Ela reconstrói posições e cabeças, máscara binária, payload canônico e agrupamento por igualdade, verifica colisão SHA-256 por igualdade do payload e soma das multiplicidades.

A reconstrução independente e o inventário principal coincidiram em 535.638 eventos, 1.699.654 tokens, 12.904 eventos em quarentena, 522.734 eventos utilizáveis, 29.513 padrões únicos, 22.079 padrões com erros e 112.901 reutilizações potenciais de eventos com erro. O SHA-256 da serialização ordenada dos pares (hash do payload, multiplicidade) foi `daf80f01a7109e5cf2188b3416cad407e8e94bedcf3396121d3bdb8d28e52653` em ambas as implementações. Não há payloads ou hashes individuais neste relatório.

A igualdade dos grupos valida a implementação da identidade provisória, não confirma que o alinhamento entre idiomas seja inequívoco, nem constitui classificação ou validação semântica.

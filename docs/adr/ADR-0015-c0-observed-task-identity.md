# ADR-0015 — Identidade de tarefa pela evidência observada no C0

**Status:** adotado para o C0 em 22/11/2026. Identidade `item-v1`, normalização `normalizer-v1`.

O M1 agrupa formatos e tokens anotados para construir seu catálogo de itens. O M1.1 precisa de uma unidade de reutilização de classificações pedagógicas. O corpus local demonstra que enunciados diferentes podem ter os mesmos tokens de referência na mesma modalidade.

## Decisão

Usar modalidade, idiomas em direção explícita, enunciado observado e referência disponível. A referência de SLAM é uma sequência de palavras. A de STAPLE é um conjunto de traduções. Preservar ambas com tipos diferentes. Um enunciado ausente gera exclusão explícita de cache. Uma divergência de conteúdo sob o mesmo ID em seu escopo gera quarentena. Usar SHA-256 de JSON canônico e persistir o payload. Versionar separadamente identidade, normalização, taxonomia e protocolo. O mapa de ocorrência preserva a ligação aos eventos M1.

## Alternativas consideradas

- Reaproveitar `item_key` de M1. A chave serve para reproduzir o catálogo M1, mas perde variantes de enunciado e pode separar anotações UD divergentes com palavras idênticas.
- Usar só enunciado ou só tokens. Isso mistura modalidades e direções, perde a distinção entre enunciado e referência e pode equiparar tarefas de escuta, seleção e tradução.
- Usar ID nativo como identidade linguística. No SLAM local os IDs marcam ocorrências, o que descarta quase todo o reaproveitamento. Em STAPLE o ID do enunciado sozinho não caracteriza o conjunto de traduções.
- Reconstruir escuta usando apenas a transcrição tokenizada. A fonte permite descrever o material, mas deixa indisponível a evidência de áudio e contexto. A alternativa fica excluída da fila C0.

## Consequências

O contrato mede cobertura e preserva cada tentativa. A equivalência é restrita à evidência disponível. O compartilhamento de subjects ainda depende de protocolo e validação pedagógica. A decisão do Notion de 22/11/2026 substitui a proposta de provedor de M1 para usos futuros. O C0 mantém o orçamento fixo em zero, e preserva os artefatos históricos e o split do estudo. [Especificação M1.1](https://app.notion.com/p/4205ccb50fb881a2b2eadc1ea75cfdd5) · [Auditoria](../../data/reports/m1_1_c0_identity_audit.md)

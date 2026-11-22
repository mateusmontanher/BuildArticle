# M1.1 C0 — Identidade e cache local

A unidade de classificação é o item linguístico. A unidade de observação do SLAM continua sendo a tentativa. O mapa guarda uma linha por ocorrência, com o ID de tentativa M1 como chave de ligação. O esquema do cache permite selecionar uma versão de taxonomia e protocolo sem alterar as tabelas M1. Os resultados UD anteriores são evidência histórica de M1. O C0 inicia seu cache pedagógico vazio.

## Execução

Na raiz do projeto, com o ambiente M1 disponível:

```powershell
uv run python -m buildarticle.data c0-build
uv run python scripts/audit_c0.py
```

`--sources`, `--data` e `--output` aceitam caminhos alternativos. O diretório padrão de saída é `data/processed/m1_1_c0`, ignorado pelo Git. Ele contém `identity-v1.sqlite3` (manifestos relacionais `canonical_items` e `source_item_map`, cache e auditoria), `metrics-v1.json` e `dry-run-v1.json`. A amostra local contém texto do corpus. O SQLite registra horário de criação. A expectativa de determinismo é igualdade dos payloads, hashes, vínculos e JSONs, com o mesmo cache e as mesmas versões. Uma mudança de corpus exige outro diretório de saída. Uma mudança de taxonomia ou protocolo mantém o mesmo corpus e cria chaves de classificação distintas.

O lote dry-run usa um identificador provisório de taxonomia e inclui somente os campos de identidade linguística e as versões. O plano é uma leitura do cache. Campos de evento e resultado ficam no mapa local para reconciliação e auditoria agregada. A execução C0 tem orçamento fixo de US$ 0 e roda sem dependência de um provedor. O comando aceita `--pricing` com um JSON contendo `provider`, `model`, `price_per_million_input_tokens`, `currency`, `source`, `verified_at` e `assumption_status`. Os preços são insumos de simulação.

## Contrato de identidade

- SLAM usa as palavras de referência por ordem, a modalidade e o enunciado efetivamente registrado na ocorrência. As trilhas SLAM são `idioma_aprendido_idioma_de_apoio`. Os campos UD (POS, morfologia, dependência) documentam a análise do material e ficam fora da identidade. O texto predominante do item M1 também fica de fora. Para escuta, as palavras são evidência parcial da transcrição e o enunciado de áudio é ausente. O mapa persiste a evidência parcial sem criar uma identidade classificável.
- STAPLE usa o texto-fonte inglês e o conjunto observado de traduções aceitas na língua de destino. As linhas de alternativas e seus pesos compõem um bloco de referência. Uma variante de pesos ou ordem pode pertencer ao mesmo item, enquanto uma mudança no conjunto de textos gera outra identidade. Um registro blind reaproveita um bloco gold quando trilha, partição, ID e enunciado bruto coincidem. Predições de baseline ficam fora da evidência.
- Unicode NFC, UTF-8, JSON ordenado e compacto. Convertem-se CRLF/CR em LF, espaços/tabs horizontais consecutivos em um espaço e remove-se whitespace periférico. Quebras internas, segmentação de tokens, capitalização, pontuação, acentos e flexões são preservados. Ausência (`null`) e vazio são representações distintas. Só o conjunto de traduções é ordenado e deduplicado.
- A chave de ocorrência inclui dataset, trilha, partição, caminho, SHA-256 do arquivo e linha inicial. O ID nativo é atributo indexado. Evidência divergente para um mesmo ID no mesmo escopo origina mapeamentos ambíguos. Uma mesma representação pode ser elegível por outro vínculo inequívoco. O hash da evidência incompleta serve à auditoria local, com `item_hash` nulo no mapa.
- A classificação depende de uma taxonomia pedagógica congelada. “Classificável” no C0 significa que há enunciado e referência observados, com modalidade conhecida. Contexto visual, distratores, instruções exatas e objetivo curricular podem estar ausentes. A revisão do protocolo pode restringir os itens elegíveis.

## Cache

`label_cache.py` verifica o payload persistido no lookup e mantém uma chave única sobre item, taxonomia e protocolo. A inserção de pendências é idempotente. A reserva é um UPDATE condicional de pending para running. A transição e sua auditoria pertencem à mesma transação. A conclusão local exige o proprietário da reserva, proveniência e tags do catálogo fornecido. Só resultados classificados e aprovados, com rótulos e proveniência, são reutilizáveis. Um resultado falho com `error_code=uncertain_billing` permanece terminal na mesma chave. Uma reserva abandonada permanece running para reconciliação explícita. A revisão de versões preserva resultados predecessores e registra o vínculo de supersessão. O planejador não cria reservas.

## Precedência e rastreabilidade

A decisão M1.1 de 22/11/2026, também incorporada à especificação canônica §§2 e 11.2, torna Jev o classificador de subjects principal **proposto**. O roadmap M1, SC-12 e a configuração antiga documentam o plano anterior de Jev como fallback. O código do experimento M1 e sua configuração histórica continuam disponíveis para reprodução. O protocolo C0 adota a decisão nova apenas como previsão de integração futura. A configuração de C0 não promove a taxonomia UD de 33 categorias. Seguem vigentes o split congelado, o alvo observado e a distinção entre `all_tags`, `offline_training_subject` e `target_content` da ADR-0003.

Fontes [M1.1 §§1–8](https://app.notion.com/p/4205ccb50fb881a2b2eadc1ea75cfdd5), [roadmap M1/M1.1](https://app.notion.com/p/41e5ccb50fb8817e9eb1e3ce631d4a0b) e [especificação científica §§2, 11.2, 14.3–14.4](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e).

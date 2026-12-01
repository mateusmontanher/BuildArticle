# FSE-0.3 — Preflight público das rotas (sem chamadas de API)

Data da leitura: 2026-11-30. Método: leitura de páginas públicas (sem login, sem chave, sem envio de dados
do projeto). Citações abaixo foram extraídas por ferramenta de resumo; a redação exata deve ser conferida
no navegador antes de citação formal. Nada aqui é uma chamada paga.

## Jev (TypeSafe), `jev-1.14.0`

| Fato | Valor | Estado | Fonte |
|---|---|---|---|
| Endpoint | `POST https://api.typesafe.ai/v1/systemone` | VERIFICADO | docs.typesafe.ai/models |
| Modelo | `jev-1.14.0`, disponível desde 14/10/2026 | VERIFICADO | docs.typesafe.ai/models |
| Contexto | 64k por requisição; 32k por pergunta (requisição = estado mais todas as perguntas) | VERIFICADO | docs.typesafe.ai/models |
| Contexto longo | Cabeçalho `TypeSafe-Danger-Zone-Long-Context: true` dá 262k tokens; preço e termos desse modo **não verificados** | VERIFICADO (existência) | docs.typesafe.ai/models |
| Tamanho máximo do corpo em bytes | Não publicado | NÃO PUBLICADO | api.typesafe.ai/openapi.json |
| Limites de taxa | Não publicados (console exige login) | NÃO PUBLICADO | console.typesafe.ai/rate-limits |
| Preço de entrada | US$ 42 por bilhão de tokens (US$ 0,042 por milhão) | VERIFICADO | docs.typesafe.ai/models |
| Preço de saída | Gratuito ("currently free of charge") | VERIFICADO | docs.typesafe.ai/models |
| Treinamento | "não é treinado com requisições ou respostas de clientes" | VERIFICADO | docs.typesafe.ai/models; docs.typesafe.ai/legal.md |
| Retenção para conta não corporativa | Período não publicado | NÃO PUBLICADO | — |
| Retenção zero (ZDR) | Oferecida a clientes corporativos, por formulário de suporte | VERIFICADO | docs.typesafe.ai/legal.md |

Consequência de projeto: o histórico completo de 200 lições pode ultrapassar 64k por requisição. Isso exige
janela causal comum (política de contexto, D-14) ou o modo de contexto longo, cujo preço não é conhecido.

## DeepSeek V4.1 Flash 1017 via OpenRouter (provedor DeepInfra, fp8)

| Fato | Valor | Estado | Fonte |
|---|---|---|---|
| Identificador | `deepseek/deepseek-v4.1-flash-1017`; tag `deepinfra/fp8`, quantização fp8 | VERIFICADO | openrouter.ai/api/v1/models/deepseek/deepseek-v4.1-flash-1017/endpoints |
| Contexto | 1.048.576 tokens, somando entrada e saída | VERIFICADO | endpoints acima; blog da DeepInfra |
| Preço de entrada | US$ 0,098 por milhão (endpoint fp8) | VERIFICADO | openrouter.ai/deepseek/deepseek-v4.1-flash-1017 |
| Preço de saída | US$ 0,294 por milhão | VERIFICADO | idem |
| Natureza do preço | Promoção de 51% sem data de término publicada; preço de lista US$ 0,20 e US$ 0,60 em 17/11/2026 | VERIFICADO | idem; blog |
| Lista ZDR | Presente, com `safety_retention: false` | VERIFICADO | openrouter.ai/api/v1/endpoints/zdr |
| Definição de ZDR | Sem armazenamento rotineiro de prompts e respostas após o processamento; exceção CSAM | VERIFICADO | openrouter.ai/docs/features/zdr |
| `data_collection: deny` | "usar somente provedores que não coletam dados do usuário" | VERIFICADO | openrouter.ai/docs/features/provider-routing |
| Raciocínio | `reasoning_effort` aceito; lista de valores afirmada pela DeepInfra (inclui `none`) | VERIFICADO com ressalva | openrouter.ai/deepseek/deepseek-v4.1-flash-1017 |
| **Conflito de retenção** | Blog da DeepInfra afirma política de retenção zero; a página de privacidade da DeepInfra não tem essa afirmação e diz que as informações são armazenadas em seus servidores | **CONFLITO** | deepinfra.com/blog; deepinfra.com/privacy |

Pendência de governança (D-09): decidir se a base de retenção é a lista ZDR do OpenRouter ou se a afirmação
da DeepInfra precisa de confirmação escrita antes de qualquer chamada.

## Haiku 5.5 (informativo; o simulador usa subscrição, não API)

- Janela de contexto 1 milhão de tokens; saída máxima síncrona 128k; lançado em 07/10/2026.
- Preço por milhão de tokens: entrada US$ 0,10 (até 100k tokens de prompt) e US$ 0,50 (acima); saída US$ 0,50
  (até 100k) e US$ 2,50 (acima). Fontes: platform.claude.com/docs/en/models/haiku-5-5/overview;
  platform.claude.com/docs/en/about-claude/pricing. VERIFICADO.

## Itens não resolvidos

1. Limites de taxa do Jev e período de retenção para conta não corporativa: não públicos.
2. Unidade da linha "64k por requisição / 32k por pergunta": a página não diz "tokens" explicitamente; a
   unidade foi inferida da menção a 262k tokens.
3. DPA e política de privacidade da TypeSafe (typesafe.ai/legal/...): não abertos.
4. Um site de terceiros indica que `jev-latest` mudou em 10/11/2026; a página oficial diz 14/10/2026. Não usado.
5. Conflito de retenção da DeepInfra (acima).
6. A lista de ZDR do OpenRouter prevê atualização de triagem CSAM "planejada" para 27/10/2026; o status não foi verificado.
7. O slug base `deepseek/deepseek-v4.1-flash` (sem `-1017`) tem outros preços; não é a rota solicitada.

## Implicações para o orçamento e a política de contexto (ver docs/fse/DECISION_LOG.md)

- Preço do Jev por requisição: 42 nano-USD por token de entrada; uma requisição de 32k tokens custa cerca de
  US$ 0,0013 e de 64k custa cerca de US$ 0,0027 (somente entrada).
- Preço do DeepSeek: 0,098 por milhão de entrada; a rota tem folga de contexto (1M), sem necessidade de janela
  por limite técnico.
- Como o Jev tem limite de 64k, a comparação principal precisa de uma janela causal comum (D-14) se o histórico
  integral não couber. A escolha da janela depende da projeção de contexto (B2), e fica registrada no freeze.

## Medição dos corpos construídos pelo B1 (sem chamada de API)

Acrescentado pelo B1 (implementação das requisições). Não altera os fatos públicos acima.

Os construtores de requisição (`src/buildarticle/fse/adapters/requests.py`) medem cada corpo em bytes e
recusam, sem truncar, quando a estimativa passa de um limite. Estimativa de tokens: bytes × 0,4 (regra de
pré-voo herdada do Jev congelado, `jev_adapter.py:172-173`). Medição por corpo em
`D:\BuildArticle_FSE\b1\body_measurements.json` (SHA-256 `4179277813f5e87a9239f75939ee70db233becff559306b54d797e20d21fb533`).
Detalhes e limiares em `docs/fse/execution_reports/B1_body_measurements.md`. Histórico sintético com a estrutura
do payload `fse-history-calendar-v1-legend` (8 desfechos por lição, 21 assuntos reais, glossário real).

| Lições completas | Jev: corpo (bytes) | Jev: estado + 1 pergunta (bytes) | Jev: tokens estimados por pergunta | Aceito pela regra |
|---|---|---|---|---|
| 50 | 76.703 | 51.988 | 20.796 (limite 32.000) | sim |
| 100 | 120.563 | 95.848 | 38.340 | não |
| 150 | 164.806 | 140.091 | 56.037 | não |
| 200 | 209.155 | 184.440 | 73.776 | não |

- O limite por pergunta (estado mais uma pergunta, 32k) vence antes do limite por requisição (64k). Limiares
  em lições completas, daily e irregular quase iguais: com 0,4 byte→token, o histórico integral cabe até 81
  lições pelo limite por pergunta (144 pelo limite por requisição); com 0,25 (valor observado no Jev congelado),
  até 136 lições (200 pelo limite por requisição); com 1,0 (limite superior por byte), até 27.
- Com 150 e 200 lições, o limite por pergunta é ultrapassado para qualquer razão acima de cerca de 0,17 token por
  byte. Com 0,25, 200 lições ainda dão cerca de 46.110 tokens estimados por pergunta. A divisão em lotes por
  assunto (PER_SUBJECT) não ajuda, porque o estado se repete em cada pergunta.
- DeepSeek: 200 lições dão 185.348 bytes de prompt, estimativa de 74.140 tokens contra 1.048.576 (entrada e saída
  somadas). Não há necessidade de janela nessa rota.
- Essas são estimativas, não medições de tokenizador. Nenhuma chamada foi feita. A janela causal é decisão do
  D-17, com esta medição como entrada. Trajetórias reais (FSE1) devem ser medidas de novo, porque o tamanho do
  estado cresce com o número de lições e o histórico sintético pode diferir em cerca de 10%.
- Divergências a resolver pelo integrador: o Jev congelado usa 65.536 e 32.768 (`jev_adapter.py:83-86`); o B1 usa
  64.000 e 32.000, o limite público mais estrito. A configuração DeepSeek deixou de ter `context_budget_tokens_configured`;
  o B1 lê o limite público de `public_facts.context_length_tokens`.

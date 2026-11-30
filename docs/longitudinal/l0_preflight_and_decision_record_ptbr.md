# L0 — Preflight e registro consolidado de decisões (piloto longitudinal de dois perfis)

Data: 2026-11-30 · Base: `f3c3976` (fechamento do teste experimental de P) · Contratos `lp-contracts-v1`.
Status: **PRELIMINAR — recomendações não são decisões aprovadas** até confirmação do pesquisador.

## 1. Repositório e recursos

- HEAD de partida `f3c397639d290a52d99205ebe626b34bd0f076ce` (main); branches arquivados `archive/accelerated-*` intocados; nenhum worktree adicional.
- Disco C: ~2,1 GB livres → **sem worktrees isolados** (cada um exigiria `.venv` própria com spaCy). Isolamento por fronteiras de módulo não sobrepostas (ver `workstreams.md`), commits por workstream feitos só pelo coordenador.
- Python 3.12.10, numpy 2.5.5, sem matplotlib (figuras em SVG/HTML próprios), uv 0.12.18, 12 CPUs lógicas. Bash quebrado nesta máquina (PowerShell).
- Credenciais presentes em `.env`: somente `JEV_API_KEY`. **Não há `OPENROUTER_API_KEY`** nem chave Anthropic. O simulador Haiku só é viável como subagente do Claude Code (assinatura, US$0 de API), como em G6.6.

## 2. P congelada (W3) — verificada

| Artefato | SHA-256 |
|---|---|
| `runs/p-m2m3-final-v1/model.json` | `9ed355c3…cd19` (= manifesto) |
| `configuration.json` | `50fe403c…9cd0` (= manifesto) |
| `model_manifest.json` | `908d6c1f…cef8` |

Commit de treino `e770027…` presente; m=10, h=1, C=0.1, X=[alpha,e_star,v,t]. Prior global held-out 110244/1291189 = 0,08538; fill V = 0,141909 (média train); fill T = 13,706 s (mediana train). Probabilidades do adapter bit-idênticas a `p_train.predict`. 31/31 checagens PASS (`runs/longitudinal-pilot-v1/p/verification.json`).

## 3. STAPLE (W1)

- Direção en→pt, tradução livre, 5.000 itens canônicos A2 (ids SHA-256 de G1), 0 faltantes, 0 em quarentena, 13 sem subject aplicável.
- Interseção P30 ∩ BANK_AVAILABLE ∩ DEMO_ELIGIBLE = **21 subjects** (P30 menos `noun_phrase.attributive_adjective`, excluído do vocabulário compartilhado). Menor cobertura: formulaic_expressions (92 itens). 4.981 itens elegíveis. Fingerprint do banco `28ab38f7…26c4`.
- Conjuntos de respostas aceitas: mediana 70 por item (10–748).
- Correção `lp-correction-v1`: NFC, aspas ASCII, casefold, espaços colapsados, pontuação terminal removida; match exato → CORRECT; vazio/meta-recusa/script não latino → NOT_ASSESSABLE; demais → INCORRECT. Autoverificação 19.924/19.924.

## 4. Provedores

| | Jev (W4) | Qwen (W5) | Simulador |
|---|---|---|---|
| Identificador | `jev-1.14.0` (último eco 27/11; alias `jev-latest`) | `qwen/qwen3.5-9b` (slug canônico `qwen/qwen3.5-9b-20260310`, HF `Qwen/Qwen3.5-9B`) — **confirmado no catálogo público OpenRouter** | Claude Haiku 5.5 (`claude-haiku-5-5`) como subagente `lp-student-simulator` |
| Endpoint | `POST https://api.typesafe.ai/v1/systemone` | OpenRouter chat completions; rota proposta `deepinfra/bf16`, sem fallback, ZDR | Claude Code (assinatura) |
| Contexto | 64k/requisição, 32k/pergunta (doc) | 262.144 | n/a |
| Saída estruturada | primitivas tipadas (Noul 0–1) | `json_schema` estrito (aplicação varia por provedor — não verificada) | JSON validado pelo harness |
| Preço | US$42 / bilhão tokens de entrada; saída grátis | deepinfra bf16 US$0,10/0,15 por Mtok (catálogo variou 0,081→0,085 em minutos) | US$0 API (assinatura; não é custo econômico zero) |
| Uso reportado | tokens in/out; sem valor monetário → custo **estimado** | tokens, reasoning, cached, `cost` → custo **observado** | sem tokens; só autodeclaração do modelo |
| Reprodutibilidade | sem seed/temperatura | seed só em alguns provedores; sem garantia bitwise | não determinístico; replay usa respostas congeladas |
| Processamento de dados | termos: sem treino; retenção "razoável"; opt-in "jaggedness" a confirmar | flags `data_collection:deny`, `zdr:true`; política da conta não verificada | assinatura Anthropic |

Semântica de Noul: "probabilidade de que a resposta seja sim", mas sem evidência de calibração para previsão; a própria documentação diz que Jev "não conta de forma confiável". **Recomendação: tratar Jev como ORDINAL** (somente métricas de ranking), sem converter em probabilidade.

## 5. Estimativa consolidada de custo (piloto 2 × 50 dias)

| Componente | Chamadas | Central | Pior caso (com contingência) | Teto proposto |
|---|---:|---:|---:|---:|
| Jev (Noul, 1 requisição/dia, 21 perguntas) | 100 | US$0,043 | US$0,174 | **US$0,25** |
| Qwen 3.5 9B | 100 (+retries) | US$0,115 | US$1,77 (×3) | **US$2,00** |
| Simulador Haiku (subagentes) | 100 lições (+retries) | US$0 API | US$0 API | US$0 API |
| Classificação STAPLE adicional | 0 | — | — | não necessária |
| **Total externo** | | **≈ US$0,16** | **≈ US$1,95** | **US$2,25** |

## 6. Decisões pendentes (recomendação do coordenador; NENHUMA aprovada)

| # | Decisão | Recomendação |
|---|---|---|
| D1 | Dois perfis | A (regular) e D (esquecimento elevado), parâmetros em `configs/longitudinal/profiles_v1.json` (PROPOSED_NOT_FROZEN) |
| D2 | Simulador e rota | Haiku 5.5 via subagente Claude Code (assinatura); geração desacoplada e selada antes de qualquer preditor |
| D3 | Quem decide a correção da resposta | `DESCRIPTOR`: Haiku produz a resposta a partir de descritor qualitativo de domínio; a correção por respostas aceitas decide y. Alternativa `INTENDED_OUTCOME` (código sorteia acerto/erro, Haiku só redige) é quase "outcome direto" e exige aprovação explícita |
| D4 | Referência ao Haiku | Fornecer 1 tradução de referência (maior peso), nunca o conjunto aceito |
| D5 | Primitiva Jev | Noul, uma pergunta por subject, uma requisição por dia, semântica ORDINAL |
| D6 | Modelo Qwen | `qwen/qwen3.5-9b`, deepinfra/bf16 sem fallback, temperatura 0, seed 1, reasoning desligado, máx. 2.048 tokens de saída, schema estrito, até 3 tentativas |
| D7 | Subjects por lição | 4 subjects distintos × 2 exercícios = 8; esquema pareado (mesma agenda nos dois perfis) |
| D8 | Subjects elegíveis | 21 (aprovar a máscara DEMO_ELIGIBLE apenas para este piloto simulado) |
| D9 | Serialização | `lp-history-compact-v1`, histórico completo sem truncamento, alias opaco do estudante, tags apenas elegíveis |
| D10 | Contexto | sem truncamento; orçamento 65.536 tokens (Qwen) e limites documentados (Jev); dia 50 ≈ 17k tokens Qwen, ≈ 15k Jev |
| D11 | Onboarding | nenhum; dia 1 com histórico vazio idêntico para todos |
| D12 | Trajetórias por perfil | 1 (descritivo) |
| D13 | Mapeamento P | y apenas no subject-alvo; co-tags elegíveis como exposição sem outcome (E*, T); NOT_ASSESSABLE atualiza E*/T apenas |
| D14 | Correção | `lp-correction-v1`; "não sei" conta como INCORRECT |
| D15 | Orçamento externo | Jev US$0,25; Qwen US$2,00; total US$2,25 |
| D16 | Autorização de processamento externo | necessária para Jev (TypeSafe), Qwen (OpenRouter/DeepInfra) e Haiku; manter BLK-1 RESEARCHER_AUTHORIZED / CONTRACTUAL_INTERPRETATION_UNCONFIRMED |
| D17 | Critérios quantitativos de aceitação | ver seção 7 |

## 7. Critérios quantitativos propostos para o piloto (a congelar no L3)

- C1 Integridade: 0 violações de acesso ao futuro; snapshot_id idêntico entre os 3 preditores em 100% dos 100 dias×trajetórias; 1 atualização de histórico por lição.
- C2 Completude: 50/50 dias por trajetória; ≥ 95% dos exercícios avaliáveis (y ≠ None).
- C3 Cobertura de predição: ≥ 95% de model-days com status OK por modelo; todas as falhas classificadas.
- C4 Simulador: respostas válidas no schema após ≤ 2 tentativas em ≥ 98% das lições; prevalência de erro de cada perfil entre 5% e 60%; diferença observável A vs D em pelo menos um padrão pré-declarado (erro após intervalos ≥ 4 dias maior em D).
- C5 Custos: teto respeitado; todos os registros de uso presentes.
- C6 Reprodutibilidade: recomputação independente das métricas a partir dos artefatos com diferença ≤ 1e-9.
- GO se C1–C6 forem atendidos e a revisão independente não tiver achados CRITICAL/HIGH abertos; REVISE se houver falhas corrigíveis; BLOCKED se a execução não for possível (por exemplo, sem autorização).

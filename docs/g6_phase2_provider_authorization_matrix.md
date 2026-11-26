# G6 Phase II — matriz de condições de processamento e autorização (preflight G6.3)

Leitura de páginas oficiais públicas em 2026-11-26 (lista de URLs ao final). Nada foi enviado a
nenhum provedor. Este documento não é parecer jurídico; registra o que as fontes dizem e o que
só o titular da conta pode confirmar. **Estado: nenhuma transmissão externa autorizada; orçamento
incremental US$ 0 até a aprovação do Gate A.**

## 1. Dados que seriam transmitidos (escopo mais sensível que o source-only)

Por padrão semântico exato (nunca por evento/aluno): tokens da referência inglesa com POS, tag
PTB do provedor, morfologia, relação e head; máscara binária de erro; posições incorretas;
vizinhanças de dependência; enunciado espanhol; definições congeladas dos subjects candidatos;
prior de correspondência e posições dos detectores locais. Excluídos por construção e por
verificação (`contract.assert_minimized`): IDs de aluno, `user`, `countries`, `days`, `time`,
`session`, `client`, histórico, S0/S1, multiplicidade, frequência, partição, dados de
validação/teste. **Remover IDs não garante anonimato**: referência + máscara é dado derivado de
resposta de aluno; o risco de reidentificação é baixo (IDs do SLAM já são anonimizados pelo
provedor do dataset e nada temporal é enviado), mas não é nulo nem foi formalmente avaliado.

## 2. Matriz

| Item | Haiku via Claude Code (assinatura, ferramenta Agent) | Haiku via API Anthropic (alternativa) | Jev (TypeSafe System One) |
| --- | --- | --- | --- |
| Termos aplicáveis | Consumer Terms (vig. 2025-10-08) se a conta for Free/Pro/Max; Commercial Terms se Team/Enterprise | Commercial Terms (chave de API) | Terms of Use (2026-09-19), AUP (2026-09-23), Privacy (2025-11-19); API regida pelo Master Customer Agreement (não lido) |
| Uso automatizado | Consumer Terms §3 veda acesso "through automated or non-human means… script" exceto via chave de API; AUP (vig. 2026-11-12) proíbe "services that route requests through consumer subscriptions". **Não verificado** se lotes de subagentes do próprio Claude Code numa conta de consumo são permitidos | Permitido (é o canal programático previsto) | AUP veda acesso "through unauthorized means (scraping/crawling)"; API é o canal previsto |
| Treino com os dados | Consumo: treina se "help improve Claude" ligado; comercial: não treina | Não treina (termos comerciais) | Privacy: "will not train or fine tune… on Input"; existe opt-in de "jaggedness" cujo padrão não é informado — confirmar desligado |
| Retenção | Consumo: 30 dias com opção desligada, 5 anos com ligada; comercial: 30 dias | 30 dias; ZDR disponível para contas qualificadas | "as long as reasonably necessary"; sem prazo para Input |
| Logs locais / telemetria | Transcrições locais em `~/.claude/projects/` por 30 dias (contêm o que o subagente leu); métricas sem prompts; `/feedback` retém 5 anos (não usar) | Logs do lado do cliente controlados pelo projeto | Não declarado |
| Exclusão / opt-out | Configuração de privacidade da conta; exclusão de sessão em nuvem | Contrato comercial / ZDR | Não declarado para Input |
| Subprocessadores / região | EUA ou fora do EEE (Privacy 2026-09-10); lista de subprocessadores não lida | idem | Hospedado nos EUA; provedores não nomeados |
| Identidade do modelo | Só alias `haiku` + autodeclaração do worker (sem versão verificada pelo harness) | Campo `model` da resposta: `claude-haiku-5-5` verificável | `jev-1.13.0` produção; `jev-1.14.0` em preview (código histórico do projeto usa 1.14.0); `jev-latest` móvel — **fixar versão explícita** |
| Preço | US$ 0 incremental; consome cota da assinatura (janelas de 5 h, HTTP 429) | US$ 0,10/MTok entrada, US$ 0,50/MTok saída (Batch −50%) | US$ 42 por bilhão de tokens de entrada; preço de saída e limites não publicados (histórico do projeto: saída gratuita) |
| Licença SLAM | CC BY-NC 4.0 — **VERIFICADA em 2026-11-24** (registro Dataverse DVN/8SWHNO via API + `LICENSE.md` local, G3.1-FC); nova leitura hoje falhou (Dataverse HTTP 202 vazio; página 2018 sem licença) | idem | idem |
| Atribuição | Settles, Brust, Gustafson, Hagiwara, Madnani (2018), *Second Language Acquisition Modeling*, BEA/NAACL-HLT; DOI 10.7910/DVN/8SWHNO; link CC BY-NC 4.0; indicar transformação | idem | idem |
| Conclusão do preflight | **BLOQUEADO até o pesquisador confirmar** (a) o tipo de conta (consumo vs comercial) e (b) que o uso em lote via subagentes é permitido nessa conta; a autorização da Scale (2026-11-24) registrou "Opção de dados DESLIGADA / comercial" de forma ambígua e foi anterior à AUP de 2026-11-12 relida hoje | **RECOMENDADO** como canal Haiku do piloto se houver chave de API: termos comerciais, identidade verificável, custo do piloto < US$ 1 | **CONDICIONAL**: confirmar opt-in desligado, aceitar retenção indefinida declarada, fixar versão, aceitar MCA não lido |

## 3. Pontos que só o pesquisador/titular pode confirmar

1. Finalidade não comercial acadêmica (condição da CC BY-NC 4.0).
2. Tipo da conta Claude usada pelo Claude Code e estado do controle "help improve Claude".
3. Se o Haiku do piloto deve rodar via API (requer `ANTHROPIC_API_KEY` no `.env`, nunca versionada) ou via assinatura (requer resolver o item 2 e a cláusula de automação).
4. Conta TypeSafe: opt-in de "jaggedness" desligado; aceitação do Master Customer Agreement; versão Jev fixada (`jev-1.13.0` estável ou `jev-1.14.0`).
5. Aceitação da retenção declarada por cada provedor para referências + máscaras.

## 4. Consequência para o desenho

Se nenhum canal Haiku for aceito, o piloto comparativo fica BLOQUEADO para Haiku; o protocolo
local (contratos, detectores, reconciliação, estimadores) continua válido. Não há alternativa
local de LLM comparável instalada; os detectores determinísticos de avaliabilidade
(`g6/assessability.py`) são a alternativa local apenas para a parte de avaliabilidade de eventos
corretos, e mesmo eles precisam de validação semântica cega para serem usados.

## Fontes lidas (2026-11-26)

code.claude.com/docs/en/data-usage; anthropic.com/legal/consumer-terms; anthropic.com/legal/aup;
anthropic.com/legal/privacy; platform.claude.com/docs/en/about-claude/models/overview;
typesafe.ai; typesafe.ai/legal/terms; typesafe.ai/legal/privacy-policy;
typesafe.ai/legal/acceptable-use-policy; typesafe.ai/blog/jev-1-14; docs.typesafe.ai/introduction;
sharedtask.duolingo.com/2018.html. Registro anterior da licença: `src/buildarticle/data/c064/g31/licensing.py`.

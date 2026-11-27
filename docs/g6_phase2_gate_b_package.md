# G6 Fase II — pacote final do Researcher Gate B (2026-11-27)

**Estado: G6.3, G6.4 e G6.5 COMPLETOS.** G6.6 está pronto para execução, mas BLOQUEADO até a aprovação deste Gate B. Os resultados estão no [relatório final](g6_phase2_final_report_ptbr.md) e na [análise agregada](../data/reports/c064_g6_phase2_g64_g65_analysis.json). A QA independente passou 21/21. Toda a referência é IA; não há validação humana.

## Evidência

| Questão | Resultado |
| --- | --- |
| Classificador | **Haiku.** "Todas SUPPORTED": 0,734 contra 0,391 no Jev; diferença +0,343 [0,239; 0,437]. Vantagem estável com Opus e com GPT, por padrão e por evento, e com OTHER_UNSUPPORTED tratado como apoiado. |
| Política | **ABSTAIN** primária: concordância 0,998, cobertura 0,731 (referência 0,750). **ABSTAIN_PARTIAL** como sensibilidade: 1,000 / 0,409. |
| OTHER_UNSUPPORTED assimétrico | Diferença de rubrica do GPT sobre `PARTIAL`: 46/52 casos neutros nas cinco políticas. Não é defeito material do Haiku. |
| Translinguístico | `NOT_PRESERVED` confirmado em 120/120 decisões. Haiku 120/120; Jev 99/120. |
| S0 | Apenas descritivo: ganho de cobertura de 0,0005 e nenhuma discriminação de erro no Haiku. |
| G6.6 | 26.472 padrões exigem classificador (21.492 de erro e 4.980 corretos). R2 é proposta; sem R2, são 28.759. |

## Decisões pedidas

1. **Aprovar Haiku + ABSTAIN** (ABSTAIN_PARTIAL como sensibilidade) e **S0 descritivo** para G6.6–G6.8.
2. **Rota G6.6** — recomendada: Haiku 5.5 pela Batch API da Anthropic sobre a população de treino completa. Requer:
   - (a) credencial de API, já que hoje só existe assinatura;
   - (b) teto de gasto (proposto US$ 50, com halt; estimativa de US$ 10–35);
   - (c) emenda de protocolo para o canal API com validação-ponte em ~40 padrões já adjudicados (< US$ 0,10);
   - (d) confirmação do uso a jusante dos rótulos.

   Alternativas: Jev (~US$ 5, qualidade inferior, BLK‑1 aberto) ou Haiku na assinatura (inviável em prazo). Reduzir a população é contingência e exige aprovação explícita.
3. **Rota determinística R2** (padrões corretos, 4 subjects, precisão 120/120 contra IA): aprovar ou rejeitar. Se rejeitada, 2.287 padrões a mais vão para o classificador.
4. **Compatibilidade offline/online** (C0.6.4 §21.11; [proposta](offline_online_compatibility_proposal_ptbr.md)): decidir antes do treino. Não bloqueia G6.6.

**Autorização G6.6:** criar `data/manifests/c064_g66_execution_authorization.json` com `researcher_authorization`, `provider`, `spending_cap_usd` e `downstream_use`. Sem esse arquivo, `scripts/g6_g66_production.py` recusa o envio.

## Registro histórico anterior

## G6 Fase II — pacote do Researcher Gate B (fechamento de 2026-11-27)

**Estado: G6.3 PARCIAL. G6.4 e G6.5 concluídos sobre a auditoria parcial, com métricas NÃO FINAIS.**

O pesquisador pediu o fechamento nesta sessão sem esperar a renovação da janela de uso do GPT. O laço de lotes foi encerrado durante a espera, sem chamada em voo. A verificação de integridade do ledger passou.

- **Adjudicadas:** 81 de 200 unidades probabilísticas de domínio (55 Opus e 26 GPT‑6.2 Sol) e 0 de 37 dirigidas.
- **Restam:** 156 unidades GPT, retomáveis pelo checkpoint sob o mesmo protocolo V3.5.

Relatório experimental completo: [g6_phase2_final_report_ptbr.md](g6_phase2_final_report_ptbr.md). Agregado: [c064_g6_phase2_g64_g65_partial_analysis.json](../data/reports/c064_g6_phase2_g64_g65_partial_analysis.json).

## Evidência para a decisão (parcial, julgada por IA, sem validação humana)

| Pergunta | Resposta atual |
| --- | --- |
| Qual classificador? | Haiku. "Todas as decisões SUPPORTED": 0,806 contra 0,397 no Jev, diferença +0,41 [0,24; 0,57]. Direção estável entre Opus e GPT, entre ponderação por padrão e por evento e na sensibilidade a OTHER_UNSUPPORTED. |
| Atribuição sem suporte? | 0 nos dois braços, pelos dois adjudicadores. |
| OTHER_UNSUPPORTED assimétrico? | É diferença de rubrica. O GPT penaliza divergência só de avaliabilidade (`PARTIAL`↔`ASSESSABLE`), e só o Haiku emite `PARTIAL`. 7 dos 9 casos do GPT no Haiku são neutros nas cinco políticas. Nenhum julgamento foi ajustado. |
| Política? | ABSTAIN: concordância 0,995 com a referência de IA e cobertura 0,69. ABSTAIN_PARTIAL: 1,000 e 0,42. |
| Translinguístico? | Subjects com prior NOT_PRESERVED: 42/42 julgados NOT_PRESERVED pelos adjudicadores. O Haiku seguiu em 42/42 e o Jev em 41/42. |
| S0? | Manter descritivo. Ganho de cobertura +0,0006. Contradições não concentram erros julgados (2/34 e 0/37). |
| Produção? | Adjudicar por discordância exigiria ~296 janelas GPT de 5 h, o que é inviável na assinatura. |

## Decisões pedidas ao pesquisador

1. **Completar o G6.3?** Faltam 156 unidades GPT, incluindo todas as 37 dirigidas.
   - Custo: ~3 janelas curtas (10 a 15 h) e ~30 pontos semanais (16% → ~46%), sem gasto monetário.
   - Retomada:

     ```
     $env:PYTHONPATH="scripts;src"
     .venv\Scripts\python.exe scripts\g6_phase2_codex_audit.py --batch 20     # repetir até zerar
     .venv\Scripts\python.exe scripts\g6_phase2_audit_checkpoint.py
     .venv\Scripts\python.exe scripts\g6_phase2_g64_analysis.py               # só escreve com a auditoria completa
     .venv\Scripts\python.exe scripts\g6_phase2_g64_independent_check.py
     ```

2. **Aceitar a evidência parcial para a escolha provisória do classificador?** Ou exigir a auditoria completa e a revisão humana dos 60 padrões (`review.html`), ainda não preenchida.
3. **Rubrica de OTHER_UNSUPPORTED:** definir se divergência só de avaliabilidade, sem efeito de projeção, deve contar como defeito. Afeta a comparação entre adjudicadores, não a projeção.
4. **S0:** confirmar que fica apenas descritivo.
5. **Jev:** BLK‑1 (licença) continua aberto. As saídas Jev permanecem artefatos experimentais.

**Excluídos:** G6.6, treino a jusante, dados reservados, Population B, API paga e push.

## Reprodutibilidade e QA

- Scripts:
  - `scripts/g6_phase2_g64_s0_replay.py`: snapshots S0 restritos, sha `eec5834a…`, 282 padrões e 10.571 eventos.
  - `scripts/g6_phase2_g64_analysis.py`: `--partial` gera o relatório não final; sem flag, recusa escrever até a auditoria completar.
  - `scripts/g6_phase2_g64_independent_check.py`: re-derivação independente, 18/18.
  - `scripts/g6_phase2_bundle.py`: bundle sanitizado.
- Pacote sanitizado: `data/reports/m1_1_c064_G6_PHASE2_REPRODUCIBILITY_BUNDLE.zip`, não rastreado. O hash está na mensagem do commit de fechamento, porque o próprio bundle contém esta documentação. A varredura excluiu, por precaução, 5 arquivos rastreados de fases anteriores (4 testes sintéticos e o check independente da Fase II). Cada um contém uma frase igual a um prompt-fonte do corpus, texto público de exercício e não dado de aluno. Eles continuam no repositório e estão listados no manifesto do bundle.
- Os checks públicos de pré-registro que deixaram de se aplicar após a execução estão listados no [progresso](../data/reports/c064_g6_phase2_audit_progress.json).

## Registro histórico anterior

## G6 Fase II — estado do Gate B após a calibração V3.5

**Gate B pendente.** Os braços Haiku e Jev terminaram. A auditoria semântica com GPT‑6.2 Sol avançou 26 unidades e pausou na margem conservadora da janela curta. Restam 119 unidades probabilísticas e 37 dirigidas. Os resultados Opus e a calibração GPT permanecem em registros separados. O [checkpoint sanitizado](../data/reports/c064_g6_phase2_audit_progress.json) registra a cota, o horário de renovação e o estado da QA.

O [protocolo V3.5](../data/manifests/c064_g6_phase2_protocol_v3_5_execution.json) conserva a amostra de 182 unidades pendentes no início da retomada. O [executor](../scripts/g6_phase2_codex_audit.py) verifica as duas janelas de cota e a ausência de ferramentas MCP antes de enviar dados. A projeção da janela curta limita o tamanho de cada lote. A próxima execução recupera os estágios gravados do ledger e exclui as unidades já concluídas. O arquivo da [pré-verificação](../data/manifests/c064_g6_phase2_openai_preflight.json) registra o incidente de anúncio de ferramentas MCP na calibração. A ausência de chamadas observadas não estabelece que exposição adicional era impossível.

## Preparação do G6.4 e G6.5

- As projeções das cinco políticas usam as saídas pareadas de Haiku e Jev. São contagens descritivas, separadas por seleção probabilística ou dirigidas. Os quatro candidatos translinguísticos permanecem explícitos. A validação por adjudicador e subject depende da auditoria completa. [Preparação agregada](../data/reports/c064_g6_phase2_audit_preparation.json)
- Na calibração, as sete divergências do Haiku em que GPT marcou `OTHER_UNSUPPORTED` ocorreram onde a saída do Haiku marcava `PARTIAL`. Opus marcou seis como `SUPPORTED` e uma como `MISSED_SUPPORTED_ATTRIBUTION`. No relatório final, a comparação pareada deve estratificar por assessabilidade e estado, manter o denominador por braço e apresentar a sensibilidade da conclusão ao tratamento de `OTHER_UNSUPPORTED`. A calibração de 20 casos permanece exploratória.
- A comparação da auditoria deve manter uma tabela por adjudicador, estrato e tipo de padrão. Estimativas agregadas devem preservar as probabilidades de inclusão e documentar falhas técnicas. O subconjunto dirigido permanece diagnóstico. A identidade do adjudicador pode estar associada à ordem e à composição da amostra, o que limita a interpretação de diferenças entre adjudicadores.
- A regra S0 preserva estados semânticos apoiados, documenta contradições e mantém os escores suaves separados. Os testes da regra passaram. Falta rodar a avaliação empírica com históricos causais elegíveis, sem reabrir S0 × S1. A projeção de produção já usa tamanhos locais medidos. Taxas de cobertura e roteamento dependentes da auditoria continuam sendo hipóteses de planejamento. [Especificação S0](g6_phase2_s0_reconciliation_spec.md)

## Registro histórico anterior à conclusão do braço Jev

# G6 Phase II — Pacote do Researcher Gate B (relatório experimental, 2026-11-26)

**Estado: Fase II PARCIAL — não pronta para decisão de seleção de classificador.**

O que avançou:
- G6.3: braço Haiku executado em todo o desenvolvimento e em 40% da auditoria.

O que está bloqueado ou interrompido:
- Braço Jev: BLOQUEADO pela regra pré-registrada.
- Adjudicação Opus e G6.4 (comparação pareada, políticas, S0): BLOQUEADOS porque dependem dos dois braços.
- G6.5: parcial (recursos medidos; metodologia candidata ainda inconclusiva).
- Execução Haiku: interrompida pelo limite de 5 horas da assinatura (HTTP 429, sem contornar).

Limites respeitados:
- Gasto monetário US$ 0.
- Sem acesso a validação/teste do projeto nem à Population B.
- Sem modificação de anotações ou partições congeladas.
- Sem G6.6, sem push.

## 1. Decisão do pesquisador e protocolos

| Versão | Fingerprint | Papel |
| --- | --- | --- |
| V1 | `a8b12778…` | histórico (inalterado) |
| V2 | `2a86f9d1e4530319da6e7dce6bf46919c414dc585c42d298c323791301a77982` | **metodologia aprovada** |
| V3 | `e754b3b41a36e8f2d9fef551dc1d59093dad2d073677b4e8fdb3651da7229f39` | condições de execução (canal por assinatura, US$ 0) |
| V3.1 | `d9ae0ed3fdf1dbcca9014a990f45712d3a096d8ec2765ca0db3970b500dc5b57` | refinamento de desenvolvimento DR-1 (filtro de fabricação v2) |

**Execução:**
- V3: Haiku por subagente nativo; Opus pela rota do plano; API desativada.
- V3.1: ledger da auditoria.

**V3 — mudança de condição, não de método.** O pesquisador rejeitou o orçamento de API de US$ 50 e pediu a assinatura. A metodologia é cópia literal da V2.

**V3.1 — refinamento permitido pela regra dev/audit.** No desenvolvimento sob V3, 6/35 saídas foram rejeitadas como "fabricação". Todas eram negações explícitas de observabilidade, como "does not identify what the learner actually produced". O filtro v2 isenta coincidências dentro de oração negada. Sob ele, as 35 saídas são válidas. O ledger V3 está preservado como evidência.

**Contra-argumentos do pesquisador (registrados):**
- Os dados são de licença independente (SLAM e STAPLE).
- A operação é anotação de registros existentes, sem dados sintéticos.
- Os preditores a jusante não imitam, não destilam e não concorrem com os provedores.
- A restrição do MCA da TypeSafe não descreve claramente essa tarefa.

O projeto **não** é caracterizado como destilação. Nenhuma autorização expressa de provedor foi obtida.

## 2. Resolução dos bloqueadores

| ID | Resolução real | Natureza |
| --- | --- | --- |
| BLK-1 (TypeSafe MCA §2.3(b)) | **Incerteza interpretativa** (não é proibição demonstrada nem autorização). Jev segue candidato. Saídas Jev seriam artefatos experimentais, não promovidos a treino enquanto a questão estiver aberta. | interpretativa |
| BLK-2 (conta TypeSafe) | **ABERTO.** `GET /v1/models` com a chave do projeto (HTTP 200) lista só `jev-latest` (2026-10-22) e `jev-preview`. **`jev-1.14.0` não aparece**, o que aciona a parada pré-registrada. A API pública só tem `GET /v1/models` e `POST /v1/systemone`, então ZDR, compartilhamento de consultas, recarga automática e saldo não são verificáveis por API. | restrição operacional demonstrada |
| BLK-3 (canal Anthropic) | **RESOLVIDO para esta carga.** Credencial local: `subscriptionType=pro`, login pelo fluxo da Anthropic, Claude Code hospedado pelo T3 Code, sem chave de API. A página legal do Claude Code diz que as restrições de OAuth não impedem "an end user from signing in to the unmodified Claude Code binary with their own Claude subscription, including where a platform hosts Claude Code". Restrições respeitadas: sem extração de token, sem script fora do Claude Code, sem roteamento para terceiros, cota respeitada. Incerteza remanescente: se um lote de pesquisa conta como "ordinary, individual usage". | permissão documentada + incerteza |
| BLK-4 (adjudicação) | Opus 5.5 aprovado como adjudicador candidato pela rota do plano. **Limitação operacional medida (§9): inviável no plano Pro na escala do protocolo.** | operacional |
| BLK-5 (finalidade) | **RESOLVIDO.** Pesquisa acadêmica não comercial; atribuição CC BY-NC preservada. | — |

A opção de dados do provedor como OFF segue a confirmação registrada no C0.6.4 Scale. Não foi reverificada hoje.

**Atualização BLK-2 (pesquisador, 2026-11-26):**
- No painel da TypeSafe, o compartilhamento de dados para melhoria de modelos está **desligado por padrão** e é a única configuração de uso de dados da plataforma.
- Não existe opção de ZDR no painel. O pesquisador aceita a retenção padrão da TypeSafe como suficiente.
- Registro: `data/manifests/c064_g6_phase2_researcher_attestations.json`.
- Seguem pendentes:
  - o modelo `jev-1.14.0` (parada pré-registrada);
  - a aprovação do uso de créditos;
  - a recarga automática, ainda não informada.

## 3. Amostra congelada (G6.3)

- **Populações verificadas** contra o protocolo: erro `1842ab89…` (22.079 padrões); correto `da6029cd…` (7.434).
- **Semente** `g6.3-pilot-seed-31ace6106f4f166bb5458b1698da9ab1`; split por hash 1/2.
- **Fingerprint da amostra** `e6fe41b4773df6a1651b571ddf1a00013de317e0e117495c5deb2731551cdd95`.
- **Tamanho realizado:** 386 padrões únicos e 426 inferências nominais por modelo.
  - Auditoria: 240 probabilísticos + 42 direcionados = 282.
  - Desenvolvimento: 78 + 26 = 104.
  - Repetições: 40 (20 com erro + 20 corretos).
- **Diferença do teto 391/431:** vem de três células com população menor no split, sob a regra take-all pré-registrada:
  - estrato de desenvolvimento `reverse_tap|labels=0|errors=3+` vazio;
  - `only_non_candidates` com 2 de 5 na auditoria e 2 de 3 no desenvolvimento.
- **Probabilidades de inclusão:** n/N por célula, no manifesto restrito.
- **Resumo público:** `data/reports/c064_g6_phase2_sample_frozen.json`.

## 4. Braço Haiku — execução (V3.1, ledger restrito)

| Medida | Desenvolvimento | Auditoria (parcial) |
| --- | --- | --- |
| Padrões concluídos | 103/104 (1 quarentena) | 113/282 primárias; 0/40 repetições |
| Requisições | 111 | 125 (6 reservadas aguardando a renovação do limite) |
| Inválidas (schema/contrato) | 8 (7,2%) | 6 |
| Falhas técnicas | 0 | 0 (429 ≠ falha: reserva mantida) |
| Validade após retry | 99,0% (critério ≥ 95%) | em curso |
| Identidade | `claude-haiku-5-5` em todos os transcripts | idem |

**Inválidos** (total 14, sem sobreposição):
- 10 chaves extras no schema;
- 2 trocas de ID de assunto (`tense_aspect.present_simple` virou `verb_forms.present_simple`), na mesma chave, que foi para quarentena;
- 2 `fabricated_submission`. Um deles é falso positivo residual ("No student answer is reconstructed") e entra como limitação, sem nova versão.

**Proveniência:** alguns workers editaram a própria resposta depois do Write (autocorreção de schema). Fica registrado como desvio de instrução; o validado é o arquivo final.

**Uso observado por requisição** (230 transcripts):
- ~34,5 mil tokens de criação de cache;
- ~130 mil de leitura de cache;
- ~3,7 mil de saída;
- ~3 turnos.

Quase tudo é sobrecarga do harness (system prompt e ferramentas do agente `general-purpose`), não o payload (~2 mil tokens).

## 5. Resultados descritivos do Haiku (EXPERIMENTAIS, não adjudicados, nunca rótulos)

Fonte: `data/reports/c064_g6_phase2_g63_haiku_interim.json`. Contagem só de inferências primárias com sucesso.

| Célula | Eventos | Com ERROR_SUPPORTED | Fora da taxonomia | Não atribuível | Defeito de anotação |
| --- | --- | --- | --- | --- | --- |
| dev / erro | 83 | 44 (53%) | 57 | 30 | 7 |
| auditoria / erro | 86 | 48 (56%) | 48 | 33 | 10 |
| dev / correto | 20 | — | 0 | 0 | 0 |
| auditoria / correto | 27 | — | 0 | 0 | 0 |

**Avaliabilidade interlínguas.**
- Os sujeitos com prior NOT_PRESERVED (ser/estar, tú/usted, concordância de gênero, al/del, rótulo só em espanhol) receberam NOT_PRESERVED/UNOBSERVED em **81/81** julgamentos. A abstenção é sustentada e nada foi forçado.
- Os 4 candidatos preliminares só em espanhol continuam visíveis nos diagnósticos.
- **Ressalva:** o prior está no payload, então isso mostra conformidade do classificador, não validação independente.

**Avaliabilidade de eventos corretos:**

| Detector local | Haiku CORRECT_SUPPORTED | Haiku UNOBSERVED |
| --- | --- | --- |
| encontrou a construção | 91 | 0 |
| não encontrou | 3 | 32 |

O detector também está no payload. A validação por sujeito (≥ 10 casos adjudicados, precisão ≥ 0,90) **não** pode ser feita sem a adjudicação.

**Não estimado** (exige adjudicação cega ou revisão humana):
- atribuição sem suporte;
- correção sem suporte;
- omissões;
- explicações fabricadas;
- projeção interlínguas incorreta.

## 6. Comparação Haiku × Jev, políticas e S0 (G6.4)

**Bloqueado.** O braço Jev parou pela regra pré-registrada (§2, BLK-2). Por isso também não rodaram:
- a adjudicação, porque o estágio 2 compara as saídas A e B;
- a comparação das cinco políticas;
- a reconciliação S0.

A hipótese S0 não mudou e S0 × S1 não foi reaberto. Não há rótulo suave promovido. Nenhum classificador foi trocado silenciosamente.

## 7. Revisão humana (60 padrões)

**Interface pronta; revisões PENDENTES.** Nenhum resultado humano existe e a adjudicação por IA não foi apresentada como validação humana.

- **Seleção:** segunda fase da amostra probabilística de auditoria (40 com erro e 20 corretos), com ranking SHA-256 por semente. Fingerprint `80766bec…`.
- **Cegamento:** o revisor vê só o payload, sem saída de modelo.
- **Critérios:** explícitos, em `data/reports/c064_g6_phase2_human_review_design.json`.
- **Arquivo:** `data/processed/m1_1_c064_g6/restricted/g63/human_review/review.html` (local e restrito; abrir no navegador; rascunho salvo no navegador).
- **Exportação:** salvar o JSON exportado na mesma pasta.

## 8. Separação experimental × treino

Todas as saídas são artefatos EXPERIMENTAIS com proveniência:
- provedor e canal;
- id do modelo;
- fingerprint do protocolo;
- tentativa.

Nenhuma foi promovida ao conjunto definitivo de treino. A promoção exige decisão separada que também resolva as condições de uso a jusante do provedor escolhido. As anotações de marcos anteriores mantêm a própria proveniência.

## 9. Cota e finanças

- **Monetário:** US$ 0. Nenhuma API paga; crédito TypeSafe não usado.
- **Cota Pro:**
  - A janela de 5 h se esgotou após ~236 subagentes Haiku mais a orquestração Sonnet.
  - O consumo de Haiku, em equivalente API, foi ≈ US$ 1,7: 7,9 milhões de tokens de criação de cache, 30 milhões de leitura e 0,85 milhão de saída.
  - O percentual semanal só aparece no `/usage` do pesquisador.
- **Projeção para o Opus (estimativa):**
  - O preço de entrada do Opus é 40× o do Haiku.
  - Com a mesma sobrecarga por subagente, 698 requisições primárias equivalem a mais de 25 mil chamadas Haiku.
  - Mesmo o piso de 146 unidades (292 requisições) excederia em muito a janela observada.
  - **Conclusão: a adjudicação no plano Pro é inviável na escala pré-registrada**, ainda que a reserva de 25% fosse apenas nominal. A calibração S-CAL não rodou, porque exige os dois braços.

## 10. Limitações genuínas

- O canal Haiku por subagente tem amostragem e contexto do harness não controláveis, e a identidade vem do transcript.
- O filtro de fabricação é heurístico, com falso positivo residual "No …".
- Conformidade com o prior ou o detector do payload não é validação.
- Os direcionados não têm probabilidade de inclusão.
- A amostra realizada é menor que o teto (§3).
- BLK-1 é incerteza interpretativa.
- As configurações de conta da TypeSafe não foram verificadas.

## 11. Ações mínimas do pesquisador

1. **TypeSafe (BLK-2):** no painel, confirmar ZDR ativo, compartilhamento de consultas desligado e recarga automática desligada (com saldo e limite).
2. **TypeSafe — modelo:** escolher entre (a) obter da TypeSafe a confirmação de que `jev-1.14.0` é endereçável por esta conta, ou (b) aprovar uma emenda que fixe o alias com checagem do modelo ecoado na resposta (novo fingerprint).
3. **TypeSafe — gasto:** aprovar o uso de créditos (esperado US$ 0,11; teto sugerido US$ 1).
4. **Adjudicação (BLK-4), escolher uma:**
   - (a) API Opus com orçamento explícito (V2: esperado US$ 26,57; teto sugerido US$ 45);
   - (b) plano Max/Team mais agente de adjudicação sem ferramentas (reduz a sobrecarga);
   - (c) amostra reduzida (piso de 146) mais revisão humana dos 60;
   - (d) adiar.
5. **Retomar o Haiku depois da renovação da janela.** São 6 reservas pendentes e ~205 inferências de auditoria e repetição. É só dizer "continuar".
6. **Revisão humana:** preencher `review.html` se houver disponibilidade.

## 12. Reprodução

```
.venv\Scripts\python.exe scripts\g6_phase2_protocol_v3.py      # e754b3b4…
.venv\Scripts\python.exe scripts\g6_phase2_protocol_v3_1.py    # d9ae0ed3…
.venv\Scripts\python.exe scripts\g6_phase2_g63.py status|prepare N --split audit|ingest IDs
.venv\Scripts\python.exe scripts\g6_phase2_g63_haiku_summary.py
.venv\Scripts\python.exe scripts\g6_phase2_human_review.py
```

Dados restritos ficam em `data/processed/m1_1_c064_g6/restricted/g63/`, não rastreado:
- ledgers V3 e V3.1;
- payloads, execuções e transcripts referenciados.

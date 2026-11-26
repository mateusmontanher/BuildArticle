# G6.3 — especificação comum de entrada/saída dos classificadores semânticos

Código: `src/buildarticle/data/c064/g6/contract.py` (contrato), `g6/adapters.py` (Haiku e Jev),
`g6/ledger.py` (ledger restrito). Versões: entrada `g6-attribution-input-v1`, saída
`g6-attribution-output-v1`, protocolo `g6.3-attribution-protocol-v1-PROPOSED`. Estado:
**proposto, não congelado** — congela-se no Gate A.

## 1. Entrada (um payload por padrão semântico exato)

Reutiliza o `AttributionInput` da G6.2. `build_payload` emite somente: esquema, versões de
protocolo/taxonomia (+ SHA-256 LF da taxonomia v2.1), tarefa, idiomas `es`→`en`, formato do
exercício, enunciado espanhol, tokens da referência (`i`, `form`, `pos`, `morph`, `rel`, `head`),
máscara de erro, posições incorretas, vizinhanças (governador, dependentes, irmãos — posições),
e por subject candidato: ID, nome, definição, critérios em inglês e espanhol, status de
equivalência, limitações documentadas, prior de correspondência e posições do detector local.

`assert_minimized` falha fechado para qualquer chave fora da lista permitida e para fragmentos
proibidos (aluno, usuário, sessão, tempo/data/dia, histórico, probabilidade/ranking/S0/S1,
multiplicidade, frequência, event_id, cliente, país, split/partição, validação/teste). Não há
campo de aluno, tempo, ranking ou multiplicidade em nenhum ponto do payload; a inferência é
reutilizável por todos os eventos do padrão. O ranking S0 só entra na reconciliação local (G6.4).

Identidade: `payload_fingerprint` (independente de modelo) e `inference_cache_key` (payload +
provedor + modelo + versão do prompt + índice de repetição). Repetições deliberadas têm chave
própria; um resultado em cache nunca é confundido com repetição.

## 2. Saída

Por subject candidato (todos e somente os de L_e, cada um uma vez): `assessability`
(ASSESSABLE / PARTIAL / NOT_PRESERVED / INSUFFICIENT_EVIDENCE), `state` (ERROR_SUPPORTED /
CORRECT_SUPPORTED / AMBIGUOUS / UNOBSERVED), `evidence_kind` (DIRECT / RELATIONAL / NONE),
posições diretas e relacionais, `correspondence`, `competing_interpretations`, `justification`.
Por evento: fora da taxonomia, erro não atribuível, evidência insuficiente, possível defeito de
anotação (+ nota obrigatória). Zero, um ou vários subjects podem receber ERROR_SUPPORTED.

Regras além do esquema (`validate_output`, código estável por violação): IDs inválidos,
ausentes ou duplicados; posição fora da referência; estado sustentado sem avaliabilidade
(ASSESSABLE/PARTIAL) ou sem evidência; erro sustentado em evento integralmente correto; evidência
direta de erro em token correto ou de acerto em token incorreto; erro só relacional sem tocar
token incorreto; erro observado sem atribuição e sem flag de evento (descarte silencioso);
flags de erro em evento correto; texto que afirma conhecer a resposta do aluno
(`fabricated_submission`). Saída inválida nunca vira observação: é registrada no ledger como
`invalid_output` e pode ter no máximo 1 retry; depois, quarentena.

Mapeamento: `to_attribution_result` produz o `AttributionResult` da Fase I sem perda
(avaliabilidade e justificativa preservadas em `interpretation`) e reaplica `validate_result`;
`technical_failure` produz registro sem conteúdo linguístico, rejeitado por `attribute_event`.

## 3. Adaptadores e diferenças de interface Haiku × Jev

Haiku (`g6.3-haiku-attribution-prompt-v1`): `render_haiku_task` gera a instrução completa
(restrições científicas: resposta do aluno indisponível, referência pós-resposta, dependência ≠
causa, token correto ≠ domínio, proibição de inventar submissão, distinções perdidas =
NOT_PRESERVED, abstenção explícita, IDs imutáveis) + payload + esquema de saída;
`accept_haiku_reply` extrai o JSON e aplica `validate_output`. Jev
(`g6.3-jev-attribution-choice-noul-v1`): perguntas `choice` por subject (avaliabilidade, estado,
posição do erro) com ordem de opções salgada e determinística (mitiga o viés da primeira opção) e
perguntas `noul` para as flags de evento; `decode_jev` mapeia para o mesmo `ClassifierOutput`.

A mesma tarefa semântica é preservada; diferenças inevitáveis, documentadas e auditáveis:

1. Posições de erro: Haiku cita diretas e relacionais; Jev escolhe no máximo uma posição direta
   (entre as incorretas ou `none`) e nunca relacionais.
2. Evidência de acerto: Jev não tem pergunta própria; CORRECT_SUPPORTED usa as posições do
   detector local (apenas tokens corretos); sem detector, vira AMBIGUOUS.
3. Texto: Jev não produz justificativa nem interpretações concorrentes (strings geradas
   `jev-choice p=…`); a métrica "explicação fabricada" só se aplica ao Haiku.
4. Ambiguidade: Haiku escolhe AMBIGUOUS; no Jev, probabilidade vencedora < 0,5 → AMBIGUOUS.
5. Flags de evento: booleanas no Haiku; no Jev, `noul ≥ 0,7`.
6. Consistência: saída Haiku inconsistente é rejeitada (retry/quarentena); combinação Jev
   inconsistente é rebaixada deterministicamente (AMBIGUOUS se avaliável, senão UNOBSERVED) com
   registro na justificativa. A taxa de rebaixamento é métrica estrutural reportada.
7. Identidade: Haiku via Agent tool = alias + autodeclaração; via API = campo `model`
   verificável; Jev deve devolver exatamente o modelo pedido.
8. Cobrança: Haiku por assinatura custa 0 e só consome cota (o ledger recusa custo ≠ 0); Jev e
   Haiku-API são cobrados por token.

## 4. Ledger restrito

`g6/ledger.py` (caminho sempre explícito, dentro de `data/processed/…/restricted/`): vínculo a um
único fingerprint de protocolo e a um escopo congelado de chaves; reserva transacional
(`BEGIN IMMEDIATE`) que recusa chave fora do escopo, resultado já existente (idempotência),
tentativas ≥ 2 (1 primária + 1 retry) e gasto contabilizado + reserva > teto; registro de
sucesso, saída inválida e falha técnica separados; quarentena após o limite; reservas
interrompidas viram falha técnica cobrada de forma conservadora; `resume_plan` retoma sem repetir
chamadas concluídas; `halt_reason` avalia limites de taxa de violação de esquema e de falha
técnica. Resposta bruta só no ledger restrito.

# G6 Fase II — especificação da reconciliação S0 (PROPOSTA, pré-registro)

Versão da regra: `g6-s0-reconciliation-v1-PROPOSED`. Código:
`src/buildarticle/data/c064/g6/reconciliation.py`; estimadores do piloto:
`src/buildarticle/data/c064/g6/estimation.py`. Validado apenas com fixtures sintéticas;
nenhum dado restrito foi lido. Este documento é escrito **antes** de qualquer avaliação.

## Pressupostos (fixados antes da avaliação)

1. S0 é a correção histórica suavizada Beta(1,1), `p = (C+1)/(C+F+2)`, por (aluno, forma NFC
   do token de referência), com atualização causal e atômica por lote. **Não** é uma
   probabilidade calibrada de que um subject foi realizado corretamente.
2. O classificador semântico nunca vê S0 (o payload do contrato G6.3 proíbe chaves de
   histórico/probabilidade). A reconciliação roda depois, sobre o estado bruto já agregado.
3. Estados com evidência semântica direta (`ERROR_SUPPORTED`, `CORRECT_SUPPORTED`) nunca são
   alterados por estatística. Nenhuma saída da regra volta a alimentar S0.
4. Não se calcula média nem produto de probabilidades de tokens (sem hipótese de
   independência); usa-se apenas o mínimo, como resumo conservador e descritivo.
5. S1 é apenas controle histórico e é rejeitado pela regra; não há S2/S3, novas chaves nem
   novo modelo preditivo.

## A regra principal (uma só)

Para cada linha evento-subject (`aggregation.EventSubject`):

- **Posições usadas**: só as posições de evidência do próprio subject — diretas; relacionais
  apenas se não houver diretas — e somente das ocorrências cujo estado é o estado bruto
  vencedor. Nunca a sentença inteira.
- **Causalidade**: cada `HistoricalProbability` deve ser S0, com a normalização aprovada,
  proveniência `pre_event:<event_id>[|detalhe]`, um único snapshot por evento e `p` igual a
  `(C+1)/(C+F+2)`; caso contrário a execução falha (fail closed).
- **Resumos**: `support_min_n` (mínimo de n), `cold_start` (algum n = 0), `s0_min_p` (mínimo de
  p — resumo conservador, **não** probabilidade do subject).
- **Sinal**: `NONE` (sem posições, cold start ou `support_min_n < k_min`);
  `HISTORICALLY_DIFFICULT` (`s0_min_p ≤ p_low`); `HISTORICALLY_EASY` (todos `p ≥ p_high`);
  senão `MIXED`.
- **Contradição** (só sinaliza para revisão, estado inalterado): `ERROR_SUPPORTED` com sinal
  EASY, ou `CORRECT_SUPPORTED` com sinal DIFFICULT.
- **Rótulo suave experimental**: só para `AMBIGUOUS` com `assessable=True` e sinal ≠ `NONE`:
  `1 − s0_min_p` (limitado a [0,1]), método `g6-s0-one-minus-min-p-v1-EXPERIMENTAL`, em campo
  separado e **nunca** projetado como observação suportada.

Parâmetros pré-registrados: `k_min = 5`, `p_low = 0,5`, `p_high = 0,9`. Sensibilidade mínima:
apenas `k_min ∈ {3, 5, 10}` (código rejeita outros valores). Consequência do prior: EASY exige
n ≥ 8 sem erros (9/10 = 0,9); DIFFICULT exige C ≤ F. Logo, com `k_min ∈ {3,5}`, EASY é
efetivamente limitado por n ≥ 8.

**Refinamentos em relação à proposta** (com motivo): (i) posições somente das ocorrências do
estado vencedor, para que uma ocorrência minoritária CORRECT não gere “contradição” num ERROR
vencedor; (ii) proveniência vinculada ao evento e snapshot único, porque o prefixo
`pre_event:` sozinho não prova que o snapshot precede *este* evento; (iii) faixas fixas de
suporte (`n=0`, `1–2`, `3–4`, `5–9`, `10–19`, `≥20`, `no_positions`), alinhadas aos limiares
do diagnóstico G6.1-S, em vez de quantis dependentes dos dados, para que o recorte seja
pré-registrado e comparável.

## O que S0 pode e não pode fazer

Pode: descrever dificuldade histórica dos tokens citados; sinalizar contradições para
revisão humana; gerar um escore suave experimental, reportado à parte, para AMBIGUOUS
avaliáveis; servir de eixo de estratificação (faixa de suporte). Não pode: confirmar
correção a partir de escore alto; substituir, desempatar ou sobrescrever estados com
evidência direta; ser agregado por média/produto na sentença; ser atualizado com rótulos
derivados ou imputados pelo G6; ser apresentado como probabilidade do subject.

## Condições comparadas (mesmas linhas brutas, pareadas)

- **A — só semântica**: estados brutos; decididos = ERROR/CORRECT_SUPPORTED.
- **B — ABSTAIN_PARTIAL**: projeção da política homônima.
- **C — assistida por estatística**: projeção ABSTAIN (hard, idêntica a A por construção; o
  código verifica que mudanças hard devidas à estatística = 0) **mais** rótulos suaves para
  AMBIGUOUS avaliáveis, contados separadamente; “cobertura aumentada” é rotulada como *não
  observação*.

Relatórios: contagens, deltas de cobertura (B−A, C_aum−A, C_aum−B), contradições, sinais e
cold start, por faixa de suporte e por subject, sem identificadores de evento ou aluno. O
recorte por faixa testa se S0 favorece tokens frequentes: se a elegibilidade ao rótulo
suave cresce com o suporte, o ganho de cobertura de C concentra-se em subjects/tokens
frequentes e desfavorece subjects raros.

## Risco de circularidade

A história S0 vem dos mesmos outcomes por token que definem a máscara de erro. Se o rótulo
suave entrar na construção de rótulos inferidos de subject, um modelo posterior P que use
atributos históricos relacionados (frequência, acertos anteriores) “preverá” em parte o
próprio S0 — vazamento por construção, inflando o desempenho. Além disso, a referência é
escolhida **depois** da resposta (a melhor correspondência ao que o aluno escreveu); S0
anexado à referência não é, portanto, um atributo prospectivo pré-resposta. Por isso: rótulos
suaves nunca entram como observações, nunca retroalimentam S0, e qualquer uso posterior deve
excluir atributos de histórico dos preditores ou declarar a dependência.

## Evidência que justificaria manter S0 puramente descritivo

Manter S0 apenas descritivo (sem rótulo suave em uso) se, no piloto probabilístico com
revisão humana: (a) o rótulo suave não discriminar entre AMBIGUOUS julgados erro/correto
pela revisão (IC do estimador estratificado incluindo ausência de diferença); (b) a taxa de
contradições confirmadas pela revisão como erro do classificador for baixa, indicando que o
sinal não acrescenta detecção; (c) a elegibilidade ao rótulo suave depender fortemente da
faixa de suporte, concentrando cobertura em tokens frequentes; ou (d) o ganho de cobertura
aumentada for pequeno frente à condição B. Amostras dirigidas são somente descritivas: os
estimadores (`estimation.py`) as rejeitam por não terem probabilidade de inclusão.

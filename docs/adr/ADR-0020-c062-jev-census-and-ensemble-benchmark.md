# ADR-0020 — Censo Jev V3 autorizado (C0.6.2) e benchmark offline de ensemble Haiku + Jev

**Status:** candidato provisório em 23/11/2026. Estende os ADR-0018/0019 sem substituí-los. Taxonomia `pedagogical-hierarchical-c0.5.2-v1`, protocolo Jev V3 e roteador `c061-routing-v1` **inalterados**. Gasto novo real: US$ 0,050538 (teto autorizado US$ 0,15), 384 requisições, 0 retentativas.

## Contexto

O C0.6.1 deixou 196 das 200 chaves de produção sem Jev V3 e um plano de censo (fingerprint `2b06c135…`) com `authorized=false`. O pesquisador autorizou, no prompt do C0.6.2, esse plano exato até US$ 0,15. A pergunta era se combinar Haiku (dois passes) e Jev melhora estabilidade operacional e defensibilidade multilabel sem trocar omissões por excesso de rótulos.

## Decisão

1. **Execução paga:** o plano é re-derivado dos artefatos congelados e precisa reproduzir o fingerprint; só então roda o executor `buildarticle.data.c062.execute`. Ledger próprio (`c062_*` em `data/processed/m1_1_c062/c062-ledger.sqlite3`): os ledgers C0.5.2/C0.5.3 são singletons presos a outros fingerprints e permanecem intocados. O registro histórico `authorized=false` é preservado; um registro novo de autorização de execução é gravado no ledger. Reserva pessimista por item e por requisição; falha ou cobrança incerta para a execução; nenhuma retentativa.
2. **Observações originais primeiro:** `master.py` guarda Haiku passe 1/2 e Jev V3 como armazenados, mais a recuperação em três estados por assunto (`positive`, `explicit_negative` — só com evidência armazenada, em nível de subdomínio ou de domínio-pai —, `not_evaluated_or_abstained`). Ausência não vira negativo.
3. **Agregadores determinísticos e versionados** (`strategies.py`, `c062-v1`, só biblioteca padrão): S0 baselines, S1 interseção, S2 união, S3 ranking de frequência, S4 consenso balanceado por tiers de evidência (T1…T5), S5a/b/c fallback Jev-first, S6 roteamento congelado, S7 revisão de compatibilidade (exploratória, in-sample, nunca altera tags). Nenhum agregador pode chamar Haiku ou Jev.
4. **Julgamentos de IA** (`configs/c062/ai_adjudications_v1.json`) ficam em arquivo separado, rotulados `AI_ADJUDICATED_NOT_HUMAN_GOLD`, não entram em nenhuma regra e não são alvo de otimização. A lista de revisão cega nova (60 itens aleatórios estratificados) não contém predições; as listas cegas anteriores são copiadas byte a byte.
5. **Bundle autocontido** com reprodução offline (`code/reproduce_offline.py`, sem rede e sem repositório).

## Alternativas descartadas

Reusar `c052_scope` (violaria o vínculo ao fingerprint antigo); escrever resultados novos em `c052_results` (alteraria o cache V3); escolher uma estratégia antes do experimento; tratar ausência do Jev como voto negativo; ajustar limiares ou regras nestes 200 itens.

## Consequências

Resultado inconclusivo quanto a um protocolo de produção (sem gabarito humano; uma realização do Jev por item). O Jev valida 169 de 386 tags Haiku; 185 ficam sem avaliação da hierarquia e 32 são rejeitadas explicitamente. A sensibilidade de S4/S5 à realização do Haiku é menor porque o resultado é condicionado a uma única observação do Jev, cuja variabilidade não foi medida. O roteador congelado recupera 54/68 conflitos graves com 72,5% dos itens. G4 (corpus restante) continua bloqueado até haver anotação humana independente e uma medida da variabilidade do Jev.

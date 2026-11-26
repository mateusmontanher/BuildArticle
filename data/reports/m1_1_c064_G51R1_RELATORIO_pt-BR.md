# C0.6.4 G5.1-R.1 — Validação semântica residual e fechamento da remediação (relatório)

Data de execução: 2026-11-25/26 (UTC). Status: **COMPLETE**. Manifesto: `data/manifests/c064_g51r1_residual_validation_manifest.json`.
Escopo: somente o texto-fonte. Sem outcomes, partições, população B, alteração da taxonomia v2.1, reclassificação integral, G5.2-R ou G6.

## 1. Linha de base (Agente A)
- O estado de produção antes da G5.1-R.1 era idêntico ao estado final da G5.1-R: A1 `4c0e2df2…`, A2 `e3f50461…` e 137 revisões.
- Candidatos residuais reproduzidos com a regra `scope_extension` da G5.1-R, com os mesmos modelos spaCy-sm 3.8.0. O hash das chaves bate nos dois corpora.
  - **STAPLE (`person_number_agreement`):** 3 candidatos, como relatado.
  - **SLAM (`formal_informal_address`):** 17 no estado anterior à G5.1-R, mas **16 no estado atual**. O candidato que falta já tinha sido corrigido pela própria G5.1-R. A divergência ficou documentada antes da revisão.
- O grupo A tem, portanto, 19 casos, e o total é de 69 casos únicos (o limite era 70).
- O manifesto de casos foi congelado antes de qualquer saída: `958d5ca6…`. Ele inclui as regras de adjudicação (`117d59eb…`), a amostra B (`0db2b8f9…`) e os controles C (`d313759a…`).

## 2. Revisão independente (Agente B)
- O revisor autorizado pelo pesquisador foi o **Sonnet**, pela ferramenta Agent nativa, a US$ 0.
- É o mesmo modelo usado na G5.1-R, e nenhum modelo de outra família estava acessível. **Não houve validação cruzada entre famílias.** A concordância no grupo B mede consistência do mesmo modelo, não validação independente nem humana.
- A revisão foi cega quanto ao grupo, à regra de descoberta, às anotações, às adjudicações anteriores e às respostas esperadas.
- Os casos foram distribuídos em 4 lotes mistos (2 por idioma), em ordem determinada por hash com semente. O revisor podia escolher ABSTAIN e informava a incerteza de cada decisão.
- Resultado: 69 de 69 saídas válidas, sem nenhuma nova tentativa.

## 3. Resultados

| Corpus | Grupo A: candidatos | Omissões confirmadas (aplicadas) | Já corretos | Ambíguos | Grupo B: correções mantidas |
|---|---|---|---|---|---|
| STAPLE | 3 | 1 (1) | 2 | 0 | 15/15 |
| SLAM | 16 | 7 (7) | 8 | 1 | 15/15 |

- **Omissões confirmadas:** todas são formas explícitas. No STAPLE, `hasn't`. No SLAM, `Eres`, `estás` (3 vezes), `haces`, `hagas` e `Hiciste`.
- **Já corretos:** são falsos positivos da heurística: substantivos e verbos de 1ª ou 3ª pessoa.
- **Ambíguo:** `Habías`, auxiliar de mais-que-perfeito. A forma tem desinência de tú, mas a regra global deixa o mais-que-perfeito fora de todos os subjects. O caso **não foi aplicado** e precisa de decisão do pesquisador.
- **Controles do grupo C:** foram construídos localmente e não são verdade-padrão humana.

| Corpus | Negativos difíceis | Positivos difíceis | Ambíguos (estrito / leniente) | Gate |
|---|---|---|---|---|
| STAPLE | 4/4 | 3/3 | 1/3 / 3/3 | PASS |
| SLAM | 4/4 | 3/3 | 3/3 / 3/3 | PASS |

- Nenhum controle falhou.
- No STAPLE, o revisor resolveu dois fragmentos homógrafos (`Bus stops`, `Duck races`) pela leitura nominal em vez de se abster. Isso é aceitável pela regra de leitura contestada, mas indica que o revisor tende a escolher uma leitura em vez de sinalizar a ambiguidade.
- **Divergências não resolvidas:** nenhuma no grupo B. Nenhuma reversão foi proposta.

## 4. Impacto em produção
- **Mudanças:** 8 adições, todas por `record_revisions` com o prefixo `G5.1-R.1`. Nenhuma reversão. O total de revisões passou de 137 para 145.
- **Antes e depois:**
  - SLAM, FIA: prompts de 590 para 597, itens de 1.075 para 1.091, eventos de 37.180 para 37.267. Os 1.814 estudantes não mudaram.
  - STAPLE, PNA: prompts de 2.349 para 2.350.
- **Recomendações de status semântico:** nenhuma política foi congelada e o status operacional não mudou.
  - `person_number_agreement@STAPLE`: remediação dirigida verificada, com limitações residuais.
  - `formal_informal_address@SLAM`: remediação dirigida verificada, com limitações residuais, e **adjudicação do pesquisador** pendente para 1 caso (`Habías`).
  - Limitações comuns aos dois:
    - o revisor é o mesmo modelo da G5.1-R;
    - a descoberta usou uma única heurística, então prompts fora do alcance do regex e do spaCy nunca foram revisados e a taxa de omissão no corpus inteiro é desconhecida;
    - os controles não foram validados por humanos.

## 5. QA e fingerprints (Agente D)
**Verificador independente** (somente stdlib, escrito a partir dos contratos de dados):
- **Dry-run:** PASS em 15/15.
- **Pós-promoção:** PASS em 16/16.
- **Emenda à regra:** a primeira execução do dry-run falhou em V06. A regra procurava a palavra solta "expected" e só a encontrou na instrução fixa *"Do not infer the intended translation, expected answer…"*, idêntica à da G5.1-R. A regra passou a testar diretamente rótulos `expected` e as justificativas dos controles. O resultado da primeira execução foi preservado em `independent_qa_dry_run_attempt1_FAIL_V06.json`.

**SQLite:**
- **Hashes históricos completos preservados:**
  - antes da G5.1-R: `4b996cbb0023aa30…ec132d`
  - promoção da G5.1-R: `b65a32a108c133cb…c5639f4c`
  - pós-auditoria da G5.1-R: `69b1de2b7c5b95c6…dfb38c6`
- **Por que os hashes diferem:** a diferença é física, não lógica.
  - O mtime do arquivo mostra uma escrita 17 s depois do relatório de promoção da G5.1-R.
  - O valor `69b1de2b…` ficou estável até a G5.1-R.1.
  - Um experimento em cópia mostrou que uma escrita logicamente nula seguida de checkpoint muda o hash do arquivo, sem alterar nenhum fingerprint de anotação.
- **Hash físico final:** `c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303`. Foi calculado depois de um checkpoint TRUNCATE verificado (busy=0, WAL com 0 bytes), deu o mesmo valor em duas leituras e não mudou depois de toda a QA somente-leitura.
- **Fingerprints lógicos finais:**
  - A1: `ae0485ab…073e` (registros) e `a204078c…1a85` (conjuntos de subjects)
  - A2: `0fb13b65…272c` (registros) e `69e7e47c…c59a` (conjuntos de subjects)
  - banco inteiro: `38bc173b…e928`
- **Manifesto de correções:** `083c2ac5…6d0d6`.
- **Diff:** `57124090…fbd8`, igual no dry-run, na promoção e na QA.

**Gates de qualidade:**
- pytest: 1.448 testes aprovados
- ruff: limpo
- mypy --strict: sem erros em 393 arquivos
- `uv lock --check`: OK

**Registro de artefatos obsoletos:**
- 55 linhas, das quais 41 STALE.
- As marcações da G5.1-R foram preservadas.
- Foram adicionados 6 artefatos pós-G5.1-R agora STALE e 3 que continuam válidos como registro histórico.

## 6. Próximo gate
- **Fechamento da G5.1-R:** a G5.1-R pode ser considerada metodologicamente encerrada para os candidatos recuperáveis pelas duas regras. Fica pendente o caso `Habías`, que é uma decisão de definição e não bloqueia.
- **G5.2-R:** está pronta para começar, mas depende de autorização do pesquisador.
- **Decisões pendentes do pesquisador:**
  - o caso `Habías`;
  - se a validação humana ou entre famílias é necessária;
  - se uma busca residual mais ampla deve ser feita;
  - a política de elegibilidade, que continua PROPOSED_NOT_FROZEN;
  - o conflito de partição da G1.
- **Não foram tocados:** as partições G1, a G6 e a população B (DEFERRED).
- **Custo:** 69 saídas do Sonnet mais 1 agente verificador. Custo monetário incremental de US$ 0.

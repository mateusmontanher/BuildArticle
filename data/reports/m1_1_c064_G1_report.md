# C0.6.4 / G1 — Seleção definitiva e materialização do dataset (relatório final)

**Gates:** G0 — COMPLETE · G1 — COMPLETE · G2 — NOT STARTED · G3 — NOT STARTED.
Fingerprint semântico do manifesto `g1-selection-v1`: `5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3`.

## A. Status da execução

* **Commit inicial:** `ce14d8e` (G0). **Commits locais de implementação:** `64aca80` e `1f118c0` (o segundo só documenta semântica de ordem/empates e limitações após a revisão independente; os artefatos não mudaram). O commit final (manifesto rastreado + relatórios) está em `manifest.json` do ZIP (campo `final_local_git_commit`) e na mensagem final; um arquivo não pode conter o hash do commit que o contém. Nenhum push.
* **Executor:** Claude Sonnet 5.5 (modelo desta sessão no Claude Code); o nível de esforço “High” não é verificável a partir da sessão e não é afirmado. **Agente delegado:** 1 revisor independente (ferramenta nativa `Agent`, tipo general-purpose, parâmetro `model: sonnet`), contexto separado, parser próprio; ~146,7 mil tokens, 25 chamadas de ferramenta, ~8,4 min. O servidor MCP do T3 não conectou, então não houve `delegate_task`.
* **Arquivos criados:** pacote `src/buildarticle/data/c064/g1/` (12 módulos), `tests/test_c064_g1.py`, `docs/m1_1_c064_g1_implementation.md`, `data/manifests/c064_g1_selection_manifest.json`, `data/reports/m1_1_c064_G1_report.md`, `data/reports/m1_1_c064_G1_test_report.md`. **Modificados:** `CHANGELOG.md`, `pyproject.toml` (E501 por arquivo), `.gitignore` (ZIP local). Artefatos de produção (git-ignorados): `data/processed/m1_1_c064_g1/`.
* **Testes/QA:** 21 testes novos; suíte completa **1.181 passed**; `ruff check` limpo; `mypy --strict` limpo (265 arquivos); `uv lock --check` exit 0; 24/24 invariantes de artefato; regeneração determinística idêntica; revisor independente: **281/281 quantidades coincidem, veredito PASS_WITH_NOTES**.
* **Inferência/API:** 0 chamadas de rede, 0 chamadas de modelo/Jev/Haiku, US$ 0,00. **Orquestração** (assinatura, separada do custo de classificação): 1 agente nativo.
* **Bloqueios pendentes:** nenhum. Itens para confirmação do pesquisador na seção H/L (interpretação da partição do provedor; licença STAPLE).

## B. Recorte definitivo

Regras (todas implementadas em `contract.py`/`stream.py` e gravadas no manifesto):

1. SLAM 2018, release 20190204, trilha `en_es`, direção `es_to_en` (id G0 `es>en`); estratos (trilha, modalidade) verificados por léxico a ≥98% (prompt es / resposta en).
2. Modalidades `reverse_translate` e `reverse_tap`; `listen` excluída (297.005 blocos, sem enunciado textual). Sessões `lesson`, `practice`, `test` (metadado separado da modalidade).
3. Evento elegível: id nativo na primeira ocorrência; `# prompt:` não vazio (proveniência `observed_original`); item canônico C0 classificável; estudante no `split-v1`; `days` finito, ≥0 e não decrescente por estudante na ordem train→dev→test; **somente para estudantes do split `train`**, labels válidos (0/1) alinhados ao id do token. Sem corte de histórico mínimo.
4. Outcome: `Y_error = max(labels dos tokens)` por tentativa (1 = erro); artefato separado, só treino.
5. **SLAM** é a base histórica e do benchmark; **STAPLE `en_pt`** é o banco de exercícios de demonstração (5.000 exercícios), sem estudantes, outcomes ou históricos.

## C. Quantidades por split

| Métrica | Treino | Validação | Teste | Total/união |
|---|---:|---:|---:|---:|
| Eventos elegíveis (metadados) | 535.638 | 147.804 | 73.921 | **757.363** |
| Exemplos supervisionados de treino | 535.638 | 0 (inacessível) | 0 (inacessível) | 535.638 |
| Estudantes | 1.815 | 519 | 259 | 2.593 |
| Exercícios canônicos | 9.581 | 6.434 | 5.343 | **10.420** (união ≠ soma) |
| Content keys | 6.167 | 4.349 | 3.715 | 6.676 |
| Prompts únicos | 5.098 | 3.807 | 3.308 | **5.398** |
| Eventos `reverse_translate` | 296.999 | 82.209 | 43.804 | 423.012 |
| Eventos `reverse_tap` | 238.639 | 65.595 | 30.117 | 334.351 |
| Eventos de sessão `lesson` | 427.742 | 119.086 | 58.431 | 605.259 |
| Eventos de sessão `practice` | 99.974 | 26.706 | 14.018 | 140.698 |
| Eventos de sessão `test` | 7.922 | 2.012 | 1.472 | 11.406 |

“Metadado-elegível” ≠ “exemplo supervisionado”: para validação/teste a validade do outcome **não foi verificada por desenho**. Estudantes: mínimo 37, mediana 252, máximo 1.818 eventos; nenhum estudante de 1 evento existe na seleção real (a preservação é testada em fixture sintética). Outcomes de treino: 138.898 erros (25,9%) e 396.740 acertos.

## D. Reconciliação com o G0

As 15 métricas reconciliadas são idênticas (delta 0): 757.363 eventos, 2.593 estudantes, 10.420 exercícios, 6.676 content keys, 5.398 prompts, contagens por split e por partição do provedor, 1.054.368 blocos brutos. **Eventos excluídos em relação ao G0: 0.** Dos 1.054.368 blocos brutos, 297.005 são `listen` (excluídos por escopo, igual ao G0). Eventos sem enunciado autêntico verificado entre os traduzíveis: 0; metadados inválidos/ausentes: 0; eventos de treino sem outcome válido: 0; eventos de avaliação reservados preservados: 147.804 (validação) + 73.921 (teste) = 221.725. Diferença de regra: o G1 não verifica a estrutura de labels de validação/teste (o G0 verificava só a presença estrutural); o efeito é 0 evento.

## E. Identidade e deduplicação

* `event_id` (`slam.en_es.a.<id nativo>`), `canonical_item_hash` (hash C0 `item-v1` com o prompt do próprio evento, não sobrescrito), `content_key` (independente de modalidade), `prompt_key` e `student_id` (pseudônimo `student_ref` do split-v1) são entidades distintas.
* `prompt_key` = SHA-256 do payload canônico `{"schema_version":"prompt-identity-v1","language":"es","normalized_prompt":…}`; normalização conservadora (CRLF→LF, NFC, colapso de espaço/TAB, trim); sem casefold, sem remoção de pontuação/acentos, sem NBSP, sem similaridade semântica. Texto original e normalizado ficam em colunas separadas.
* Mapeamento item→prompt: cada um dos 10.420 itens mapeia para exatamente 1 prompt; 3.524 prompts são compartilhados por vários itens (máx. 12). Nenhum prompt tem variantes de texto bruto.
* **Unidades futuras de classificação:** 5.398 prompts SLAM (es) + 5.000 prompts STAPLE (en), por idioma. A chave de cache de classificação futura deve incluir taxonomia, protocolo e modelo; o `prompt_key` sozinho não é chave de cache e nenhum rótulo C0.6.3 (feito sobre a referência-alvo) é reutilizado.
* **Sobreposição entre splits (esperada; avaliação é por estudante, não por exercício):** prompts treino∩validação 3.574, treino∩teste 3.224, validação∩teste 2.861, nos três 2.844 (3.971 em mais de um split); exercícios 5.846 / 5.032 / 4.388 / 4.328 (6.610 em mais de um); content keys 3.974 / 3.552 / 3.104 / 3.075. Estudantes em mais de um split: 0.

## F. Banco STAPLE

5.000 exercícios `en_pt` (4.000 train / 500 dev / 500 test do provedor), 5.000 prompts únicos, 5.000 com referência designada (maior peso; empate → primeiro no arquivo; 97 empates), 654.625 traduções aceitas (10 a 748 por exercício; exercícios e respostas contados separadamente). Sem alunos, outcomes, históricos ou rótulos de subject. **Licença: NÃO RESOLVIDA** (nenhum texto de licença local; README pede citação de Mayhew et al. 2020); não distribuir. Direção en→pt difere de es→en (limitação aceita; transferência não demonstrada).

## G. Contrato de taxonomia compartilhada

Congelado em `shared_taxonomy_contract.md`/manifesto: um vocabulário conceitual, IDs canônicos comuns, definição única, critérios e exemplos específicos por idioma (es/en), aplicabilidade e proveniência; igualdade nominal de ID é insuficiente; categorias sem semântica compartilhada defensável ficam fora do conjunto recomendável; conjunto recomendável = interseção semanticamente equivalente ∩ suporte no treino SLAM ∩ exercícios STAPLE (∩ representação treinada se o KT for mantido; sem embeddings aleatórios silenciosos). As 38 categorias C0.6.3 são ponto de partida. O G1 **não** executa G2: nenhuma tag, classificador ou frequência; `equivalence_empirically_verified = false`. Os dois inventários de prompts não rotulados compartilham o prefixo de colunas `dataset, prompt_key, language, original_prompt, normalized_prompt, direction, canonical_item_count`.

## H. Integridade científica

* **Split por estudante:** inalterado (checksum do `split-v1.csv` confere); interseções treino/validação/teste = 0 (estudante e grupo). A partição do provedor ≠ split congelado (ADR-0014): eventos de estudantes de treino vindos dos arquivos dev/test do provedor (114.688) são eventos de treino do desenho congelado; o campo `original_split` preserva a partição. **Interpretação a confirmar:** se o pesquisador preferir restringir o treino aos eventos do arquivo `train` do provedor (420.950), basta filtrar `original_split == "train"`; nada foi movido.
* **Proteção de outcomes reservados:** o split é resolvido pelo cabeçalho antes de qualquer label; `decode_label` recusa validação/teste. Evidência instrumentada: `label_decodes_by_split = {"train": 2.401.546}` (G1 e revisor independente). Teste: alterar todos os labels reservados (inclusive malformados) não muda nenhum artefato nem o fingerprint semântico (muda só o `inputs_fingerprint`, pois os arquivos brutos contêm os labels).
* **Cronologia:** `days` verbatim (dias desde o início do curso); 0 violações; ordem por arquivo do provedor train→dev→test. 556.518 blocos têm `days` igual ao bloco anterior (468.857 na cadeia de eventos elegíveis; 222.757 corridas de empates, máx. 41): a ordem dentro dos empates **não é verificável além da ordem do arquivo** e foi sinalizada, não reordenada. `original_event_order` conta todos os blocos brutos (inclui `listen`), então tem lacunas.
* **Integridade referencial:** 24/24 invariantes (eventos→itens→prompts, sem órfãos/duplicatas, 1 outcome por evento de treino, STAPLE só `en_pt`).
* **Reprodutibilidade:** duas execuções independentes → fingerprints, hashes semânticos por artefato e bytes gzip idênticos.
* **QA independente:** 281/281 coincidem; PASS_WITH_NOTES (ver `audit/`). Notas: instrumento de direção é léxico (18,6% dos prompts de tradução e 28,6% dos de tap são “indeterminados” e fora da razão de 98%); revisor compartilha helpers C0; caminhos de falha só têm cobertura sintética.

## I. Manifesto definitivo

`g1-selection-v1`; fingerprint semântico `5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3`; `inputs_fingerprint` `140a59f20cb8c2f927737f482d9abcc690a573e7cdf72375c218a6958cd62d8b`. Serialização: SHA-256 do JSON canônico do manifesto sem `semantic_fingerprint`, `inputs_fingerprint`, `source_file_sha256`, `operational`, `base_git_commit`, `implementation_git_commit`. Artefatos (`data/processed/m1_1_c064_g1/`): `slam/slam_exercise_catalog.csv.gz`, `slam/slam_prompt_inventory.csv.gz`, `slam/slam_item_prompt_map.csv.gz`, `slam/events/slam_events_{train,validation,test}.csv.gz`, `slam/outcomes/slam_train_outcomes.csv.gz`, `staple/staple_en_pt_exercise_bank.jsonl.gz`, `staple/staple_prompt_inventory.csv.gz`, `g1_selection_manifest.json` (cópia rastreada em `data/manifests/c064_g1_selection_manifest.json`). Reprodução: `python -m buildarticle.data.c064.g1.run --root .` e `python -m buildarticle.data.c064.g1.verify --root .` (≈71 s). Verificação de entrada/saída: hashes SHA-256 dos 14 arquivos-fonte e de cada artefato no manifesto; 77 arquivos históricos protegidos com digests antes/depois, 0 alterados.

## J. Status arquitetural

* Regressão logística P: **PRIMARY** (atributos α, E*, T, V, R não calculados no G1).
* Transformer KT V1: **CONDITIONAL / NON-BLOCKING** (não implementado, treinado, removido nem redesenhado).
* Comparador LLM: **PLANNED**.
* Expansão multilíngue: **OUT OF SCOPE**.

## K. Prontidão para o G2

Disponíveis: inventário de prompts SLAM (5.398, es) e STAPLE (5.000, en), sem tags; catálogo de exercícios; mapa item→prompt; índices de eventos por split; outcomes de treino; banco STAPLE; manifesto e contrato de taxonomia compartilhada. Limitações: equivalência de subjects es/en não verificada; direção STAPLE ≠ SLAM e transferência/calibração não demonstradas; autenticidade do prompt depende da declaração do provedor; viés de comprimento do `Y_error`; empates de `days` sem ordem verificável; licença STAPLE não resolvida; instrumento de direção é léxico; nenhum limiar de cobertura/suporte definido (deve usar só treino/validação).

## L. Gate status

**G0 — COMPLETE · G1 — COMPLETE · G2 — NOT STARTED · G3 — NOT STARTED.** M1, C1 e C2 não foram promovidos.

## Z. PACOTE PARA REVISÃO DO CHATGPT

Caminho, tamanho em bytes, SHA-256, commit local final e status da reprodução do ZIP constam da mensagem final (um arquivo não contém o próprio hash) e de `manifest.json` (`final_local_git_commit`). Conteúdo: `README_FIRST.md`, `report.md`, `manifest.json`, `g1_selection_manifest.json`, `contracts/`, `analysis/`, `audit/`, `code/`. Reprodução offline do resumo: `python -I code/reproduce_offline.py .`; regeneração completa exige repositório + `datasets/` locais (não incluídos). Fingerprint: `5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3`.

# M1.1 C0.6.4 / G1 — Seleção definitiva e materialização do dataset (implementação)

Especificação: página Notion *C0.6.4 — Single-Direction Dataset Audit & Source-Only Labeling*, seção 9. Esta rodada
executa **apenas o G1**. G2 e G3 não foram iniciados. Nenhuma classificação, inferência paga, treino, rotulação ou
alteração de split/cache/taxonomia ocorre aqui.

## Recorte (decisões aprovadas, seção 9 do Notion)

| Item | Valor |
|---|---|
| Histórico supervisionado | SLAM 2018, release `20190204`, trilha `en_es`, direção `es_to_en` (id G0 `es>en`) |
| Modalidades | `reverse_translate`, `reverse_tap` (`listen` excluída) |
| Sessões | `lesson`, `practice`, `test` (metadado separado da modalidade) |
| Histórico mínimo | nenhum corte; alunos de 1 evento e o primeiro evento são preservados |
| Banco de exercícios | STAPLE 2020 `en_pt` (`en_to_pt`), sem alunos/outcomes; não é fonte de histórico |
| Splits | `split-v1` congelado, por estudante; a partição do provedor fica como metadado (`original_split`) |
| Outcome | `Y_error = max(labels dos tokens)` por tentativa; só estudantes do split `train` |

## Módulos (`src/buildarticle/data/c064/g1/`)

| Módulo | Papel |
|---|---|
| `contract.py` | contrato declarativo único (regras, schemas, políticas) — alimenta o manifesto e o fingerprint |
| `identity.py` | `prompt-identity-v1` (SHA-256 de payload versionado), normalizador conservador, escritores CSV/JSONL determinísticos (gzip com cabeçalho fixo) |
| `stream.py` | leitura em streaming dos arquivos SLAM brutos; o split do aluno é resolvido pelo **cabeçalho** antes de qualquer label; `decode_label` é o único ponto de interpretação de labels e recusa (e conta) validação/teste |
| `materialize.py` | catálogo, mapa item→prompt, inventário de prompts, índices de eventos por split, outcomes de treino, tabelas agregadas |
| `staple.py` | banco STAPLE `en_pt` a partir dos arquivos `gold` brutos |
| `run.py` | orquestração, guarda de mutação (digests antes/depois), reconciliação com o G0, manifesto `g1-selection-v1` e fingerprints |
| `verify.py` | invariantes sobre os artefatos escritos (relê os arquivos) |
| `evidence.py`, `contracts_doc.py`, `bundle.py`, `reproduce_offline.py` | pacote de revisão e reprodução offline |

## Como reproduzir

```
python -m buildarticle.data.c064.g1.run --root .          # artefatos + manifesto (data/processed/m1_1_c064_g1/)
python -m buildarticle.data.c064.g1.verify --root .       # invariantes
python -m pytest tests/test_c064_g1.py
python -m buildarticle.data.c064.g1.bundle --root . --final-commit <hash>
```

## Garantias

* Zero rede e zero chamadas de modelo; arquivos históricos só são lidos (digests antes/depois no manifesto).
* Fingerprint semântico = SHA-256 do manifesto canônico sem `semantic_fingerprint`, `inputs_fingerprint`, `source_file_sha256`,
  `operational` e commits. Hashes dos arquivos-fonte ficam no `inputs_fingerprint` separado, porque os arquivos SLAM brutos contêm
  fisicamente os labels reservados: alterar um label reservado muda o `inputs_fingerprint`, **nunca** o fingerprint semântico nem
  qualquer artefato (teste dedicado).
* O commit de implementação é registrado no manifesto (campo operacional, fora do fingerprint); o commit final do pacote vai no
  `manifest.json` do ZIP (metadado pós-commit).

## Emenda G5.2-R (ADR-0022)

Decisão do pesquisador no Gate 1 do G5.2-R (2026-11-26): **Política B**, benchmark longitudinal disjunto por estudante definido
pelo projeto ([ADR-0022](adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md); registro literal em
`data/processed/m1_1_c064_g52r/phase1/researcher_gate1_answer.txt`). Nada do G1 foi alterado: manifesto `g1-selection-v1`
(fingerprint semântico `5942a942…`), `split-v1` e artefatos continuam byte a byte idênticos.

Frase original da seção 9.3 do contrato G1 (mantida; **superada em interpretação em 2026-11-26**):

> Não reclassificar como treino alunos de partições reservadas do provedor. Se conflito entre partições ou labels de treino
> indisponíveis, reportar bloqueio em vez de mover alunos ou preencher;

Texto da emenda:

> **Emenda G5.2-R (ADR-0022, 2026-11-26):** "Partições reservadas do provedor" refere-se a estudantes cuja única presença está
> em arquivos reservados do provedor; no SLAM 2018 `en_es` não há tais estudantes (todos aparecem no arquivo `train` do
> provedor). A proibição aplica-se a estudantes: nenhum estudante de validação/teste do projeto pode ser reclassificado como
> treino e nenhum estudante muda de split. Os eventos dos arquivos `dev`/`test` do provedor de estudantes do treino do projeto
> são eventos de treino do `split-v1` (ADR-0014, decisão 1) e mantêm `original_split` como metadado de proveniência. Não se
> alega comparabilidade com o benchmark da competição SLAM 2018. Outcomes de validação/teste do projeto continuam
> inacessíveis fora de fase de avaliação autorizada.

Implementação: protocolo `c064-partition-protocol-v1` (`src/buildarticle/data/c064/g52r/partition.py`, manifesto
`data/manifests/c064_g52r_partition_protocol_v1.json`, status `APPROVED_POLICY_B`). A partição do provedor não define
estratos obrigatórios nem rodada de sensibilidade (a Política C, recomendada pelo agente, não foi adotada). A guarda
`buildarticle.data.c064.outcome_guard` impede qualquer etapa C0.6.4 posterior ao G1 de ler os arquivos de outcome do M1
(`data/interim/slam/exercises`, `data/processed/slam/events`).

# M2/M3 — Registro de bloqueio do treinamento de P

**Registro histórico.** O pesquisador determinou a retomada após este preflight. A decisão de
retomada e a reprodução estão em [M2/M3 — P](p_training_validation_v1_ptbr.md).

## A. Status executivo

**P1 parcial. P2–P5 bloqueadas antes do ajuste.** A autorização do pesquisador em 29/11/2026 foi confirmada na especificação canônica. A execução começou no commit `585d0d50791a22bf1cb3a45644e797214807e260`.

- Autorização do pesquisador: `RESEARCHER_AUTHORIZED`.
- Interpretação contratual registrada pelo pesquisador: `CONTRACTUAL_INTERPRETATION_UNCONFIRMED`.
- Decisão operacional: `BLK-1 — BLOCKED`.

A Política de Uso da Anthropic, vigente desde 12/11/2026, inclui em *Do Not Abuse Our Platform* a cláusula “Use outputs to train an AI model (e.g., ‘model scraping’ or ‘model distillation’) without prior authorization from Anthropic”. O relatório de C2 documenta que a supervisão inclui rótulos assistidos pelo Haiku. A cláusula identifica o uso dos outputs no treinamento e o texto público consultado não traz exceção expressa para pesquisa acadêmica não concorrencial. Para este preflight, tratei a supervisão derivada desses outputs como abrangida pela restrição para fins da regra de parada da própria especificação. A autorização prévia do provedor para esse uso não está documentada.

Fontes: [Política de Uso da Anthropic](https://www.anthropic.com/legal/aup), [aplicabilidade da política ao Claude Code](https://code.claude.com/docs/en/legal-and-compliance), [especificação M2/M3](https://app.notion.com/p/4275ccb50fb881eab04ae484954bd626) e [fechamento C2](c2_closure_ptbr.md).

## B. População experimental

Contagens dos manifestos congelados, reconciliadas por consulta aos stores locais somente em leitura. A interseção dos estudantes de treino e validação foi zero.

| Partição | Estudantes | Snapshots de validação | Observações supervisionadas | Acertos | Erros |
| --- | ---: | ---: | ---: | ---: | ---: |
| PROJECT_TRAIN | 1.815 | — | 1.291.189 | 1.180.945 | 110.244 |
| PROJECT_VALIDATION | 519 | 372.258 | 354.946 | 324.669 | 30.277 |

O manifesto V0 registra 17.312 snapshots de exposição sem alvo H=1 e quatro tentativas excluídas pela quarentena A1. Nenhum alvo foi avaliado nesta execução.

## C–G. Ajuste e análises científicas

- Treinamento global: bloqueado antes do primeiro ajuste. Grade executada: 0 de 27 configurações. Coeficientes, scaler e hiperparâmetros selecionados indisponíveis.
- H=1: Log Loss, Brier Score, Log Loss macro e cobertura de predição indisponíveis para Alpha default, Alpha matched m, Alpha selected, P congelado e P online. Sem previsões associadas, diferenças pareadas, calibração, bootstrap ou estratos estimados.
- Longitudinal: H=3, H=5, H=10, H(P), H_budget e sensibilidades sem execução.
- Adaptação online: sem execução. A documentação local consultada não certifica uma fronteira de lição para o SGD no SLAM. Ver [ADR-0023](adr/ADR-0023-c1-p-feature-vector-without-r.md) e [ADR-0025](adr/ADR-0025-v0-validation-snapshots-and-horizon-order.md).

O índice congelado de V0 confirmou a disponibilidade das janelas abaixo. Cada regra usa as mesmas 354.946 âncoras elegíveis como denominador. As 17.312 exposições sem desfecho primário ficam fora desse denominador.

| H | Ordem | Completas | Ambíguas | Incompletas |
| --- | --- | ---: | ---: | ---: |
| 3 | Refinada | 332.965 | 3.051 | 18.930 |
| 3 | Conservadora | 193.623 | 139.612 | 21.711 |
| 5 | Refinada | 315.802 | 4.428 | 34.716 |
| 5 | Conservadora | 188.645 | 128.812 | 37.489 |
| 10 | Refinada | 283.752 | 5.285 | 65.909 |
| 10 | Conservadora | 161.567 | 125.069 | 68.310 |

## H. Engenharia e integridade

Inspeção em modo somente leitura das interfaces C2 e V0. C2 expõe X na ordem `[alpha, e_star, v, t]` e y separado (1 = erro). V0 isola entradas e outcomes, expõe IDs de snapshot e associa janelas pela identidade do snapshot. Essas verificações de interface não constituem teste de isolamento de uma implementação de P.

O C2 fixa o prior leave-one-student-out para treino e o prior global de treino `0.08538176827714611` para validação. Os valores congelados de preenchimento são `13.706002400960383` segundos para T e `0.14190901230831393` para V indisponível. O ADR-0025 restringe a ordem refinada intra-sessão à avaliação H > 1 e preserva a regra conservadora como sensibilidade.

| Artefato | SHA-256 ou fingerprint lógico |
| --- | --- |
| Split v1 | `6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db` |
| G6.8 / G6.7 | `114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc` |
| G7/P30 | `ab383e9385aae27a19e27840598b3b355329324d3ed6cd2624185c94c53c6457` |
| Contrato C1 | `60473810d307bc07b8a4f70e70c7c378cf3ffb64e3a35aec77d4f3ac2f20c462` |
| C2 integrado | `7c0aedef67999a7b46184060111139d61dc5447e285b213b18ea1e410add7d97` |
| V0 integrado | `da707d31bf3895a385922ae2dbb058f9676b891bc9017bcebe20ef784fc3c9f8` |
| Bundle de fechamento V0 | `6251fd87a1dc78dfe466599960e50fd63de5612fdb29583984ce737420db7d98` |

Os oito hashes físicos fixados por C2 coincidiram com o manifesto. O contrato C1, a política G7/P30 e os fingerprints lógicos de G6.7, C2 (três fingerprints) e V0 (oito fingerprints) foram recalculados e coincidiram com os valores esperados. A máscara P30 contém 22 subjects. O SHA-256 físico do bundle V0 foi confirmado. O cálculo de SHA-256 do CSV de split solicitado foi feito como arquivo opaco, sem interpretar registros. Os artefatos reservados de PROJECT_TEST não foram abertos.

Foram executados 182 testes dos contratos C1, do motor C2, da ordenação V0 e dos snapshots V0, todos aprovados. A suíte completa ficou pendente. Ruff passou em `src`, `tests` e `scripts`. Mypy strict passou em 578 arquivos. `uv lock --check` sofreu timeout ao consultar o wheel `en-core-web-sm` no GitHub. `uv lock --check --offline` passou com 60 pacotes resolvidos.

Espaço livre inicial em C: 5.031.305.216 bytes. Custo de inferência externa: US$ 0. Tempo de ajuste e pico de memória de P indisponíveis porque nenhum ajuste foi iniciado.

## I. Consultoria independente

**BLOCKED** é o status operacional da etapa. O parecer consultivo previsto após a implementação não foi iniciado.

## J. Interpretação científica

As oito perguntas científicas permanecem em aberto. Este preflight não fornece estimativas de superioridade sobre Alpha, magnitude, calibração, desempenho por histórico ou subject, contribuição dos atributos, validade longitudinal ou prontidão para teste reservado.

## K. Entrega e condição de retomada

Este registro documenta o preflight parcial e a evidência de bloqueio. Modelo, manifesto de modelo, configuração executável congelada, métricas, figuras, parecer e bundle científico não foram produzidos. Para retomar o protocolo congelado, é necessária autorização documentada da Anthropic que cubra a supervisão derivada de Haiku ou documentação contratual aplicável que estabeleça a permissão para esse uso. Uma mudança de supervisão exigiria decisão científica separada.

- `P GLOBAL TRAINING BLOCKED`
- `P H=1 VALIDATION NOT RUN`
- `P LONGITUDINAL VALIDATION NOT RUN`
- `P ONLINE ADAPTATION NOT RUN`
- `P MODEL NOT FROZEN`
- `PROJECT_TEST NOT ACCESSED`

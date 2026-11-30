# Relatório de execução paralela — piloto longitudinal de dois perfis

Coordenador: sessão principal (integração, contratos, commits, freeze, execução L4). Base `f3c3976`.

## Workstreams, agentes e propriedade de arquivos

Os workstreams W1–W7 rodaram **de fato em paralelo**: sete subagentes `general-purpose` foram disparados em segundo plano na mesma mensagem, em 2026-11-30T05:59:46Z, depois do commit dos contratos `de39435`. Não houve worktrees isolados, porque o disco tinha 2,1 GB livres e cada worktree exigiria uma `.venv` própria com spaCy. O isolamento foi feito por fronteiras de módulo não sobrepostas (`docs/longitudinal/workstreams.md`). Só o coordenador fazia commits, um por workstream.

| Stream | Arquivos próprios (resumo) | Duração do agente | Commit de integração | Testes |
|---|---|---:|---|---:|
| W4 Jev | `adapters/jev_adapter.py` | 491 s | `5221393` | 38 |
| W3 P | `adapters/p_adapter.py`, `scripts/lp_p_verify.py` | 520 s | `8c30dc9` | 22 |
| W5 Qwen | `adapters/qwen_adapter.py` | 600 s | `744a12d` | 45 |
| W1 STAPLE/amostragem/correção | `staple.py`, `sampler.py`, `correction.py`, `scripts/lp_staple_inventory.py` | 703 s | `ae6b5e8` | 44 |
| W2 simulador | `simulator/*`, `profiles_v1.json`, `.claude/agents/lp-student-simulator.md` | 743 s | `d0dffa3` | 31 |
| W7 avaliação | `evaluation.py`, `figures.py`, `scripts/lp_evaluate.py` | 784 s | `262b8de` | 26 |
| W6+W8 engine/histórico/ledger | `history.py`, `engine.py`, `ledger.py`, `mock_providers.py`, `scripts/lp_run.py` | 1.139 s | `3a67756` | 41 |
| W9 QA independente | `scripts/lp_independent_qa.py`, `tests/longitudinal/test_w9_*` | ver seção QA | — | — |

A soma do trabalho dos agentes W1–W7 foi de ~4.980 s (83 min), concluídos em ~19 min de relógio. A concorrência efetiva ficou em ~4,4×. A espera dominante foi W6+W8.

Pedidos de mudança de interface foram tratados apenas pelo coordenador. Vieram de W4/W5 (rótulo do perfil exposto no histórico → `student_alias`), de W1/W6 (tags públicas apenas elegíveis), de W2/W6 (Protocol `LessonSimulator` mantido em `engine.py`) e de W6 (factories → `wiring.py` do coordenador). Nenhum agente editou `contracts.py`.

## Barreiras e caminho crítico

1. Contratos `lp-contracts-v1` (coordenador), seguidos do disparo simultâneo de W1–W7.
2. Integração incremental por chegada (commits às 03:07–03:26 -0300). Mensagem a W6 durante a execução: tags elegíveis e alias.
3. Barreira L1: `wiring.py`, depois smoke mock L2a com os componentes reais.
4. L2b ao vivo, com as correções SF-1 a SF-5, seguido do freeze L3 (`cbb1a66`).
5. L4 geração: as duas trajetórias avançaram **em paralelo**, um subagente Haiku por perfil e por dia, com 2 chamadas simultâneas por dia. Barreira causal diária: ingestão, correção e anexação atômica antes da requisição do dia seguinte. Foram 100 lições em 18,7 min (06:54:53Z → 07:13:33Z).
6. L4 replay: as duas trajetórias rodaram em paralelo (`--trajectory-workers 2`), com os 3 adapters concorrentes por dia (`P=1, JEV=2, QWEN=2`) sobre o mesmo snapshot imutável. Cada registro foi persistido antes da associação aos outcomes do dia.
7. L5: W9 (QA independente) rodou em paralelo ao replay; em seguida vieram análise, revisão de consultoria e bundle.

Caminho crítico: W6+W8 → wiring/L2 → L3 → geração sequencial de 50 dias (dependência causal do estado do simulador) → replay (latência do Qwen de ~10–15 s/dia) → QA → consultoria.

## Incidentes ligados à concorrência

- Re-execução de snapshot com chaves de ledger determinísticas: colisão de chave (SF-5), corrigida com nonce por chamada. Nenhum gasto duplicado, porque o ledger recusou a reserva antes do envio.
- Nenhum 429 nem incidente de rate limit foi observado nos provedores durante o smoke. Os números do L4 estão no ledger e na análise.
- A suíte completa de testes ultrapassou uma vez o timeout de 120 s do shell enquanto outros processos rodavam. Ela foi reexecutada isoladamente, com 247 testes aprovados.

## O que NÃO foi paralelizado (e por quê)

- Os dias de uma mesma trajetória: o estado do simulador do dia d+1 depende dos outcomes corrigidos do dia d.
- Os commits: um único coordenador, para evitar merges concorrentes descontrolados.
- Os worktrees isolados, por causa da restrição de disco.

# C0.5.1 — Protocolo controlado Jev

A comparação preserva a taxonomia `pedagogical-c0.5-provisional-v1`, o modelo `jev-1.14.0`, o split, os hashes C0 e os resultados originais `c0.5-jev-noul-v1`. A versão nova é `c0.5.1-jev-noul-v2`. O V2 operacionaliza competência observável na tarefa. A identificação da intenção curricular original está fora do alcance dos dados disponíveis. [Especificação M1.1](https://app.notion.com/p/4205ccb50fb881a2b2eadc1ea75cfdd5)

## Decisão congelada

| Condição isenta de dados do aluno | Saída |
|---|---|
| Sem hash classificável C0 | `insufficient_source_evidence`, sem requisição |
| Algum subject com Noul ≥ 0,70 | `classified`, todas as tags que atingiram 0,70 |
| Todos os subjects com Noul ≤ 0,30 | `no_applicable_subject`, persistido como `abstained` |
| Sem tag positiva e algum Noul acima de 0,30 | `ambiguous_requires_review`, persistido como `needs_review` |
| Uma tag positiva e todas as concorrentes ≤ 0,30 | Subject operacional único |
| Múltiplas tags ou concorrente indeterminada | Tags preservadas, subject operacional ausente |

O V1 pergunta suficiência semântica separadamente, usa esse escore como veto e escolhe o maior score entre tags aceitas. O V2 aplica a elegibilidade factual do C0 e pergunta se cada competência é exercitada ou avaliável na direção/modalidade da tarefa, com as definições, critérios e exemplos do mesmo catálogo. Os limiares são regras exploratórias por pergunta. A atribuição única exige dominância lógica pela regra acima. O provedor fornece scores Noul e uso. Justificativas textuais e trechos explicativos de evidência ficam ausentes. [Noul](https://docs.typesafe.ai/primitives/noul)

## Seleção anterior à inferência

1. Itens antigos. Até cinco pares exatos de modalidade, alternando trilhas por hash. Em seguida, até seis itens por estrato de V1, alternando trilhas. Estratos de controle incluem uma tag, várias tags, insuficiência com enunciado curto, outra insuficiência e ausência de subject claro. O estrato de uma tag é um controle operacional com evidência escrita disponível. A clareza pedagógica exige revisão.
2. Estudantes novos. Pareamento guloso por distância de comprimento relativo mais diferenças nas proporções de escuta e seleção de tokens. Faixas de 12–120 tentativas, mínimo de oito itens classificáveis, dois dias relativos distintos e duas sessões. Cinco estudantes por trilha, da interseção dos dois treinos. Exclusão dos grupos de pessoa anteriores, desempate por SHA-256 com semente 20261123. A auditoria confirma 20 pessoas distintas somando as duas coortes.
3. Itens novos. Alternância determinística entre estratos de trilha, modalidade e enunciado de até duas palavras. Seleção por hash dentro do estrato. Cap de 35 candidatos, com interrupção antes do primeiro par que excederia a reserva. Custos de V1 existentes são reaproveitados ao calcular a reserva.
4. Revisão humana. Até 25 casos antigos estratificados e até 25 novos, com aliases e ordenação independentes da apresentação por coorte. O CSV cego omite rótulos, scores, motivos, resultados de aluno e grupo de comparação. As células humanas ficam em branco, e uma reexecução preserva o arquivo caso a revisão já tenha começado.

As métricas usam somente pares completos e denominadores idênticos dentro de cada coorte e trilha. A cobertura de evento usa o subject operacional e pondera cada ocorrência daquele subconjunto. São métricas descritivas das amostras, com risco de enriquecimento em casos difíceis no conjunto antigo. A equivalência entre modalidades exige igualdade de todos os outros campos canônicos. O relatório preserva as coortes separadas quando há hashes compartilhados.

## Execução

```powershell
uv run python -m buildarticle.data c051-pilot
uv run python scripts/audit_c051.py
```

A execução paga requer aprovação expressa do plano antes de usar `--approved-plan <fingerprint>` com `uv run --env-file .env`. O plano fixa os hashes dos payloads. As reservas C0.5.1 usam o mesmo código transacional do C0.5, com ledger e teto próprios. Uma falha com cobrança incerta interrompe a execução. V1 antigo permanece no ledger original. V1 ausente e V2 deste experimento passam pelo ledger novo. Há zero retries. [Preço e limite oficiais](https://docs.typesafe.ai/models)

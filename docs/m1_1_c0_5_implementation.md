# M1.1 C0.5 — Micropiloto Jev e smoke tests causais

O C0.5 é um teste de integração. A taxonomia `pedagogical-c0.5-provisional-v1` vale somente para o protocolo exploratório `c0.5-jev-noul-v1`. A identidade `item-v1`, os hashes, o split e a montagem M1 são reutilizados. O experimento trabalha com um lote congelado de dez históricos SLAM. [Especificação do C0.5](https://app.notion.com/p/4205ccb50fb881a2b2eadc1ea75cfdd5) · [Arquitetura científica](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e)

## Amostra e evidência

O filtro usa a interseção de estudantes `train` da pesquisa com tentativas da partição oficial `train` da fonte. A menor história observada tinha 40 tentativas em `en_es` e 31 em `fr_en`. Entre histórias completas da partição de origem com 12–120 tentativas, ao menos oito hashes classificáveis, dois dias de calendário relativo e duas sessões, o procedimento escolhe as cinco menores em cada trilha. Empates usam SHA-256 da semente fixa `20261122` e da referência M1. A regra usa contagens, tempos e evidência C0. Os resultados são reconciliados depois da seleção. A trilha `es_en` fica de fora devido ao `train` oficial ausente.

O conjunto congelado descreve a janela do treino oficial de cada aluno da amostra. A ligação ao cache C0 usa o ID de tentativa e confere digest, linha e ID nativo. Os CSVs usam aliases locais sequenciais, UTF-8 e arrays JSON em células. Escuta sem áudio aparece com evidência parcial e hash canônico vazio. Os arquivos locais incluem histórico, resultados e frases do corpus, com acesso reservado à revisão de pesquisa. [Decisão de identidade do C0](adr/ADR-0015-c0-observed-task-identity.md)

## Jev e orçamento

A integração HTTP segue a skill TypeSafe na raiz e o OpenAPI. Usa `POST /v1/systemone`, chave da API via header Bearer, modelo fixo `jev-1.14.0`, uma Noul por categoria e uma Noul de suficiência. O estado contém apenas direção, modalidade, enunciado, referência e contexto canônico. Respostas precisam devolver a versão fixada, os IDs exatos de perguntas, probabilidades finitas e usage válido. Aplica-se o limiar exploratório de 0,7 tanto à suficiência quanto a cada tag. Entre as tags positivas, a mais bem pontuada fornece `offline_training_subject`, com desempate lexical. Os scores são julgamentos do Jev sobre a evidência de cada categoria. A calibração para esta tarefa é desconhecida. Os resultados classificados ficam marcados como não revisados para uso restrito ao C0.5. [Contrato oficial](https://docs.typesafe.ai/api/system-one) · [Noul](https://docs.typesafe.ai/primitives/noul)

O dry-run fixa os hashes dos requests, o modelo e o catálogo. O SQLite vincula a autorização àquele plano. Cada chamada nominal tem uma reserva de 65.536 tokens de entrada a US$ 0,042 por milhão. Essa margem cobre o limite padrão publicado de 64k inteiro. O SDK não é usado, o transporte desabilita retries e só envia texto pelo endpoint oficial fixo. A contabilidade reserva o máximo antes da chamada e reconcilia tokens informados. Timeout ou erro após envio conserva o limite reservado e interrompe o lote. Uso confirmado e resultado ficam auditáveis por hash do corpo de resposta, ID do provedor e julgamentos validados. A chave vem de `.env` via `uv --env-file`. [Preços e limites](https://docs.typesafe.ai/models) · [Erros do provedor](https://docs.typesafe.ai/api/errors)

## Reprodução

```powershell
uv run python -m buildarticle.data c0-5-pilot
uv run --env-file .env python -m buildarticle.data c0-5-pilot --live --limit 1
uv run --env-file .env python -m buildarticle.data c0-5-pilot --live
uv run python scripts/run_c05_smoke.py
uv run python scripts/audit_c05.py
```

As duas invocações `--live` exigem autorização financeira. A primeira prova usa um único candidato do plano. Um rerun com o lote atendido reexporta os resultados. O diretório `data/processed/m1_1_c0_5/` guarda amostra congelada, corpo do dry-run, resultados e manifesto de execução locais. Para executar os modelos, foi instalada a distribuição descartável `torch==2.7.1+cu118` pelo índice oficial PyTorch e `numpy==2.2.6`. A opção `--cpu` permite repetir o smoke test em CPU com PyTorch. Essas dependências ficam no ambiente do experimento. [Instalação do PyTorch](https://pytorch.org/get-started/locally/)

## Supervisionamento causal

A regressão implementa `[α,E*,T,V,R]` com tempo relativo em dias. Usa força de prior 5, meia-vida de 7 dias e alternância bruta de acertos/erros. T é a média de tempos passados válidos do subject ou a mediana de treino. R mede a diferença de α no último fechamento de sessão passada em que houve prática do subject. Sessão registrada no SLAM é a aproximação explícita de lição para este smoke test. A taxa de erro a priori e a mediana vêm de alunos do mesmo treino com mais de 120 tentativas oficiais. Essa coorte é disjunta da amostra e sua composição favorece históricos longos. Atributos usam somente tentativas elegíveis com `days` estritamente inferior ao da consulta. A regra exclui empates de tempo e preserva os empates no CSV.

O Transformer usa janelas de até 15 observações prévias do mesmo estudante mais uma consulta de subject. O token da consulta leva o subject e intervalo passado. O código de outcome e o tempo de resposta são ausentes nesse token. Outcomes históricos, tempo decorrido, duração histórica e máscara de duração ausente entram só nos tokens passados. Padding à direita, máscara causal triangular e validação por alteração de token futuro protegem o caminho de predição. As perdas são de treino in-sample e verificam integridade de forward/backward. Pesos são descartados ao finalizar.

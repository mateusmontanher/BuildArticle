# P experimental — PT1 e preparação de PT2

A especificação final fixa seis configurações logísticas com os regimes congelado e online, mais Alpha sem transformação. O [protocolo](https://app.notion.com/p/4285ccb50fb881c2bc06e4c3d11567f6) exige aprovação formal do proxy de atualização e acesso reservado somente depois de PT3. A autorização e a interpretação contratual do marco anterior permanecem registradas como `RESEARCHER_AUTHORIZED` e `CONTRACTUAL_INTERPRETATION_UNCONFIRMED`.

## Reprodução da etapa autorizada

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$run = 'runs/p-experimental-reproduction'
.venv/Scripts/python scripts/p_experimental.py $run
.venv/Scripts/python scripts/p_online_validation.py $run
.venv/Scripts/python scripts/p_integrity.py "$run/integrity.json"
```

O primeiro comando Python ajusta exatamente DROP_A, DROP_E, DROP_V, DROP_T e A_ONLY, e produz resultados de desenvolvimento. O FULL vem do checkpoint original, verificado por SHA-256. Todos os ajustes usam o mesmo solver Newton, o mesmo C e a mesma população C2 do FULL. O segundo comando Python executa os casos sintéticos de replay. Os artefatos experimentais ficam em `runs` com acesso local restrito.

Na validação, a janela temporal começa na primeira tentativa observada com coordenada temporal no ledger. Os contrastes congelados usam as mesmas âncoras H=1. `DROP − FULL` positivo indica que a remoção piorou a perda. Os intervalos são nominais, pareados por estudante, e descrevem a validação complementar. A regra de multiplicidade para eventual teste está na configuração experimental.

## Gates

- **Replay real em validação.** Exige decisão registrada aprovando uma atualização SGD por estudante e dia exato após observação dos desfechos do lote. O script de seleção verifica essa decisão antes de abrir as entradas para replay.
- **PT3.** Exige os nove resultados online de validação, seus checkpoints, a decisão sobre a unidade causal, a configuração congelada, a checagem de integridade e um manifesto com data e hash.
- **PROJECT_TEST.** Exige PT3 e autorização explícita de processamento dos desfechos reservados. A autorização V0 é específica de PROJECT_VALIDATION. Novos caches devem ficar separados e novas chamadas externas requerem autorização própria.

O replay sintético exercita projeção pré-lote, isolamento de clones, atualização única, penalização centrada no checkpoint, intercepto livre, ausência de atualização em lotes sem supervisão, rollback e retomada. A existência desse QA não estabelece que a adaptação melhore as previsões. A preparação do teste, o replay reservado, a agregação de modelos individuais e o fechamento científico têm etapas próprias após os gates.

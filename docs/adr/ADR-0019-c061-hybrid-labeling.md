# ADR-0019 — Rotulagem híbrida (C0.6.1): Haiku primário, Jev V3 verificador seletivo, Sonnet adjudicador

**Status:** adotado como candidato provisório em 23/11/2026. Estende o ADR-0018 sem substituí-lo. Taxonomia `pedagogical-hierarchical-c0.5.2-v1` **inalterada**. Gasto novo: US$ 0,00; nenhuma chamada Jev nova.

## Contexto

O C0.6 mostrou cobertura alta do Haiku v2, mas reprodutibilidade baixa de conjuntos de tags (23/65 idênticos no retest) e uma redução de 32.558 hashes para 22.484 chaves de conteúdo ainda não auditada. O Jev V3 (cache de 355 itens) é um verificador independente barato (≈ US$ 0,000235 por item faturado), mas não é referência de verdade.

## Decisão

1. **G0:** auditar a chave de conteúdo de forma exaustiva contra os payloads canônicos (leitura apenas). Merge válido só se os grupos diferirem exclusivamente em `exercise_type` (`reverse_tap` × `reverse_translate`) e a taxonomia não tiver subdomínio dependente de modalidade. Resultado: 10.074 merges válidos, 0 inválidos, 0 não resolvidos.
2. **G1:** segundo passe independente `full-v2-pass2` sobre as 200 chaves já rotuladas, mesmas entradas e instruções v2, shards re-sorteados, sem sobrescrever o passe 1.
3. **G2:** roteamento determinístico `c061-routing-v1` (sinais duros/brandos de risco) mais controle aleatório estratificado com probabilidade registrada. A configuração é hasheada e congelada antes de qualquer comparação com Jev; o código se recusa a comparar sem o arquivo congelado.
4. **G3:** Jev V3 só por cache, com verificação da chave de classificação (versões/protocolo); V4 e flat nunca entram como V3. Qualquer execução paga exige plano com fingerprint, teto duro e aprovação escrita; o pacote não contém caminho de código capaz de emitir requisição.
5. **Consolidação:** estados de revisão por tag (`provisional_single_model`, `interpass_stable`, `cross_model_corroborated`, `disputed`, `adjudicated_provisional`, `unresolved`) separados de `classification_status`. Sem união, interseção ou voto automáticos. Veredictos do Sonnet vêm de arquivo explícito, são adjudicação por IA e nunca `human_gold`.

## Alternativas descartadas

Chamar o Jev em todos os itens (custo e circularidade); roteador ajustado depois de ver o Jev (invalida a avaliação); usar V4 como verificador padrão (sem melhoria comprovada); impor interseção/união (esconde divergência).

## Consequências

Concordância entre modelos continua não sendo acurácia. O roteador separa gravidade de divergência, mas não a sua presença, e com dois passes é pouco seletivo. Só 4/200 chaves de produção têm Jev em cache; avaliar o roteador em amostra aleatória exige um piloto pago pequeno e aprovado. Escalar o corpus (G4) continua bloqueado até haver essa evidência e anotação humana cega.

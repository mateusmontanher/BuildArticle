# G7.3 — Compatibilidade STAPLE e capacidade do banco

Estado `PROPOSED_NOT_FROZEN`. A [matriz dos 38 subjects](c064_g7_bank_compatibility.csv) registra os cinco eixos, as contagens, as razões por subject e as limitações do crosswalk. O [script de recomputação](../../scripts/g7_bank.py) imprime somente agregados e fingerprints de arquivos.

## Fontes e reconciliação

O cálculo usa chaves e rótulos source-only do índice A2. A exportação em escala preservou as 5.000 chaves e 5.000 exercícios canônicos A2, com correspondência um a um. Seus status ou conjuntos de rótulos divergem da versão vigente em 109 chaves. A leitura imutável da projeção A2 primária validada do store congelado aplicou os rótulos vigentes em memória sobre as mesmas identidades canônicas. As 38 contagens resultantes coincidem com G6.8. No A1, conferido para reconciliação dos insumos, as 5.098 chaves e os 9.581 exercícios também mantiveram suas identidades, com 35 chaves divergentes de rótulo ou status.

Os fingerprints completos dos registros vigentes e conjuntos de subjects A1 e A2 foram recalculados contra o [manifesto G5.2-R](../manifests/c064_g52r_preliminary_eligibility_policy_v1.json). O SHA-256 físico do store foi verificado contra os manifests G5.2-R e G6.8. O crosswalk foi conferido contra o [manifesto da taxonomia](../taxonomy/c064-shared-es-en-v2.1/taxonomy_manifest.json) e a matriz canônica G7.0. Os SHA-256 das exportações locais em escala são:

| Exportação | SHA-256 |
| --- | --- |
| A1 prompt | `1da21aae5dd1db0bf89edf34671d8445d9f02d915d400699a8fd152c316194ee` |
| A1 item | `520ee51489d83d507a938ef5eb9d86b64b9240370cb16f2d89be0d41d106e7f7` |
| A2 prompt | `ea1eb98bf99d9606add79100ffdbcc697a65ea06f9049f27556e0dc17645af06` |
| A2 item | `74589f92fd1dfd0a490b807bbf09e7c485a7a9085b3997bb3dbd4b2ddc4eb7a1` |

## Denominadores e eixos

O cenário B intermediário exige pelo menos 100 estudantes SLAM, cada um com pelo menos 5 exposições source-only ao subject em pelo menos 3 dias ativos. O limiar de 25 se refere a exercícios canônicos STAPLE e o gate semântico bloqueia `SEMANTIC_REVIEW_REQUIRED`. A triagem G7 propõe pelo menos 25 chaves canônicas de enunciado A2 validadas. Os dois denominadores do banco coincidem neste recorte pela correspondência um a um. A regra longitudinal 100/5/3 continua distinta dos seis mínimos de supervisão G7.

| Eixo | Subjects | Regra da proposta |
| --- | ---: | --- |
| `TRAIN_PRIMARY` | 22 | Candidato preliminar de treino G5.2-R, seis mínimos de P30 e fora de NP5 |
| `TRAIN_EXPLORATORY` | 4 | Passa os seis mínimos E30, está fora de P30 e permanece sob revisão |
| `BANK_AVAILABLE` | 32 | Aplicável em inglês, pelo menos 25 chaves A2 validadas e sem bloqueio semântico STAPLE |
| `DEMO_ELIGIBLE` | 21 | P30, crosswalk aceito e capacidade source-only para o banco proposto |
| `EVALUATION_CANDIDATE` | 22 | P30 e candidatura preliminar de avaliação G5.2-R, sujeita ao protocolo futuro e aos dados reservados |

O crosswalk aceita `yes` e `yes_with_limitations`. Para `conditional_on_corpus_support`, a candidatura compartilhada aprovada em G5.2-R documenta atendimento dessa condição. `attributive_adjective` conserva 618 chaves validadas e disponibilidade de banco. A exclusão explícita do vocabulário compartilhado mantém a sua demonstração inelegível em P30 e E30.

## Cobertura e limitações pedagógicas

P30 cobre 4.981/5.000 chaves na união dos subjects de demonstração. Há uma alocação sem repetição de 168/168 vagas em chaves distintas, considerando cinco vagas de revisão e três de introdução por subject. Se a emenda E30 fosse aprovada, o recorte alcançaria 25 subjects e 200/200 vagas, com a mesma cobertura de 4.981 chaves. O teste de alocação só considera pertencimento do rótulo à chave e descarta as alocações.

Apenas quatro subjects de demonstração possuem pelo menos oito chaves com rótulo único em ambos os cenários. A matriz explicita a contagem de chaves com um rótulo e de chaves multilabel. O banco pode sustentar a seleção sem repetir chaves, mas a revisão pedagógica precisará confirmar se cada item elicita a construção-alvo em português, se há interferência de outros subjects e se há diversidade suficiente para sessões sucessivas. O crosswalk descreve correspondência conceitual espanhol–inglês. As anotações A2 descrevem o enunciado inglês do banco inglês–português. Dessa evidência não se segue equivalência de elicitação entre as línguas, validação humana, dificuldade, calibração ou eficácia. O STAPLE fornece chaves do banco e nenhuma medida de histórico de estudantes ou outcomes.

As quatro candidaturas extras possuem banco e ficam abaixo do mínimo longitudinal original de 100 estudantes em G5.2-R.

| Subject | Chaves A2 | Estudantes que atendem 5 exposições em 3 dias no G5.2-R | Limitação relevante |
| --- | ---: | ---: | --- |
| `connectors` | 164 | 65 | Fronteira com complementizadores |
| `modal_verbs` | 369 | 84 | Alinhamento parcial dos inventários formais de modalidade |
| `comparison_degree` | 183 | 3 | Diagnóstico de grau depende de evidência comparativa explícita |
| `present_perfect` | 228 | 18 | Construção formal comparável com distribuição de uso diferente |

O caso `passive_voice` permanece disponível apenas no banco, com a ambiguidade estativa/eventiva registrada em G4. As flags `MINOR_CONCERNS` e a natureza `AI_ASSISTED_ONLY` permanecem como limitações do diagnóstico. A distribuição de conteúdo do banco fica sujeita às condições da licença CC BY-NC 4.0 verificadas na G3.1-FC. Esta entrega contém contagens e metadados de classificação.

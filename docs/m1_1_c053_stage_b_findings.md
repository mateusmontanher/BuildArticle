### Conclusões científicas — Stage B (V3 × V4, 201 itens, resultados reais)

**Veredito: comparação inconclusiva.** A evidência não mostra benefício líquido do spaCy, não mostra dano líquido e não permite separar o efeito do spaCy do ruído de decisão do Jev. Não há referência humana, portanto nada aqui mede precisão pedagógica.

**Fatos observados (descritivos).**

- Execução: 201 itens, 381 requisições (201 de domínio e 180 de subdomínio), 0 falhas, 0 cobrança incerta, US$ 0,0734 de US$ 0,15 autorizados (esperado US$ 0,0648; limite pessimista US$ 0,1460). V3 custou US$ 0,0479 nos mesmos itens.
- Cobertura de classificação idêntica: 129/201 (64,2%) nos dois protocolos. Ganhos e perdas empatam (11 × 11). Ambíguos 56 → 63; fora da taxonomia 16 → 9; itens multilabel 47 → 40.
- Entre os 118 itens classificados nos dois protocolos, 69 (58,5%) mantêm exatamente as mesmas tags; 20 perdem tags, 12 ganham, 8 se sobrepõem parcialmente e 9 ficam disjuntos. V4 adiciona 47 ocorrências de tag e remove 62.
- SLAM: classificados 81 → 86 de 151; STAPLE: 48 → 43 de 50, com 35 de 50 conjuntos de tags alterados e média de tags por item classificado 1,94 → 1,54.

**H1 (spaCy melhora consistência/defensabilidade).** Não demonstrada. A cobertura não muda. Dos 11 itens recuperados (2 de fora da taxonomia, 9 de ambíguos), 8 receberam `pronouns.subject_pronouns` (5) ou `verb_forms.person_number_agreement` (3), exatamente as categorias que espelham as features que o spaCy expõe (PRON nsubj, Pessoa/Número). Em itens SLAM com PRON nsubj, `subject_pronouns` foi de 1 para 8 tags; nos itens sem PRON nsubj ficou em 0 → 0. Isso é compatível com ganho real de evidência, mas também com viés de presença de feature; os dados não distinguem. A consistência entre modalidades (mesma evidência, atividade diferente) piorou de 15/16 para 13/16 pares, e "Which one? → Laquelle" recebeu resultados diferentes (`slam-008` classified, `slam-176` fora da taxonomia) com análise spaCy idêntica. Regressões: 11 itens classificados no V3 viraram ambíguos (5 SLAM, 6 STAPLE); três dos cinco SLAM estavam no limite (Noul de subdomínio 0,71 no V3, 0,63–0,69 no V4), então parte é sensibilidade ao limiar, não erro do spaCy.

**H2 (robustez multilíngue).** Sem evidência clara. `es→en`: 37 → 41 classificados de 89; `en→fr`: 44 → 45 de 62; `en→pt` (STAPLE): 48 → 43 de 50. Erros reais do spaCy aparecem em ES/FR/PT (ex.: "Buena pregunta" analisado como PROPN + VERB; lema "possuerer" em português), e o V4 caiu justamente em itens curtos desse tipo. A hipótese de menor viés anglocêntrico não pôde ser testada sem anotação humana.

**H3 (agrupamento morfossintático).** Sem suporte conclusivo. Dos 16 itens rejeitados pelo V3, 2 foram classificados, 7 viraram ambíguos e 7 continuam fora da taxonomia; a suspeita offline de que muitos correspondiam a categorias existentes foi confirmada só em 12,5% dos casos. Grupos estruturais que permaneceram fora da taxonomia (ex.: 3 itens de palavras coordenadas soltas, "Adentro y afuera" ×2 e "Filete, lechuga y tomate") sugerem lacunas candidatas, mas isso é hipótese para revisão humana. O grupo estrutural de 5 frases copulares com adjetivo ("El hotel es grande") ficou 4 ambíguo e 1 classificado. O grande grupo genérico de 77 itens do pool exploratório não corresponde a uma competência. Nenhum cluster foi promovido.

**Possíveis defeitos a investigar antes de C1 (hipóteses, não provadas).** (1) O STAPLE analisa uma única referência designada por regra alheia à competência, e o V4 reduziu as tags nesse dataset; a relação causal não foi testada. (2) Textos curtos recebem anotações espúrias do `sm`, sem indicador de confiança no estado. (3) O desenho não tinha controle nulo para ruído de decisão.

**Recomendação: declarar a comparação inconclusiva e obter a evidência mínima abaixo antes de qualquer C1.**

1. Controle de ruído (nova autorização, ≈ US$ 0,05–0,07): repetir o V3, ou o V4 com análise placebo de mesmo tamanho, nos mesmos 201 itens, para estimar a taxa de mudança sem efeito do spaCy.
2. Anotação humana cega independente dos 60 itens do arquivo de revisão e dos itens com mudança de status, com concordância entre anotadores, para comparar V3 e V4 com referência.
3. Ablação do viés de presença de feature para `pronouns.subject_pronouns` e `verb_forms.person_number_agreement`.

Não há base para manter V4 em lugar de V3, nem para descartá-lo. C1 e C2 continuam pendentes e M1 continua parcial.

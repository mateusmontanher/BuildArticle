# ruff: noqa: E501
"""Relatório principal (pt-BR) do C0.6.2: todos os números vêm dos dados armazenados."""

import csv
from statistics import mean
from typing import Any

from buildarticle.data.c062 import analysis as A
from buildarticle.data.c062 import execute as ex
from buildarticle.data.c062.reports import SRC, md_table, pct, sh

# interpretação curta (pt-BR) por caso; os fatos do item vêm de diagnostic_cases.md
PT = {
    "C000095": (
        "Concordância total e ambas as tags confirmadas pela referência (abaixo de; da = de+a). Não discrimina estratégias.",
        "Concordância não é correção.",
        "Contração deveria ser rótulo independente quando o locativo já é rotulado?",
    ),
    "C000141": (
        "es>en: as três fontes propõem verb_governed ('know about'); suportada.",
        "Concordância concentrada em itens curtos de uma só competência.",
        "Itens de competência única são uma fatia trivialmente fácil?",
    ),
    "C000092": (
        "es>en futuro: concordância total; o artefato de tiles ('ll) não enganou ninguém.",
        "Efeito de tokenização em outros itens não medido.",
        "Reunir os tokens antes de rotular reverse_tap?",
    ),
    "C000196": (
        "Haiku-1: artigos+cópula; Haiku-2: possessivos+cópula; Jev corrobora só o possessivo. As três tags são suportadas. S1 fica só com a cópula; S4 deixa final=possessivo e envia cópula e artigos a 'disputed' (Jev rejeitou explicitamente).",
        "A rejeição explícita do Jev contradiz o texto da taxonomia (contraste ser/estar).",
        "Quando o Jev rejeita explicitamente uma tag Haiku-estável apoiada pela regra, em quem confiar?",
    ),
    "C000154": (
        "Passes Haiku concordam só na cópula; GNA só no passe 1; artigos no passe 2 e no Jev. Todas suportadas; toda estratégia perde ao menos uma (S1 fica com a cópula; S4 com artigos).",
        "Ser/estar em identidade é exercido fracamente.",
        "copula_auxiliary_selection vale quando só um verbo é gramatical?",
    ),
    "C000075": (
        "'cleaned' → 'lavava' (imperfeito). Haiku-2 propõe past_imperfective (suportada); o Jev propõe past_simple, que exige a forma perfectiva — contradiz a referência. S5 devolveria a tag insuportada.",
        "Um humano poderia julgar pelo tempo da fonte.",
        "A tag segue o tempo da fonte ou da referência-alvo?",
    ),
    "C000021": (
        "Cada passe Haiku viu uma parte; interseção vazia (S1 irresolvido). Jev corrobora só a cópula. Todas as tags propostas são suportadas: aqui a união se aproxima mais da adjudicação.",
        "A referência usa 'estão' onde se esperaria 'são'.",
        "Como interpretar a instabilidade quando cada passe é plausível?",
    ),
    "C000018": (
        "Haiku-estável: present_simple e contração 'na'. O Jev acrescenta numbers_dates_time e place_time_direction, suportadas. S1 e S4-final as omitem; Jev-first devolve as quatro.",
        "place_time_direction e a contração descrevem a mesma palavra.",
        "O Jev acrescenta competências reais ou uma segunda descrição do mesmo token?",
    ),
    "C000121": (
        "O Jev acrescenta GNA (suportada) e plural_formation (insuportada: não há substantivo plural). S3 no limiar 1 e S5 incluem a tag insuportada.",
        "Um exemplo apenas.",
        "O Noul de plural_formation dispara com concordância de modificadores?",
    ),
    "C000150": (
        "O Jev propõe place_time_direction e contração, mas a referência não tem preposição ('a' é artigo): ambas insuportadas. present_progressive é irresolvida (fonte progressiva, alvo presente simples).",
        "O escopo pt lista estar+gerúndio / estar a+infinitivo, não o presente simples.",
        "Fonte progressiva com alvo no presente simples recebe present_progressive?",
    ),
    "C000135": (
        "Os dois passes propõem formal_informal_address ('You' → tu/vous), suportada; o Jev nunca a propõe. S5 (Jev-first) a perde.",
        "O Noul de domínio pronomes do Jev é > 0,80, mas o Choice não o selecionou.",
        "Jev-first é aceitável se descarta competências Haiku-estáveis?",
    ),
    "C000149": (
        "Os dois passes propõem a contração 'no' (em+o), suportada. O Jev propõe só subject_pronouns (fraca) embora seu Noul de preposições seja 0,82. S4-final fica vazio; S5 devolve a tag fraca.",
        "subject_pronouns sobre pronome explícito é evidência fraca.",
        "Uma tag Jev fraca deve superar uma tag Haiku-estável forte?",
    ),
    "C000157": (
        "'are reading' → 'Ils lisent'. Haiku-1: present_simple; Haiku-2: present_progressive; Jev: PNA. O escopo da taxonomia lista o presente do francês como progressivo; present_simple exclui progressivos.",
        "As três fontes divergem entre si; S1 irresolvido e S4 sem tag final.",
        "A taxonomia deve dizer como rotular prompt progressivo com alvo no presente?",
    ),
    "C000200": (
        "A união Haiku contém present_simple e present_progressive para o mesmo verbo 'prend' (par conditionally_conflicting); a adjudicação aceita o progressivo e rejeita present_simple.",
        "A regra de compatibilidade é exploratória e in-sample.",
        "Uma regra pode vetar uma das tags ou só sinalizar?",
    ),
    "C000042": (
        "O Jev deixa o item ambíguo, mas dá Noul ≤ 0,30 à cópula dentro de domínio afirmado (negativo explícito). S4 marca a tag Haiku-estável como disputada; S5a recupera o item via Haiku porque o Jev não classificou o item.",
        "S4 segue a evidência por assunto; S5 segue o status do item.",
        "Abstenção no nível do item deve prevalecer sobre rejeição por assunto?",
    ),
    "C000073": (
        "O Jev afirma domínios mas nenhum subdomínio chega a 0,70 (artigos 0,63); os passes concordam em artigos. O fallback recupera a tag estável; ambas suportadas.",
        "0,63 está perto do limiar.",
        "Noul entre 0,60 e 0,69 deve contar como corroboração fraca?",
    ),
    "C000192": (
        "'I like swimming': o Jev tem Noul de clause_structure ≤ 0,30 (negativo explícito de domínio) para um complemento gerundivo de manual. Os dois passes o propõem. S4 marca como disputada; S5a o recupera.",
        "Adjudicação feita por modelo da família Claude.",
        "A rejeição é artefato do Choice ou diferença genuína de critério?",
    ),
    "C000133": (
        "'want to eat' é complemento infinitivo listado na taxonomia; os dois passes o propõem e o Jev o rejeita no nível de domínio. A adjudicação apoia o Haiku: a disputa reflete omissão do Jev.",
        "Uma de 14 tags Haiku-estáveis rejeitadas explicitamente pelo Jev.",
        "O Choice do Jev sub-seleciona infinitive_gerund_complements?",
    ),
    "C000156": (
        "Haiku-1: cópula; Haiku-2: subject_pronouns (expletivo omitido, evidência na fonte); o Jev não afirma domínio. Ambas suportadas, nenhuma aceita: S1 e S4 irresolvidos.",
        "Evidência no prompt-fonte contraria a exigência de evidência na referência-alvo.",
        "Evidência do prompt-fonte deve justificar uma competência?",
    ),
    "C000100": (
        "pt-PT 'está a laborar' (progressivo). O Jev propõe present_simple com Noul 0,93, mas a referência é progressiva, o que present_simple exclui. Possessivos, artigos e locativo são suportados.",
        "A tradução aceita é incomum.",
        "A escolha da referência deveria entrar no estado do Jev?",
    ),
    "C000055": (
        "Item longo: os passes concordam em futuro, quantificador e contração 'das'; o Jev valida os dois primeiros e deixa a contração sem avaliar. S4 aceita duas e mantém a contração como provisória.",
        "Poucos itens por subdomínio.",
        "Itens longos pedem outra regra de agregação?",
    ),
    "C000194": (
        "'I sign.' → 'Firmo'. Haiku: present_simple; Jev ambíguo porque PNA = 0,66 (limiar 0,70): a decisão vira por 0,04.",
        "Referência de uma palavra dá pouca evidência.",
        "Excluir referências de uma palavra do sinal de treino?",
    ),
    "C000180": (
        "Haiku: present_simple; Jev: PNA no mesmo verbo 'dit'. A tabela marca partial_overlap: diferença de dimensão, não contradição. S4 deixa ambas provisórias; final vazio.",
        "present_simple exige hábito/fato/estado; a adjudicação deixa irresolvido.",
        "Rotular tempo e concordância juntos deve ser o padrão?",
    ),
    "C000007": (
        "es>en 'My mother sleeps': present_simple (Haiku) vs PNA (Jev, -s da 3ª pessoa): duas dimensões do mesmo verbo; ambas suportadas.",
        "O padrão se repete em 20 itens: diferença sistemática de critério, causa não isolada.",
        "É diferença de granularidade que uma política multilabel absorve?",
    ),
    "C000040": (
        "Haiku-1: out_of_taxonomy; Haiku-2: PNA ('is' vs 'are'); Jev ambíguo com PNA ≤ 0,30 em domínio afirmado. A adjudicação apoia PNA.",
        "Concordância trivial de 'be' pode estar no limite da taxonomia.",
        "Concordância trivial de 'be' conta como classificada?",
    ),
}
PICK = [
    "C000095",
    "C000141",
    "C000196",
    "C000154",
    "C000075",
    "C000021",
    "C000018",
    "C000121",
    "C000150",
    "C000135",
    "C000149",
    "C000157",
    "C000200",
    "C000042",
    "C000192",
    "C000133",
    "C000156",
    "C000100",
    "C000194",
    "C000180",
    "C000007",
    "C000055",
]


def pair_stats(rows: list[dict[str, Any]], a: str, b: str) -> dict[str, Any]:
    def get(r: dict[str, Any], x: str) -> tuple[str, set[str]]:
        if x == "j":
            return r["jev_v3_status"], set(r["jev_v3_tags"])
        n = x[1]
        return r[f"haiku_pass{n}_status"], set(r[f"haiku_pass{n}_tags"])

    both, exact, shared, none, mism, jac = 0, 0, 0, 0, 0, []
    exact_all = 0
    for r in rows:
        (sa, ta), (sb, tb) = get(r, a), get(r, b)
        ca, cb = sa == "classified", sb == "classified"
        exact_all += (ta if ca else set()) == (tb if cb else set())
        if ca != cb:
            mism += 1
        if ca and cb:
            both += 1
            exact += ta == tb
            shared += bool(ta & tb)
            none += not (ta & tb)
            jac.append(A.jac(ta, tb))
    return {
        "exact_all": exact_all,
        "both": both,
        "exact_both": exact,
        "shared_both": shared,
        "none_both": none,
        "status_mismatch": mism,
        "jaccard_both": round(mean(jac), 3),
    }


def build(
    res: dict[str, Any], d: dict[str, Any], commit: str, zip_info: dict[str, Any] | None
) -> str:
    rows, m, outs = res["rows"], res["metrics"], res["outs"]
    sm = m["strategies"]
    cs = m["classifier_summary"]
    lg = d["ledger"]
    rt = m["routing_c062_census_eval"]
    cost = {c["strategy"]: c for c in m["cost"]}
    tiers = m["s4_tier_counts"]
    n_new = sum(1 for r in rows if not r["jev_cache_hit"])
    per_item = lg["ledger_billed_nano_usd"] / n_new / 1e9
    ca = m["cell_agreement"]
    sens = list(
        csv.DictReader(
            (SRC / "analysis/stability_sensitivity.csv").open(encoding="utf-8", newline="")
        )
    )
    sv = {(r["view"], r["comparison"]): r for r in sens}

    def sw(v: str) -> dict[str, str]:
        return sv[(v, "haiku_realisation_swap:pass1_only_vs_pass2_only")]

    def dj(v: str) -> dict[str, str]:
        return sv[(v, "vs_baseline:drop_jev")]

    p12, p1j, p2j = (
        pair_stats(rows, "h1", "h2"),
        pair_stats(rows, "h1", "j"),
        pair_stats(rows, "h2", "j"),
    )
    h = [
        (
            set(r["haiku_pass1_tags"]),
            set(r["haiku_pass2_tags"]),
            set(r["jev_v3_tags"]) if r["jev_v3_status"] == "classified" else set(),
            r,
        )
        for r in rows
    ]
    all3_ident = sum(a == b == c for a, b, c, _ in h)
    all3_nonempty = sum(a == b == c and bool(c) for a, b, c, _ in h)
    common3 = sum(bool(a & b & c) for a, b, c, _ in h)
    jev_cls = sum(r["jev_v3_status"] == "classified" for r in rows)
    sev = rt["severity_distribution_all"]
    s7 = d["s7"]
    adj = d["adj"]
    explained_pairs = sum(s7["explained"].values())
    es_items = [r for r in rows if r["target_language"] == "es"]
    es_pna_h = sum(
        "verb_forms.person_number_agreement"
        in (set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]))
        for r in es_items
    )
    es_pna_j = sum("verb_forms.person_number_agreement" in r["jev_v3_tags"] for r in es_items)
    pres_pna = sum(
        c
        for (a, b, _r), c in s7["explained"].items()
        if {a, b} == {"tense_aspect.present_simple", "verb_forms.person_number_agreement"}
    )
    cost_key = {
        "S0a_haiku_pass1": "S0a_haiku_pass1",
        "S0b_haiku_pass2": "S0b_haiku_pass2",
        "S0c_jev_v3": "S0c_jev_v3",
        "S1": "S1",
        "S2": "S2",
        "S3_t2_two_of_three": "S3",
        "S4_final": "S4",
        "S4_final_plus_provisional": "S4",
        "S5a_jev_first_haiku_intersection": "S5a/b/c",
        "S5b_jev_first_haiku_union": "S5a/b/c",
        "S6_selective_routing": "S6",
        "S7_compatibility_review": "S7",
    }
    labels = {
        "S0a_haiku_pass1": "S0a Haiku passe 1",
        "S0b_haiku_pass2": "S0b Haiku passe 2",
        "S0c_jev_v3": "S0c Jev V3",
        "S1": "S1 interseção Haiku",
        "S2": "S2 união Haiku",
        "S3_t2_two_of_three": "S3 ≥2 de 3",
        "S4_final": "S4 final (T1∪T2)",
        "S4_final_plus_provisional": "S4 final+provisória",
        "S5a_jev_first_haiku_intersection": "S5a Jev-first/∩",
        "S5b_jev_first_haiku_union": "S5b Jev-first/∪",
        "S6_selective_routing": "S6 roteamento",
        "S7_compatibility_review": "S7 = S4 + flags",
    }
    limits = {
        "S0a_haiku_pass1": "uma realização; sem verificação",
        "S0b_haiku_pass2": "uma realização; sem verificação",
        "S0c_jev_v3": f"{cs['jev_v3']['status_counts'].get('ambiguous_requires_review', 0)} itens ambíguos + 4 fora da taxonomia",
        "S1": "descarta tags de um só passe; vazio se passes complementares",
        "S2": "mais tags, inclui tags insuportadas (ex.: pares conflitantes)",
        "S3_t2_two_of_three": "dois votos Haiku correlacionados contam como 2",
        "S4_final": "final ⊆ positivos do Jev; conservadorismo transferido para 'provisória'",
        "S4_final_plus_provisional": "mistura evidência forte e fraca",
        "S5a_jev_first_haiku_intersection": "Jev supera tags Haiku-estáveis; herda tags Jev insuportadas",
        "S5b_jev_first_haiku_union": "máxima cobertura, mais ruído",
        "S6_selective_routing": "regimes de evidência misturados; recall do roteador limitado",
        "S7_compatibility_review": "relações exploratórias in-sample; não altera tags",
    }
    tbl_e = []
    for vid in limits:
        s = sm[vid]
        c = cost[cost_key[vid]]
        tbl_e.append(
            [
                labels[vid],
                s["items_with_tag"],
                s["items_unresolved_or_abstained"],
                s["total_tags"],
                s["mean_tags_per_classified_item"],
                f"H1 {s['agreement_vs_haiku_pass1']['exact_all']}/{s['agreement_vs_haiku_pass1']['mean_jaccard_all']}; H2 {s['agreement_vs_haiku_pass2']['exact_all']}/{s['agreement_vs_haiku_pass2']['mean_jaccard_all']}; Jev {s['agreement_vs_jev_v3']['exact_all']}/{s['agreement_vs_jev_v3']['mean_jaccard_all']}",
                f"troca Haiku {sw(vid)['mean_jaccard']}; sem Jev {dj(vid)['mean_jaccard']}",
                f"{c['haiku_item_passes_required']} passes Haiku (US$ não estimado); {c['jev_classifications_required']} classif. Jev (US$ {c['observed_new_jev_usd']})",
                limits[vid],
            ]
        )
    ex_by_item = {r["item_id"]: (i, r) for i, r in enumerate(rows)}
    ex_lines = []
    for n, iid in enumerate(PICK, 1):
        i, r = ex_by_item[iid]
        h1, h2 = r["haiku_pass1"]["all_tags"], r["haiku_pass2"]["all_tags"]
        jt = ", ".join(sh(t) for t in r["jev_v3_tags"]) or "—"
        interp, unc, q = PT[iid]
        ex_lines.append(f"""**Exemplo {n}** — Item ID / alias: {iid} / {r["content_key"][:10]}…
- Dataset: {r["dataset"]} · Idioma real fonte → alvo: {r["source_language"]} → {r["target_language"]} · Modalidade: {r["exercise_type"]}
- Prompt original: {r["prompt"]} · Referência-alvo: {r["target_reference"]}
- Haiku 1: {fmt_tags(h1, r["haiku_pass1_status"])} · Haiku 2: {fmt_tags(h2, r["haiku_pass2_status"])} · Jev V3: {jt} [{r["jev_v3_status"]}]
- S1: {[sh(t) for t in outs["S1"][i]["final_tags"]] or "∅"} ({outs["S1"][i]["review_status"]}) · S3(≥2/3): {[sh(t) for t in outs["S3"][i]["final_tags"]] or "∅"} · S4: final {[sh(t) for t in outs["S4"][i]["final_tags"]] or "∅"}, provisória {[sh(t) for t in outs["S4"][i]["provisional_tags"]] or "∅"}, disputada {[sh(t) for t in outs["S4"][i]["disputed_tags"]] or "∅"}, irresolvida {[sh(t) for t in outs["S4"][i]["unresolved_tags"]] or "∅"} · S5a: {[sh(t) for t in outs["S5a"][i]["final_tags"]] or "∅"} ({outs["S5a"][i]["review_status"]})
- Interpretação (Sonnet, AI_ADJUDICATED_NOT_HUMAN_GOLD): {interp}
- Incerteza: {unc}
- Pergunta ao ChatGPT: {q}
""")
    return f"""# C0.6.2 — Censo Jev V3 pago e benchmark de ensemble multilabel (relatório principal, pt-BR)

> Concordância entre modelos **não é** acurácia. Não há gabarito humano. Todo julgamento de Sonnet é `AI_ADJUDICATED_NOT_HUMAN_GOLD` (circular com o Haiku, não usado para ajustar nada).

## A. Status de execução
- Commit-base verificado: `6b72ede` (árvore limpa; só `SKILL.md` não rastreado). Commit local C0.6.2: {
        commit
    }. Não foi feito push.
- Itens: 200 chaves de conteúdo de produção, sem reamostragem. Jev: {n_new} classificações novas + {
        lg["cache_hits_reused"]
    } acertos de cache V3 reutilizados; **{lg["requests_total"]} requisições** (limite {
        lg["authorized_max_requests"]
    }), 0 falhas, 0 retentativas, 0 cobranças duplicadas.
- **Gasto real faturado: US$ {lg["billed_usd"]:.6f}** (teto autorizado US$ 0,15; {
        pct(lg["ledger_billed_nano_usd"], ex.AUTHORIZED_LIMIT_NANO_USD)
    } do teto). Estimativa original: esperado US$ 0,0460, pessimista US$ 0,1199.
- Status técnico: concluído. Bloqueios: nenhum. Delegação T3 indisponível (t3-code falhou ao conectar); todo o trabalho foi feito na sessão principal.

## B. Integridade do experimento
- Fingerprint do Plano B reproduzido byte a byte a partir dos artefatos congelados: `{
        ex.AUTHORIZED_FINGERPRINT
    }`; os 196 digests SHA-256 de requisição (domínio e pior caso do estágio 2) bateram; 200 chaves únicas, 200 hashes canônicos únicos; 4 chaves com V3 válido em cache e 196 novas.
- Modelo `jev-1.14.0` (preço US$ 42 por bilhão de tokens de entrada confirmado na página de modelos do provedor), protocolo `c0.5.2-jev-hier-choice-noul-v3`, taxonomia `pedagogical-hierarchical-c0.5.2-v1` (11 domínios, 38 subdomínios) e roteador `c061-routing-v1` (hash `{
        m["routing_config_sha256"][:16]
    }…`) inalterados.
- Passes Haiku preservados (protocolo `c0.6-haiku-direct-v2`): passe 1 {
        cs["haiku_pass1"]["classified"]
    }/200 classificados, {cs["haiku_pass1"]["tags"]} tags; passe 2 {
        cs["haiku_pass2"]["classified"]
    }/200, {cs["haiku_pass2"]["tags"]} tags; interseção exata {
        m["haiku_pass_to_pass"]["exact_all"]
    }/200. **Limitação mantida:** modelo e esforço do Haiku não foram verificados de forma independente pelo harness.
- Sem vazamento: o estado enviado ao Jev é `{{task, prompt, target_reference}}`; nenhum termo de Haiku/passe/tag aparece nas requisições; nenhum resultado de aluno ou evento futuro é usado. Caches C0–C0.6.1 intactos (o censo usou ledger e tabela de resultados próprios).

## C. Resultados Jev V3
- Cobertura: **{jev_cls}/200 classificados** ({pct(jev_cls, 200)}), {
        cs["jev_v3"]["status_counts"].get("ambiguous_requires_review", 0)
    } `ambiguous_requires_review`, {
        cs["jev_v3"]["status_counts"].get("out_of_taxonomy", 0)
    } `out_of_taxonomy`; motivos de não classificação: {
        cs["jev_v3"]["reasons_when_not_classified"]
    }.
- Tags: {cs["jev_v3"]["tags"]} (média {
        cs["jev_v3"]["tags"]
        / jev_cls:.2f} por item classificado). Por direção (itens, classificados, tags): {
        {k: (v["items"], v["classified"], v["tags"]) for k, v in m["jev_by_direction"].items()}
    }. Por dataset: {
        {k: (v["items"], v["classified"], v["tags"]) for k, v in m["jev_by_dataset"].items()}
    }. Itens não classificados pelo Jev por idioma-alvo: {
        {
            k: f"{v['jev_not_classified']}/{v['items']}"
            for k, v in m["jev_by_target_language"].items()
        }
    } — a abstenção do Jev se concentra nos alvos em inglês (es>en, {
        pct(
            m["jev_by_target_language"]["en"]["jev_not_classified"],
            m["jev_by_target_language"]["en"]["items"],
        )
    }), onde o fallback S5 mais atua.
- Distribuição de tags (top 10): {
        ", ".join(
            f"{sh(k)} {v}"
            for k, v in sorted(m["jev_tag_distribution"].items(), key=lambda kv: -kv[1])[:10]
        )
    }.
- Custo: {lg["requests_total"]} requisições, {
        lg["input_tokens_from_raw_responses"]:,} tokens de entrada, US$ {
        per_item:.6f} por item novo; ver seção I.

## D. Comparação dos três classificadores (concordância, não acurácia)
Colunas: `exato (200)` = conjuntos idênticos sobre os 200 itens (não classificado = conjunto vazio); as demais usam só os itens classificados por ambos (`ambos`).

{
        md_table(
            [
                "par",
                "exato (200)",
                "n ambos classif.",
                "exato (entre ambos)",
                "≥1 tag comum (entre ambos)",
                "nenhuma tag comum (entre ambos)",
                "status divergente (um classifica, outro não)",
                "Jaccard médio (entre ambos)",
            ],
            [
                [
                    "Haiku1 × Haiku2",
                    f"{p12['exact_all']}",
                    p12["both"],
                    p12["exact_both"],
                    p12["shared_both"],
                    p12["none_both"],
                    p12["status_mismatch"],
                    p12["jaccard_both"],
                ],
                [
                    "Haiku1 × Jev",
                    f"{p1j['exact_all']}",
                    p1j["both"],
                    p1j["exact_both"],
                    p1j["shared_both"],
                    p1j["none_both"],
                    p1j["status_mismatch"],
                    p1j["jaccard_both"],
                ],
                [
                    "Haiku2 × Jev",
                    f"{p2j['exact_all']}",
                    p2j["both"],
                    p2j["exact_both"],
                    p2j["shared_both"],
                    p2j["none_both"],
                    p2j["status_mismatch"],
                    p2j["jaccard_both"],
                ],
            ],
        )
    }
- Três conjuntos idênticos: {all3_ident}/200 ({all3_nonempty} não vazios); tag comum às três: {
        common3
    }/200. Gravidade contra o Jev (união Haiku vs Jev): {dict(sev)}.
- Nível de célula (item × subdomínio aplicável, {
        ca["haiku_pass1_vs_pass2"]["cells"]:,} células): kappa Haiku1×Haiku2 {
        ca["haiku_pass1_vs_pass2"]["cohen_kappa"]
    }; Haiku-união×Jev {ca["haiku_union_vs_jev"]["cohen_kappa"]}; Haiku-interseção×Jev {
        ca["haiku_intersection_vs_jev"]["cohen_kappa"]
    }.
- Discrepâncias por assunto (denominador = 200 itens, salvo GNA/pretérito perfeito): `person_number_agreement` Jev {
        d["ps"]["verb_forms.person_number_agreement"]["jev_positives"]
    } vs Haiku-união {
        d["ps"]["verb_forms.person_number_agreement"]["haiku_union_positives"]
    }; `present_simple` Haiku-união {
        d["ps"]["tense_aspect.present_simple"]["haiku_union_positives"]
    } vs Jev {d["ps"]["tense_aspect.present_simple"]["jev_positives"]}; `articles` Haiku-união {
        d["ps"]["determiners.articles"]["haiku_union_positives"]
    } vs Jev {
        d["ps"]["determiners.articles"]["jev_positives"]
    }; `copula_auxiliary_selection` Haiku-união {
        d["ps"]["verb_forms.copula_auxiliary_selection"]["haiku_union_positives"]
    } vs Jev {
        d["ps"]["verb_forms.copula_auxiliary_selection"]["jev_positives"]
    }; `gender_number_agreement` Jev {
        d["ps"]["noun_phrase.gender_number_agreement"]["jev_positives"]
    } vs Haiku-união {
        d["ps"]["noun_phrase.gender_number_agreement"]["haiku_union_positives"]
    } (144 itens aplicáveis); `subject_pronouns` sobreposição {
        d["ps"]["pronouns.subject_pronouns"]["haiku_jev_overlap"]
    } (Haiku-só {d["ps"]["pronouns.subject_pronouns"]["haiku_only"]}, Jev-só {
        d["ps"]["pronouns.subject_pronouns"]["jev_only"]
    }); `present_perfect` {
        d["ps"]["tense_aspect.present_perfect"]["applicable_items"]
    } itens aplicáveis (pouco para concluir).

## E. Estratégias de ensemble (mesmos 200 itens)
Colunas de concordância: `exato/Jaccard médio` contra H1, H2, Jev sobre os 200 itens (vazio=vazio conta como igual); concordância com uma fonte é estruturalmente inflada quando a estratégia a copia (S4-final ⊆ positivos do Jev).

{
        md_table(
            [
                "estratégia",
                "itens classificados",
                "irresolvidos",
                "tags",
                "tags/item",
                "concordância (exato/Jaccard)",
                "sensibilidade (Jaccard)",
                "custo estimado",
                "principal limitação",
            ],
            tbl_e,
        )
    }
Contagens de tiers S4 (tags): {tiers}. S3 em limiares alternativos: ≥1 → {
        sm["S3_t1_any_source"]["total_tags"]
    } tags/{sm["S3_t1_any_source"]["items_with_tag"]} itens; ≥3 → {
        sm["S3_t3_unanimous"]["total_tags"]
    }/{
        sm["S3_t3_unanimous"]["items_with_tag"]
    }. S5c tem o mesmo conjunto final de S5a (difere só nas tags disputadas preservadas).

## F. Variância, estabilidade e sensibilidade
- **Medido:** reprodutibilidade real passe-a-passe do Haiku ({
        m["haiku_pass_to_pass"]["exact_all"]
    }/200 idênticos; Jaccard {
        m["haiku_pass_to_pass"]["mean_jaccard_all"]
    }); determinismo de todos os agregadores (testes); sensibilidades por perturbação: usar só o passe 1 versus só o passe 2 com o Jev fixo (S1 {
        sw("S1")["mean_jaccard"]
    }; S3 {sw("S3_t2_two_of_three")["mean_jaccard"]}; S4-final {
        sw("S4_final")["mean_jaccard"]
    }; S5a {sw("S5a_jev_first_haiku_intersection")["mean_jaccard"]}; S6 {
        sw("S6_selective_routing")["mean_jaccard"]
    }); remover o Jev (S3 {dj("S3_t2_two_of_three")["mean_jaccard"]}; S4-final {
        dj("S4_final")["mean_jaccard"]
    }; S5a {dj("S5a_jev_first_haiku_intersection")["mean_jaccard"]}; S6 {
        dj("S6_selective_routing")["mean_jaccard"]
    }); remover H1/H2 (`stability_sensitivity.csv`).
- **Não medido:** teste–reteste do ensemble (exigiria novas realizações independentes de Haiku **e** Jev); a variabilidade própria do Jev (uma única execução por item); estabilidade sob mudança de prompt/taxonomia.
- O ganho de sensibilidade de S4/S5 (≈0,84–0,91 vs 0,65 do Haiku) vem de o conjunto final ser condicionado a **uma observação fixa do Jev**; não é prova de redução de variância preditiva.

## G. Complementaridade dos modelos
- **Confirmado nos dados:** a taxa de positivos do Jev sobe com a estabilidade do Haiku: {
        100
        * ca["jev_positive_rate_by_haiku_support"]["haiku_positive_in_0_of_2_passes"][
            "jev_positive_rate"
        ]:.1f}% (nenhum passe propôs; {
        ca["jev_positive_rate_by_haiku_support"]["haiku_positive_in_0_of_2_passes"][
            "cells"
        ]:,} células) → {
        100
        * ca["jev_positive_rate_by_haiku_support"]["haiku_positive_in_1_of_2_passes"][
            "jev_positive_rate"
        ]:.1f}% (1 de 2; {
        ca["jev_positive_rate_by_haiku_support"]["haiku_positive_in_1_of_2_passes"]["cells"]
    } células) → {
        100
        * ca["jev_positive_rate_by_haiku_support"]["haiku_positive_in_2_of_2_passes"][
            "jev_positive_rate"
        ]:.1f}% (2 de 2; {
        ca["jev_positive_rate_by_haiku_support"]["haiku_positive_in_2_of_2_passes"]["cells"]
    } células). O Jev acrescenta {tiers["T5_jev_only"]} tags que nenhum passe fez ({
        pct(tiers["T5_jev_only"], cs["jev_v3"]["tags"])
    } das suas), valida {
        tiers["T2_cross_model_partial"]
    } tags de passe único e rejeita explicitamente {
        tiers["T3n_haiku_stable_jev_rejected"] + tiers["T4n_single_haiku_jev_rejected"]
    } tags Haiku.
- A "dissidência" do Jev é sobretudo **abstenção da hierarquia** ({
        tiers["T3u_haiku_stable_jev_unassessed"] + tiers["T4u_single_haiku_jev_unassessed"]
    } tags Haiku não avaliadas vs {
        tiers["T3n_haiku_stable_jev_rejected"] + tiers["T4n_single_haiku_jev_rejected"]
    } rejeitadas), com {
        sum(
            v
            for st in m["jev_state_of_haiku_tags"].values()
            for k, v in st.items()
            if "not_choice_candidate" in k
        )
    } tags cujo domínio-pai tinha Noul ≥ 0,70 mas não foi candidato do Choice (hipótese: o gate Choice sub-seleciona; **não testada**).
- **Critérios diferentes, não só erro:** `present_simple` (Haiku, em todos os idiomas) vs `person_number_agreement` (Jev; com alvo em espanhol ({
        len(es_items)
    } itens): Haiku {es_pna_h}, Jev {es_pna_j}) — {
        pres_pna
    } itens com esse par Haiku-só×Jev-só no mesmo verbo; ambos permitidos pela taxonomia (partial_overlap). `subject_pronouns` quase disjunto. O Jev rejeita explicitamente tags que a taxonomia exemplifica (`infinitive_gerund_complements`, ser/estar) e o Haiku inclui tags que as regras não sustentam (ex.: `present_simple` com alvo progressivo); o Jev inclui tags insuportadas (ex.: `past_simple` com alvo imperfeito; `plural_formation` sem plural).
- **Não afirmável:** compensação de erros. Seria preciso anotação independente das células de desacordo.

## H. Compatibilidade e sobreposição taxonômica (S7: exploratório, in-sample)
- {
        sum(m["relations_summary"].values())
    } pares de assuntos classificados com base no texto congelado da taxonomia: {
        m["relations_summary"]
    }. Tabela escrita **depois** de ver os 200 itens; nunca altera tags nem cria classes; não validada por linguistas.
- {s7["items_flagged"]}/200 itens sinalizados; {explained_pairs} de {
        s7["cross_pairs_total"]
    } pares Haiku-só×Jev-só caem em relação de sobreposição (inflado por ser in-sample). Sobreposições/redundâncias reais: `present_simple`↔`person_number_agreement`, artigos/possessivos↔`gender_number_agreement`, artigo↔contração, `subject_pronouns`↔PNA/`formal_informal_address`. Condicionalmente conflitantes: `present_simple`↔`present_progressive`/`past_simple`/cópula-só (regra de exclusão da taxonomia), `modal_verbs`↔`infinitive_gerund_complements`, `place_time_direction`↔`verb_governed`; `modal_verbs`↔PNA depende do idioma (modais do inglês são invariáveis; es/fr/pt conjugam).
- Nenhuma definição da taxonomia foi alterada. Possível lacuna observada (não corrigida): presente com valor de futuro programado (`She starts tomorrow`) não cabe em `present_simple` (hábito/fato/estado) nem teve `future_reference`.

## I. Análise financeira
{
        md_table(
            ["item", "valor"],
            [
                ["teto autorizado", "US$ 0,15 (plano `2b06c135…`, 392 requisições no máximo)"],
                [
                    "gasto real faturado",
                    f"US$ {lg['billed_usd']:.6f} ({pct(lg['ledger_billed_nano_usd'], ex.AUTHORIZED_LIMIT_NANO_USD)} do teto)",
                ],
                [
                    "requisições / tokens de entrada / saída",
                    f"{lg['requests_total']} / {lg['input_tokens_from_raw_responses']:,} / {lg['output_tokens_from_raw_responses']:,}",
                ],
                [
                    "custo por item novo / por requisição",
                    f"US$ {per_item:.6f} / US$ {lg['ledger_billed_nano_usd'] / lg['requests_total'] / 1e9:.6f}",
                ],
                [
                    "real vs esperado (US$ 0,046029)",
                    f"{100 * (lg['billed_usd'] / 0.046029 - 1):+.1f}%",
                ],
                [
                    "economia de cache",
                    f"4 itens reutilizados (custo histórico US$ {d['hist_nano'] / 1e9:.6f}, não gasto de novo)",
                ],
                [
                    "recomputação independente (tokens × 42 nano-USD)",
                    "confere com o ledger" if lg["recomputation_matches_ledger"] else "DIVERGE",
                ],
            ],
        )
    }
Roteamento congelado como contrafactual: {rt["routed_selected_for_review"]} itens roteados = {
        rt["cost"]["classifications_saved"]
    } classificações poupadas ({
        pct(rt["cost"]["classifications_saved"], 200)
    }), custo observado do subconjunto US$ {
        rt["cost"]["observed_new_spend_usd_routed_subset"]
    }. Extrapolação indicativa (não autorização): ≈ US$ {
        22284 * per_item:.2f} para um censo das 22.284 chaves restantes.

## J. Exemplos diagnósticos reais ({
        len(PICK)
    } de 25; os 25 completos, com definições da taxonomia, em `analysis/diagnostic_cases.md`)
{chr(10).join(ex_lines)}
## K. Veredito científico
**Comparação inconclusiva quanto a um protocolo final de produção.** Sem gabarito humano, com uma realização do Jev por item e n=200.

**Pergunta central** (um ensemble Haiku+Jev reduz a instabilidade operacional e melhora a defensibilidade sem trocar omissões por excesso de rótulos nem confundir concordância com correção?): **parcialmente, e só em termos operacionais.** (i) A saída final fica menos sensível a *qual realização do Haiku* é usada (Jaccard {
        sw("S4_final")["mean_jaccard"]
    }–{sw("S5a_jev_first_haiku_intersection")["mean_jaccard"]} em S4/S5 contra {
        sw("S1")["mean_jaccard"]
    } no Haiku sozinho), mas isso decorre de condicionar o resultado a **uma observação fixa do Jev**, cuja variabilidade não foi medida. (ii) A defensibilidade melhora na **auditoria** (cada tag com tier, fontes e estado do Jev; {
        tiers["T1_corroborated_stable"]
    } tags corroboradas pelas três fontes), não na correção. (iii) As omissões **não desaparecem, são transferidas**: {
        tiers["T3u_haiku_stable_jev_unassessed"] + tiers["T3n_haiku_stable_jev_rejected"]
    } tags Haiku-estáveis sem corroboração do Jev viram provisórias/disputadas em S4; recuperar cobertura exige somar provisórias (S4 final+provisória: {
        sm["S4_final_plus_provisional"]["items_with_tag"]
    } itens) ou o fallback S5, e o excesso de rótulos reaparece em S2, S3 limiar 1 e S5b. (iv) Nada disso mede acurácia.

1. *O ensemble heterogêneo produziu evidência útil?* Para proveniência e triagem, sim; para correção, não demonstrado.
2. *Jev e Haiku parecem complementares?* Informação relacionada porém não idêntica (taxa de positivos do Jev cresce com a estabilidade do Haiku; desacordos estruturados por assunto/idioma). "Erros complementares" não foi demonstrado.
3. *Superconstrangem:* S4-final ({sm["S4_final"]["total_tags"]} tags), S3 unânime ({
        sm["S3_t3_unanimous"]["total_tags"]
    }), S1 (irresolvido em {sm["S1"]["items_unresolved_or_abstained"]} itens).
4. *Excesso de rótulos:* S2, S3 limiar 1, S5b e Jev-first quando o Jev emite tags insuportadas.
5. *Verificação seletiva vs censo:* o roteador congelado teria encontrado {
        rt["severe_conflict"]["found_by_routed_subset"]
    }/{rt["severe_conflict"]["total_in_census"]} conflitos graves (recall {
        rt["severe_conflict"]["recall_of_routing"]
    } com {pct(rt["routed_selected_for_review"], 200)} dos itens: ganho de apenas {
        rt["severe_conflict"]["recall_of_routing"]
        / (rt["routed_selected_for_review"] / 200):.2f}×) e perdido {
        rt["severe_conflict"]["missed_in_unrouted"]
    }; o nível 'hard' separa conflitos graves ({
        rt["by_tier"]["hard"]["severe_conflict"][2]
    }) mas 'soft' ≈ 'low_risk' ({rt["by_tier"]["soft"]["severe_conflict"][2]} vs {
        rt["by_tier"]["low_risk"]["severe_conflict"][2]
    }); os controles aleatórios estimaram {
        rt["random_controls"]["horvitz_thompson_estimate_of_low_risk_severe"]
    } graves em baixo risco (real: {
        rt["random_controls"]["actual_low_risk_severe_census"]
    }). A seletividade **não é claramente preferível** neste custo (US$ {per_item:.5f}/item).
6. *Protocolo para o próximo experimento:* usar o esquema de tiers S4 como **representação** (não como verdade), manter S1 e S5c como braços de comparação, medir a variabilidade do Jev (segunda realização) e fazer ablação Noul-only/gate nos itens não classificados.
7. *Evidência que falta:* anotação humana independente (idealmente dupla) numa amostra aleatória e em células de desacordo estratificadas por tier; concordância entre anotadores; efeito do rótulo no desempenho de P.

## L. Próximos passos (priorizados)
1. **Com predições existentes (sem custo):** fixar o esquema de tiers/provenance; exportar visões (`final`, `final+provisória`, Haiku-estável) para P; revisar a tabela S7 com linguistas; revisar manualmente as {
        len(adj["rows"])
    } adjudicações de IA.
2. **Com mais inferência paga (centavos; exige nova autorização):** segunda realização do Jev em ~60 itens para medir variabilidade; ablação Noul-only/gate Choice nos 41+4 itens não classificados.
3. **Com anotação independente:** os 60 itens cegos (`review/independent_blind_review.csv`, amostra aleatória estratificada, sem predições) mais amostra de tags por tier (T3u, T5, rejeições explícitas).
4. **Não tentar ainda:** classificação do corpus inteiro, mudança de taxonomia, ajuste de limiares nestes 200 itens, tratar S7 como validado, inferir acurácia a partir de concordância.

## Z. Pacote para revisão do ChatGPT
{zip_text(zip_info)}
"""


def fmt_tags(tags: list[dict[str, Any]], status: str) -> str:
    return (", ".join(sh(t["subject_id"]) for t in tags) or "—") + f" [{status}]"


def zip_text(z: dict[str, Any] | None) -> str:
    if not z:
        return "(preenchido após a montagem do ZIP)"
    return f"`{z['path']}` — {z['bytes']:,} bytes — SHA-256 `{z['sha256']}`."

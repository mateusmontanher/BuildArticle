"""Sanitized execution notes of the G5 semantic review and the optional human-review protocol (documents only)."""

from typing import Any

from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5 import review

# Worker hand-back facts recorded by the executor from the 17 Agent results (no corpus text).
WORKER_TOKENS = {
    "g5-A1-pri-77e362cd4c": 78809, "g5-A1-pri-57b7207a43": 78833, "g5-A1-pri-c897863f46": 78476,
    "g5-A1-pri-af97956a82": 79131, "g5-A1-pri-7c430fb4bc": 78814, "g5-A1-pri-c2302deda9": 78966,
    "g5-A1-pri-20cf691bcc": 79411, "g5-A1-pri-cba7fee73c": 77357, "g5-A2-pri-bbafab6587": 73756,
    "g5-A2-pri-313e33747e": 73781, "g5-A2-pri-e17182d894": 73005, "g5-A2-pri-ec710739ef": 74139,
    "g5-A2-pri-434241d885": 73051, "g5-A2-pri-150aabbb80": 74221, "g5-A2-pri-ec42f7fd92": 73076,
    "g5-A2-pri-d4e986385e": 74063, "g5-A2-pri-5b46de71d5": 69768,
}
POST_WRITE_EDIT = {
    "g5-A1-pri-57b7207a43": "added a missing 'reason' to one ambiguous entry",
    "g5-A1-pri-c897863f46": "added a missing 'reason' to one ambiguous entry",
    "g5-A1-pri-af97956a82": "removed extra closing brackets (invalid JSON) in one line; labels unchanged",
    "g5-A1-pri-7c430fb4bc": "added a missing 'reason' and set 'uncertainty' to '' in one line",
    "g5-A1-pri-20cf691bcc": "moved a misplaced 'reason' into its ambiguous entry",
    "g5-A1-pri-cba7fee73c": "removed an extra ']' (invalid JSON) in one line",
    "g5-A2-pri-bbafab6587": "fixed a misplaced bracket (invalid JSON) in one line",
    "g5-A2-pri-e17182d894": "fixed a misplaced brace (invalid JSON) in one line",
    "g5-A2-pri-150aabbb80": "removed one ambiguous 'connectors' entry without overt evidence and moved the note to "
    "'uncertainty' (content change to an ambiguity entry; supported subjects unchanged per the worker)",
    "g5-A2-pri-d4e986385e": "removed an extra closing bracket (invalid JSON) in one line",
    "g5-A2-pri-5b46de71d5": "moved a misplaced 'reason' into its ambiguous entry",
}


def execution_notes() -> dict[str, Any]:
    rows = review.ledger_rows()
    u = review.usage(rows)
    return {
        "reviewer_requested": review.REQUESTED_MODEL,
        "reviewer_self_declared_model": "claude-sonnet-5-5 (all 17 workers; self-declaration, not harness-verified)",
        "identity_limitation": "the harness exposes no verified model version; the claim is limited to 'alias sonnet "
        "requested' plus the worker self-declaration; the production classifier was the haiku alias, so the reviewer "
        "is a different model tier of the same provider family (not an independent vendor)",
        "batches": len(WORKER_TOKENS),
        "batch_size_max": c.CONFIG["review_batch_size"],
        "requested_outputs": u,
        "ceiling": c.CONFIG["review_budget"],
        "technical_retries": u["retry"],
        "worker_reported_tokens_total": sum(WORKER_TOKENS.values()),
        "worker_reported_tokens_by_batch": WORKER_TOKENS,
        "paid_api_usd": 0.0,
        "protocol_deviation": {
            "rule": "write the complete answer in a single Write call",
            "batches_with_one_post_write_edit": len(POST_WRITE_EDIT),
            "details": POST_WRITE_EDIT,
            "impact": "each fix was a self-correction of the worker's own output before hand-back (no second review "
            "output was requested or counted); 10 were schema/JSON repairs and 1 removed an ambiguity entry. All 324 "
            "lines then passed the validator on the first ingestion. Recorded as a process deviation, not a retry.",
        },
        "blinding": "workers received only opaque item id, language, prompt text, frozen taxonomy language view and "
        "the review schema; no production label, evidence, G4 history, sampling reason, outcome or translation",
        "within_batch_independence": "items reviewed in one invocation are not statistically independent invocations",
    }


HUMAN_PROTOCOL = """# Protocolo opcional de revisao humana (G5) - NAO EXECUTADO

Status: preparado, nao executado. Nenhuma revisao humana foi realizada ou simulada no G5.

1. Amostra: reutilizar o manifesto amostral congelado do G5 (amostra A probabilistica, 100 prompts por corpus,
   seed 20261125); opcionalmente os estratos B/C como diagnostico separado.
2. Revisores: dois linguistas independentes por lingua (es para SLAM, en para STAPLE), cegos aos rotulos de
   producao, ao revisor IA e a adjudicacao do executor.
3. Material: prompt original, lingua, taxonomia congelada c064-shared-es-en-v2.1 (sha 0f33b8ec...5081) e o mesmo
   esquema de revisao (subjects sustentados com evidencia literal, subjects ambiguos com razao, incerteza).
4. Metricas: concordancia humano-humano (kappa por subject, Jaccard por prompt), depois humano-producao e
   humano-revisor IA; IC95% Wilson / bootstrap por prompt. So entao termos como acuracia relativa a referencia
   humana podem ser usados, e apenas para a amostra probabilistica.
5. Prioridade: verb_forms.person_number_agreement (en, auxiliares), pronouns.formal_informal_address (es, possessivo
   e desinencia de tu), lexical_phraseology.formulaic_expressions (es/en), fronteiras de preposicoes.
6. Saidas: arquivo restrito com as respostas; agregados sanitizados; nenhuma correcao aplicada sem um gate de
   correcao versionado e autorizado separadamente.
"""


def write() -> None:
    c.write_json(c.SANITIZED / "review_execution_notes.json", execution_notes())
    c.write_text(c.SANITIZED / "human_review_protocol_optional.md", HUMAN_PROTOCOL)
    auth = review.require_authorisation()
    c.write_json(c.SANITIZED / "review_authorisation_record.json", auth)

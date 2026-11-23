"""Paired sample selection, structural discovery and replay determinism (no API, no outcomes)."""

import dataclasses
from typing import Any

from buildarticle.data.c053 import corpus as co
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.c053 import structural as sx
from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item


def cand(i: int, track: str, status: str, **kw: Any) -> co.Candidate:
    base: dict[str, Any] = {
        "item_hash": f"{i:064x}",
        "dataset": "staple" if track == "en_pt" else "slam",
        "track": track,
        "status": status,
        "multilabel": i % 3 == 0,
        "modality": "reverse_tap" if i % 2 else "reverse_translate",
        "short": i % 4 == 0,
        "anchor": False,
        "tense": ("present", "past", "no_verb")[i % 3],
    }
    return co.Candidate(**{**base, **kw})


def population() -> list[co.Candidate]:
    out: list[co.Candidate] = []
    n = 0
    for track, status, size in (
        ("en_es", "classified", 40),
        ("en_es", "ambiguous_requires_review", 20),
        ("en_es", "out_of_taxonomy", 5),
        ("fr_en", "classified", 30),
        ("en_pt", "classified", 10),
    ):
        for _ in range(size):
            n += 1
            out.append(cand(n, track, status, anchor=n % 7 == 0 and track != "en_pt"))
    return out


def test_selection_is_deterministic_and_free_of_outcomes_or_v4_fields() -> None:
    pop = population()
    one, two = co.select_paired(pop), co.select_paired(list(reversed(pop)))
    assert one["selection_sha256"] == two["selection_sha256"]
    assert [r["item_hash"] for r in one["items"]] == [r["item_hash"] for r in two["items"]]
    fields = {f.name for f in dataclasses.fields(co.Candidate)}
    assert not any(bad in f for f in fields for bad in ("y_", "outcome", "student", "v4", "score"))


def test_forced_inclusions_quotas_and_weights() -> None:
    pop = population()
    sample = co.select_paired(pop)
    chosen = {r["item_hash"]: r for r in sample["items"]}
    for c in pop:
        if c.anchor or c.dataset == "staple" or c.status == "out_of_taxonomy":
            assert c.item_hash in chosen  # forced
    cells = sample["cells"]
    assert cells["en_es|out_of_taxonomy"]["selected"] == 5
    assert cells["en_pt|classified"]["selected"] == 10
    assert cells["en_es|ambiguous_requires_review"]["selected"] >= 12  # ceil(0.6 x 20)
    assert 0 < cells["en_es|classified"]["selected"] <= 40
    for cell in cells.values():
        assert cell["weight"] >= 1.0
    weighted = sum(r["weight"] for r in sample["items"])
    assert round(weighted) == len(pop)  # inverse-inclusion weights recover the population
    assert "NOT representative" in sample["representativeness"]
    assert sample["coverage"]["short_expressions"] > 0 and sample["coverage"]["multilabel_v3"] > 0


def test_candidates_require_cached_v3_and_usable_analysis() -> None:
    items = {
        "a": co.ItemRec("a", "{}", "slam", "en_es", "es>en", "reverse_tap", False),
        "b": co.ItemRec("b", "{}", "slam", "en_es", "es>en", "reverse_tap", False),
    }
    ok = {"analysis_status": "complete", "text_role": "x", "signals": {"verbs": "none_observed"}}
    analyses: dict[str, dict[str, dict[str, Any]]] = {
        "a": {"source_prompt": ok, "target_reference": ok},
        "b": {
            "source_prompt": ok,
            "target_reference": {"analysis_status": "failed_model_unavailable"},
        },
    }
    v3: dict[str, dict[str, Any]] = {
        "a": {"decision": {"status": "classified", "subdomain_tags": ["x.y"]}},
        "b": {"decision": {"status": "classified"}},
    }
    items["a"] = dataclasses.replace(items["a"], payload='{"prompt_normalized": "hola"}')
    cands, skipped = co.candidates(items, analyses, v3)
    assert [c.item_hash for c in cands] == ["a"] and skipped == {"spacy_analysis_unusable": 1}


# ------------------------------------------------------------------------------- structural


def record(
    pipes: lg.Pipelines,
    alias: str,
    prompt: str,
    words: tuple[str, ...],
    src: str = "es",
    tgt: str = "en",
) -> dict[str, Any]:
    item = canonicalize_item(
        Evidence(src, tgt, "reverse_translate", prompt, words, "ordered_reference_tokens")
    )
    segs = lg.segments_for(item.payload, "slam")
    rows = lg.analyze(pipes, [(item.item_hash, s) for s in segs])
    return {
        "item_alias": alias,
        "dataset": "SLAM",
        "source_language": src,
        "target_language": tgt,
        "exercise_type": "reverse_translate",
        "prompt": prompt,
        "reference_text": " ".join(words),
        "parent_domain": None,
        "track": "en_es",
        "direction": f"{src}>{tgt}",
        "analyses": {a["text_role"]: a for a, _ in rows},
    }


def test_structural_vector_is_blind_to_the_words(pipes: lg.Pipelines) -> None:
    a = record(pipes, "a", "El perro rojo corre rápido.", ("The", "red", "dog", "runs", "fast"))
    b = record(
        pipes, "b", "La casa grande crece lento.", ("The", "big", "house", "grows", "slowly")
    )
    other = record(pipes, "c", "¿Dónde estás?", ("Where", "are", "you"))
    va, vb, vc = (sx.vector(r["analyses"], "es>en") for r in (a, b, other))
    near = sx.structural_matrix([va, vb])[0][1]
    far = sx.structural_matrix([va, vc])[0][1]
    assert near < far  # same construction, different vocabulary => closer than a different one


def test_too_few_items_reports_the_limitation_instead_of_inventing_clusters(
    pipes: lg.Pipelines,
) -> None:
    recs = [record(pipes, f"r{i}", "El perro come.", ("The", "dog", "eats")) for i in range(5)]
    out = sx.discover_structural(recs, "tiny")
    assert out["status"] == "insufficient_candidates" and out["clusters"] == []
    assert "no clustering attempted" in out["limitation"]


def test_clusters_are_hypotheses_and_never_approved(pipes: lg.Pipelines) -> None:
    sentences: list[tuple[str, tuple[str, ...]]] = [
        ("El perro come pan.", ("The", "dog", "eats", "bread")),
        ("El gato bebe agua.", ("The", "cat", "drinks", "water")),
        ("La niña lee libros.", ("The", "girl", "reads", "books")),
        ("El niño toma leche.", ("The", "boy", "takes", "milk")),
        ("Ella canta bien.", ("She", "sings", "well")),
    ]
    questions: list[tuple[str, tuple[str, ...]]] = [
        ("¿Dónde estás?", ("Where", "are", "you")),
        ("¿Quién eres?", ("Who", "are", "you")),
        ("¿Cuándo llegas?", ("When", "do", "you", "arrive")),
        ("¿Cómo estás?", ("How", "are", "you")),
        ("¿Qué quieres?", ("What", "do", "you", "want")),
    ]
    short: list[tuple[str, tuple[str, ...]]] = [
        (f"Hola {w}.", ("Hello", w)) for w in ("Ana", "Luis")
    ]
    recs = [
        record(pipes, f"r{i:02d}", p, w) for i, (p, w) in enumerate(sentences + questions + short)
    ]
    out = sx.discover_structural(recs, "synthetic")
    assert out["status"] == "clustered" and out["items"] == 12
    assert all(c["review_status"] in {"candidate", "proposed"} for c in out["clusters"])
    assert "approved" not in str(out["clusters"]).lower().replace("never enter", "")
    assert out["lexical_baseline_same_items"]["status"] in {"clustered", "insufficient_candidates"}
    assert all({"structural_cohesion", "apparent_topic_only"} <= set(c) for c in out["clusters"])
    assert "not the same competency" in out["limitation"]
    assert out == sx.discover_structural(recs, "synthetic")  # deterministic


def test_adjusted_rand_and_hint_semantics(pipes: lg.Pipelines) -> None:
    assert sx.adjusted_rand([0, 0, 1, 1], [5, 5, 7, 7]) == 1.0
    crossed = sx.adjusted_rand([0, 0, 1, 1], [0, 1, 0, 1])
    assert crossed is not None and crossed <= 0
    q = record(pipes, "q", "¿Dónde estás?", ("Where", "are", "you"))
    assert "questions" in sx.hints(q["analyses"])
    n = record(pipes, "n", "Ella no es vieja.", ("She", "is", "not", "old"))
    assert "negation" in sx.hints(n["analyses"])
    assert "determiners" not in sx.hints(n["analyses"])  # mere presence is reported separately
    assert set(sx.presence_hints(q["analyses"])) <= {"determiners", "pronouns", "prepositions"}


def test_analysis_pass_is_replayable_with_zero_recomputation(
    tmp_path: Any, pipes: lg.Pipelines
) -> None:
    import sqlite3

    from buildarticle.data.c053 import executor as ex

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    ex.setup(db)
    item = canonicalize_item(
        Evidence(
            "es",
            "en",
            "reverse_tap",
            "Niñas y niños.",
            ("Girls", "and", "boys"),
            "ordered_reference_tokens",
        )
    )
    items = {
        item.item_hash: co.ItemRec(
            item.item_hash, item.payload, "slam", "en_es", "es>en", "reverse_tap", False
        )
    }
    first, s1 = co.analysis_pass(db, pipes, items)
    second, s2 = co.analysis_pass(db, pipes, items, allow_compute=False)
    assert (
        first == second
        and s1["computed"] == 2
        and s2["computed"] == 0
        and s2["cache_hit_rate"] == 1.0
    )
    empty = sqlite3.connect(":memory:")
    empty.row_factory = sqlite3.Row
    ex.setup(empty)
    import pytest

    with pytest.raises(RuntimeError, match="not cached"):
        co.analysis_pass(empty, pipes, items, allow_compute=False)

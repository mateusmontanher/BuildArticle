"""Tests of C0.6.4 / G1 (selection, identities, held-out outcome isolation, determinism).

Everything runs on a tiny synthetic SLAM/STAPLE fixture; no real data is read.
"""

from __future__ import annotations

import csv
import hashlib
import json
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import identity as ident
from buildarticle.data.c064.g1 import run as g1run
from buildarticle.data.c064.g1 import staple as stp
from buildarticle.data.c064.g1 import stream
from buildarticle.data.c064.g1.verify import verify_artifacts
from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item, normalize
from buildarticle.data.slam.ids import student_id
from buildarticle.data.splits import student_ref_of

USERS = {"UTRAIN01": "train", "USINGLE1": "train", "UVALID01": "validation", "UTEST001": "test"}


def _block(
    n: int,
    user: str,
    days: str,
    session: str,
    fmt: str,
    prompt: str | None,
    words: list[str],
    labels: list[str] | None,
) -> str:
    native = f"N{n:09d}"
    head = f"# prompt:{prompt}\n" if prompt is not None else ""
    head += (
        f"# user:{user}  countries:CO  days:{days}  client:web  session:{session}  "
        f"format:{fmt}  time:5\n"
    )
    lines = []
    for i, w in enumerate(words):
        cols = f"{native}{i + 1:02d}  {w}  X  m  ROOT  0"
        if labels is not None:
            cols += f"  {labels[i]}"
        lines.append(cols)
    return head + "\n".join(lines) + "\n\n"


def _key(n: int, labels: list[str]) -> str:
    return "".join(f"N{n:09d}{i + 1:02d} {lab}\n" for i, lab in enumerate(labels))


class World:
    """A synthetic root; ``heldout`` rewrites every validation/test label (inline and key)."""

    def __init__(self, root: Path, heldout: Callable[[int], str] = lambda i: "0") -> None:
        self.root = root
        self.heldout = heldout
        self.build_files()

    def build_files(self) -> None:
        ds = self.root / "datasets"
        ds.mkdir(parents=True, exist_ok=True)
        h = self.heldout
        # provider TRAIN file (7 columns)
        train = ""
        train += _block(
            1,
            "UTRAIN01",
            "0.100",
            "lesson",
            "reverse_translate",
            "Yo tengo una casa",
            ["I", "have", "a", "house"],
            ["0", "1", "0", "0"],
        )
        train += _block(
            2,
            "UTRAIN01",
            "0.100",
            "practice",
            "reverse_tap",
            "Yo tengo una casa",
            ["I", "have", "a", "home"],
            ["0", "0", "0", "0"],
        )
        train += _block(
            3, "UTRAIN01", "0.200", "test", "listen", None, ["Good", "night"], ["0", "0"]
        )
        train += _block(
            4,
            "USINGLE1",
            "0.500",
            "lesson",
            "reverse_translate",
            "Ella es mi madre",
            ["She", "is", "my", "mother"],
            ["1", "0", "0", "0"],
        )
        train += _block(
            5,
            "UVALID01",
            "0.100",
            "lesson",
            "reverse_translate",
            "Yo tengo una casa",
            ["I", "have", "a", "house"],
            [h(i) for i in range(4)],
        )
        train += _block(
            6,
            "UTEST001",
            "0.300",
            "practice",
            "reverse_tap",
            "Ella es mi madre",
            ["She", "is", "my", "mother"],
            [h(i) for i in range(4)],
        )
        (ds / "en_es.slam.20190204.train").write_text(train, encoding="utf-8")
        # provider DEV (6 columns + key): a later slice of the same students
        dev = _block(
            7,
            "UTRAIN01",
            "1.000",
            "lesson",
            "reverse_translate",
            "Ellos son mis amigos",
            ["They", "are", "my", "friends"],
            None,
        )
        dev += _block(
            8,
            "UVALID01",
            "1.000",
            "lesson",
            "reverse_tap",
            "Ella es mi madre",
            ["She", "is", "my", "mother"],
            None,
        )
        (ds / "en_es.slam.20190204.dev").write_text(dev, encoding="utf-8")
        (ds / "en_es.slam.20190204.dev.key").write_text(
            _key(7, ["0", "0", "0", "1"]) + _key(8, [h(i) for i in range(4)]), encoding="utf-8"
        )
        # provider TEST
        test = _block(
            9,
            "UTEST001",
            "2.000",
            "test",
            "reverse_translate",
            "Yo tengo una casa",
            ["I", "have", "a", "house"],
            None,
        )
        test += _block(
            10,
            "UTRAIN01",
            "2.000",
            "lesson",
            "reverse_translate",
            "Nosotros tenemos un perro",
            ["We", "have", "a", "dog"],
            None,
        )
        (ds / "en_es.slam.20190204.test").write_text(test, encoding="utf-8")
        (ds / "en_es.slam.20190204.test.key").write_text(
            _key(9, [h(i) for i in range(4)]) + _key(10, ["0", "0", "0", "0"]), encoding="utf-8"
        )
        # frozen split
        man = self.root / "data" / "manifests"
        man.mkdir(parents=True, exist_ok=True)
        rows = ["student_ref,track,group_key,split,history_complete,n_exercises"]
        for user, split in sorted(USERS.items()):
            ref = student_ref_of(student_id("en_es", user))
            rows.append(f"{ref},en_es,g{user},{split},true,1")
        text = "\n".join(rows) + "\n"
        (man / "split-v1.csv").write_text(text, encoding="utf-8", newline="")
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        (man / "split-v1.json").write_text(
            json.dumps(
                {
                    "csv_sha256": sha,
                    "assignment_table_sha256": "a" * 64,
                    "parameters_sha256": "b" * 64,
                    "algorithm": "hash-largest-remainder",
                }
            ),
            encoding="utf-8",
        )
        # STAPLE en_pt gold files
        sd = ds / "staple-2020" / "en_pt"
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "train.en_pt.2020-01-13.gold.txt").write_text(
            "prompt_aaaa1|Hello, how are you?\nolá, como vai?|0.5\noi, como vai você?|0.5\n"
            "tudo bem?|0.1\n\nprompt_bbbb2|I have a house.\neu tenho uma casa.|0.7\n"
            "eu tenho um lar.|0.3\n",
            encoding="utf-8",
        )
        (sd / "dev.en_pt.2020-02-20.gold.txt").write_text(
            "prompt_cccc3|Good night.\nboa noite.|1.0\n", encoding="utf-8"
        )
        (sd / "test.en_pt.2020-02-20.gold.txt").write_text(
            "prompt_dddd4|Thank you.\nobrigado.|0.6\nobrigada.|0.4\n", encoding="utf-8"
        )

    def build(self, out_name: str = "out") -> dict[str, object]:
        return g1run.build(
            self.root,
            self.root / out_name,
            implementation_commit="0" * 40,
            guard=True,
            write_tracked_manifest=False,
        )


@pytest.fixture()
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def _events(root: Path, out: str, split: str) -> list[dict[str, str]]:
    return ident.read_csv_gz(root / out / k.ARTIFACTS[f"slam_events_{split}"])


# --------------------------------------------------------------------------- identity


def test_prompt_key_golden_payload() -> None:
    expected = hashlib.sha256(
        json.dumps(
            {
                "schema_version": "prompt-identity-v1",
                "language": "es",
                "normalized_prompt": "Ella es mi madre.",
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert ident.prompt_key("es", "  Ella es   mi madre.\t") == expected


def test_normalization_is_conservative() -> None:
    nfd = unicodedata.normalize("NFD", "Qué tal")
    assert ident.normalize_prompt(nfd) == "Qué tal"  # NFC composition only
    assert ident.prompt_key("es", nfd) == ident.prompt_key("es", "Qué tal")
    assert ident.prompt_key("es", "Qué tal") != ident.prompt_key("es", "Que tal")  # accents kept
    assert ident.prompt_key("es", "Hola") != ident.prompt_key("es", "hola")  # case kept
    assert ident.prompt_key("es", "Hola.") != ident.prompt_key("es", "Hola")  # punctuation kept
    assert ident.prompt_key("es", "Hola") != ident.prompt_key("en", "Hola")  # language is part
    assert ident.normalize_prompt("a b") == "a b"  # NBSP is not folded
    assert ident.normalize_prompt("a \t b\r\n c  ") == "a b\nc"
    for text in ("  x  y ", "Ñandú\r\nA\tB", "¿Qué?  ", "é"):
        assert ident.normalize_prompt(text) == normalize(text)  # parity with the C0 normalizer


def test_canonical_hash_preserved_and_prompt_dedup(world: World) -> None:
    world.build()
    catalog = ident.read_csv_gz(world.root / "out" / k.ARTIFACTS["slam_exercise_catalog"])
    by_hash = {r["canonical_item_hash"]: r for r in catalog}
    expected = canonicalize_item(
        Evidence(
            "es",
            "en",
            "reverse_translate",
            "Yo tengo una casa",
            ("I", "have", "a", "house"),
            "ordered_reference_tokens",
        )
    ).item_hash
    assert expected in by_hash  # the C0 canonical hash is reused, not replaced
    # same prompt, different reference/modality -> distinct canonical items, ONE prompt identity
    casa = [r for r in catalog if r["original_prompt"] == "Yo tengo una casa"]
    assert len(casa) == 2 and len({r["prompt_key"] for r in casa}) == 1
    assert {r["modality"] for r in casa} == {"reverse_translate", "reverse_tap"}
    inventory = ident.read_csv_gz(world.root / "out" / k.ARTIFACTS["slam_prompt_inventory"])
    row = next(r for r in inventory if r["original_prompt"] == "Yo tengo una casa")
    assert row["canonical_item_count"] == "2"
    assert len(inventory) == len({r["prompt_key"] for r in catalog})
    mapping = ident.read_csv_gz(world.root / "out" / k.ARTIFACTS["slam_item_prompt_map"])
    assert len(mapping) == len(catalog) == len({m["canonical_item_hash"] for m in mapping})


# --------------------------------------------------------------------------- filters


def test_direction_modality_and_session_filters(world: World) -> None:
    m = world.build()
    all_events = [e for s in k.PROJECT_SPLITS for e in _events(world.root, "out", s)]
    assert {e["modality"] for e in all_events} == {"reverse_translate", "reverse_tap"}
    assert {e["direction"] for e in all_events} == {"es_to_en"}
    assert {e["track"] for e in all_events} == {"en_es"}
    assert {e["session_type"] for e in all_events} == {"lesson", "practice", "test"}
    assert len(all_events) == 9 and m["union_counts"]["metadata_eligible_events"] == 9  # type: ignore[index]
    # the listen block (native 3) is excluded and the session type 'test' is NOT
    assert not any(e["event_id"].endswith("N000000003") for e in all_events)
    assert any(e["session_type"] == "test" for e in all_events)
    reasons = m["exclusion_counts"]["reasons_non_exclusive"]  # type: ignore[index]
    assert reasons["unsupported_modality"]["total"] == 1
    assert m["selected_slam_direction"]["verified_strata"] == {  # type: ignore[index]
        "reverse_translate": True,
        "reverse_tap": True,
    }


def test_single_event_student_and_first_event_preserved(world: World) -> None:
    world.build()
    train = _events(world.root, "out", "train")
    ref = student_ref_of(student_id("en_es", "USINGLE1"))
    mine = [e for e in train if e["student_id"] == ref]
    assert len(mine) == 1 and mine[0]["original_event_order"] == "1"
    first = [e for e in train if e["student_id"] == student_ref_of(student_id("en_es", "UTRAIN01"))]
    assert min(int(e["original_event_order"]) for e in first) == 1  # first event kept


# --------------------------------------------------------------------------- split / outcomes


def test_split_integrity_and_provider_partition_metadata(world: World) -> None:
    m = world.build()
    sets = {s: {e["student_id"] for e in _events(world.root, "out", s)} for s in k.PROJECT_SPLITS}
    assert not (
        sets["train"] & sets["validation"]
        or sets["train"] & sets["test"]
        or sets["validation"] & sets["test"]
    )
    assert m["students_in_multiple_splits"] == 0
    train = _events(world.root, "out", "train")
    assert {e["original_split"] for e in train} == {"train", "dev", "test"}  # provider kept
    assert {e["frozen_split"] for e in train} == {"train"}


def test_split_overlap_is_a_blocker(tmp_path: Path) -> None:
    w = World(tmp_path)
    path = tmp_path / "data/manifests/split-v1.csv"
    text = path.read_text(encoding="utf-8")
    ref = student_ref_of(student_id("en_es", "UVALID01"))
    path.write_text(text + f"{ref},en_es,gX,train,true,1\n", encoding="utf-8", newline="")
    with pytest.raises(stream.SelectionError):
        g1run.load_split(w.root)


def test_training_only_outcomes_and_max_rule(world: World) -> None:
    world.build()
    out = ident.read_csv_gz(world.root / "out" / k.ARTIFACTS["slam_train_outcomes"])
    train = _events(world.root, "out", "train")
    assert {o["event_id"] for o in out} == {e["event_id"] for e in train}
    assert len(out) == len(train)
    y = {o["event_id"]: o["Y_error"] for o in out}
    ids = {n: f"slam.en_es.a.N{n:09d}" for n in range(1, 11)}
    assert y[ids[1]] == "1"  # one wrong token -> exercise error (max)
    assert y[ids[2]] == "0"
    assert y[ids[4]] == "1"
    assert y[ids[7]] == "1"  # label taken from the .key file for a frozen-train student
    assert y[ids[10]] == "0"
    held = {e["event_id"] for s in k.HELDOUT_SPLITS for e in _events(world.root, "out", s)}
    assert not held & set(y)
    assert tuple(out[0]) == k.OUTCOME_COLUMNS


def test_heldout_outcome_changes_do_not_alter_anything(tmp_path: Path) -> None:
    a = World(tmp_path / "a", heldout=lambda i: "0")
    b = World(tmp_path / "b", heldout=lambda i: ["1", "1", "1", "1"][i])
    c = World(tmp_path / "c", heldout=lambda i: ["Z", "", "99", "-"][i])  # even malformed
    ma, mb, mc = a.build(), b.build(), c.build()
    fa = ma["semantic_fingerprint"]["value"]  # type: ignore[index]
    assert fa == mb["semantic_fingerprint"]["value"] == mc["semantic_fingerprint"]["value"]  # type: ignore[index]
    for name in k.ARTIFACTS:
        want = ma["artifact_semantic_fingerprints"][name]  # type: ignore[index]
        assert mb["artifact_semantic_fingerprints"][name] == want, name  # type: ignore[index]
        assert mc["artifact_semantic_fingerprints"][name] == want, name  # type: ignore[index]
    # the raw source files DO differ (they hold the reserved labels): inputs fingerprint differs
    assert ma["inputs_fingerprint"] != mb["inputs_fingerprint"]
    assert ma["counts_by_split"] == mb["counts_by_split"] == mc["counts_by_split"]
    # instrumented evidence: labels were decoded only for frozen-train students
    for m in (ma, mb, mc):
        assert set(m["operational"]["label_decodes_by_split"]) == {"train"}  # type: ignore[index]


def test_decode_label_refuses_heldout() -> None:
    counter: Counter[str] = Counter()
    assert stream.decode_label(counter, "train", "1") == 1
    assert stream.decode_label(counter, "train", "x") is None
    with pytest.raises(AssertionError):
        stream.decode_label(counter, "validation", "1")


def test_invalid_train_outcome_excluded_but_heldout_never_checked(tmp_path: Path) -> None:
    w = World(tmp_path, heldout=lambda i: "?")
    path = tmp_path / "datasets/en_es.slam.20190204.train"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "N00000000401  She  X  m  ROOT  0  1", "N00000000401  She  X  m  ROOT  0  7"
        ),
        encoding="utf-8",
    )
    m = w.build()
    reasons = m["exclusion_counts"]["reasons_non_exclusive"]["train_outcome_invalid"]  # type: ignore[index]
    assert reasons["train"] == 1 and reasons["validation"] == 0 and reasons["test"] == 0
    assert m["counts_by_split"]["validation"]["metadata_eligible_events"] == 2  # type: ignore[index]


# --------------------------------------------------------------------------- chronology


def test_temporal_order_ties_and_violations(world: World) -> None:
    world.build()
    train = _events(world.root, "out", "train")
    mine = sorted(
        (e for e in train if e["student_id"] == student_ref_of(student_id("en_es", "UTRAIN01"))),
        key=lambda e: int(e["original_event_order"]),
    )
    days = [float(e["days"]) for e in mine]
    assert days == sorted(days)
    assert [e["original_split"] for e in mine] == ["train", "train", "dev", "test"]
    assert [e["days_tie_with_previous"] for e in mine][:2] == ["0", "1"]  # equal days flagged
    assert [e["days"] for e in mine][0] == "0.100"  # verbatim, no fabricated precision


def test_chronology_violation_excluded(tmp_path: Path) -> None:
    w = World(tmp_path)
    path = tmp_path / "datasets/en_es.slam.20190204.test"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "days:2.000  client:web  session:lesson", "days:0.050  client:web  session:lesson"
        ),
        encoding="utf-8",
    )
    m = w.build()
    assert m["exclusion_counts"]["reasons_non_exclusive"]["chronology_invalid"]["total"] == 1  # type: ignore[index]


# --------------------------------------------------------------------------- STAPLE


def test_staple_accepted_translations_preserved(world: World) -> None:
    m = world.build()
    bank = ident.read_jsonl_gz(world.root / "out" / k.ARTIFACTS["staple_exercise_bank"])
    assert len(bank) == 4
    hello = next(r for r in bank if r["original_prompt"].startswith("Hello"))
    assert [a["text"] for a in hello["accepted_translations"]] == [
        "olá, como vai?",
        "oi, como vai você?",
        "tudo bem?",
    ]  # file order kept
    assert hello["designated_reference"] == "olá, como vai?"  # highest weight, tie -> first
    assert hello["accepted_translation_count"] == 3
    summary = m["selected_staple_subset"]["summary"]  # type: ignore[index]
    assert summary["canonical_exercises"] == 4 and summary["accepted_translation_total"] == 8
    assert summary["student_outcomes"] == 0 and summary["student_histories"] == 0
    assert all(
        set(r)
        <= {
            "canonical_exercise_id",
            "prompt_key",
            "original_prompt",
            "normalized_prompt",
            "prompt_language",
            "response_language",
            "direction",
            "designated_reference",
            "designated_reference_rule",
            "accepted_translations",
            "accepted_translation_count",
            "source_provenance",
            "licence_note",
        }
        for r in bank
    )
    inv = ident.read_csv_gz(world.root / "out" / k.ARTIFACTS["staple_prompt_inventory"])
    assert [c for c in inv[0]][:7] == list(k.INVENTORY_COMMON)  # same labeling interface


def test_staple_parser_rejects_malformed(tmp_path: Path) -> None:
    p = tmp_path / "g.txt"
    p.write_text("not a header\n", encoding="utf-8")
    with pytest.raises(stp.StapleError):
        stp.parse_gold(p)


# --------------------------------------------------------------------------- integrity / determinism


def test_referential_integrity_checks_pass(world: World) -> None:
    world.build()
    results = verify_artifacts(world.root, world.root / "out")
    failed = [r for r in results if r["status"] != "pass"]
    assert not failed, failed


def test_deterministic_fingerprint_and_idempotent_regeneration(world: World) -> None:
    m1 = world.build("out1")
    m2 = world.build("out2")
    assert m1["semantic_fingerprint"] == m2["semantic_fingerprint"]
    for name, rel in k.ARTIFACTS.items():
        b1 = (world.root / "out1" / rel).read_bytes()
        b2 = (world.root / "out2" / rel).read_bytes()
        assert b1 == b2, name  # gzip header is fixed, so even the compressed bytes agree
    before = {p: p.read_bytes() for p in (world.root / "out1").rglob("*") if p.is_file()}
    world.build("out1")  # regenerate in place
    for p, data in before.items():
        if p.name != "g1_selection_manifest.json":
            assert p.read_bytes() == data, p.name


def test_fingerprint_excludes_volatile_values(world: World) -> None:
    m = world.build()
    assert "implementation_git_commit" in m and "operational" in m
    changed = dict(m)
    changed["implementation_git_commit"] = "f" * 40
    changed["operational"] = {"runtime_seconds": 12345}
    assert g1run.semantic_fingerprint(changed) == m["semantic_fingerprint"]["value"]  # type: ignore[index]
    changed["union_counts"] = {"metadata_eligible_events": 1}
    assert g1run.semantic_fingerprint(changed) != m["semantic_fingerprint"]["value"]  # type: ignore[index]


def test_manifest_has_required_keys(world: World) -> None:
    m = world.build()
    required = [
        "specification_version",
        "base_git_commit",
        "implementation_git_commit",
        "dataset_releases",
        "source_file_paths",
        "source_file_sha256",
        "selected_slam_track",
        "selected_slam_direction",
        "selected_staple_subset",
        "included_modalities",
        "excluded_modalities",
        "included_session_types",
        "minimum_history_policy",
        "prompt_provenance_policy",
        "event_identity_contract",
        "prompt_identity_contract",
        "normalization_rules",
        "outcome_contract",
        "heldout_outcome_policy",
        "split_contract_version",
        "split_fingerprint",
        "schema_versions",
        "counts_by_split",
        "union_counts",
        "exclusion_counts",
        "artifact_paths",
        "artifact_semantic_fingerprints",
        "shared_taxonomy_contract",
        "model_scope",
        "licensing_status",
        "known_limitations",
    ]
    assert not [key for key in required if key not in m]
    assert m["schema_version"] == "g1-selection-v1"
    assert m["shared_taxonomy_contract"]["equivalence_empirically_verified"] is False  # type: ignore[index]


def test_protected_files_unchanged(world: World) -> None:
    tax = world.root / "data/taxonomy"
    tax.mkdir(parents=True)
    (tax / "linguistic-presence-c063-v1.json").write_text("{}", encoding="utf-8")
    m = world.build()
    assert m["operational"]["protected_files_changed"] == []  # type: ignore[index]
    assert m["operational"]["protected_files_checked"] >= 3  # type: ignore[index]


def test_csv_artifact_is_valid_csv(world: World) -> None:
    world.build()
    import gzip

    with gzip.open(world.root / "out" / k.ARTIFACTS["slam_events_train"], "rt", newline="") as fh:
        rows = list(csv.reader(fh))
    assert tuple(rows[0]) == k.EVENT_COLUMNS and all(len(r) == len(rows[0]) for r in rows)

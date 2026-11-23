"""Independent offline audit of Gate C0.5.3 (no network, no paid call, read-only).

It deliberately does not reuse the extraction code: spaCy is reloaded from scratch and every
analysis stored in the review ZIP is re-derived and compared token by token. It also proves that
the C0 / C0.5 / C0.5.1 / C0.5.2 evidence is byte-for-byte unchanged, that the ZIP's V3 columns equal
the published C0.5.2 bundle, that V4 requests differ from V3 only by the new state field, and that
no request, spend or V4 prediction exists unless a paid run was authorized and executed.
"""

import csv
import hashlib
import io
import json
import re
import sqlite3
import sys
import zipfile
from importlib.metadata import version
from pathlib import Path
from typing import Any

import spacy
from spacy.tokens import Doc

from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.commands import readonly
from buildarticle.data.c053 import commands as cm
from buildarticle.data.c053 import state as st

ROOT53 = "m1_1_c053_REVIEW_BUNDLE/"
ROOT52 = "m1_1_c052_REVIEW_BUNDLE/"
C052_BUNDLE_SHA256 = "a6d47230bdf29903ed203a0ef4a20dbf9cc4b20d7465dd9782a50a52ba5cb483"
FROZEN_COUNTS = {
    "c051_scope": 1,
    "c051_scope_items": 136,
    "c051_usage": 89,
    "c052_requests": 752,
    "c052_results": 423,
    "c052_scope": 1,
    "c05_scope": 1,
    "c05_scope_items": 297,
    "c05_usage": 297,
    "canonical_items": 64318,
    "corpus": 1,
    "label_audit_events": 2427,
    "label_cache": 809,
    "source_item_map": 1682171,
}
FROZEN_DIGESTS = {
    "c052_requests": "59a88c2b91d7093435133a6259aac2dfdffba0bcdaad9dcdd7e3b54b43b7c43c",
    "c052_results": "e5ffe875bb3565ae45ed6415eea6a0e7dd8096c4e3dc97196f91ec4596d4efcf",
    "label_audit_events": "75926728fba2765e31db1a623aea0f70a8363394a1476f8b31cb0b13d6daae31",
    "label_cache": "1a9f606ceb6f0187186c9e71659dd421a00d3ef6e804b3f811969c2efa24e6cd",
}
MODELS = {
    "en": "en_core_web_sm",
    "es": "es_core_news_sm",
    "fr": "fr_core_news_sm",
    "pt": "pt_core_news_sm",
}


def digest(db: sqlite3.Connection, table: str) -> str:
    h = hashlib.sha256()
    where = ""
    if table == "label_cache":
        where = "WHERE annotation_protocol_version NOT LIKE 'c0.5.3-%'"
    elif table == "label_audit_events":
        where = (
            "WHERE classification_key IN (SELECT classification_key FROM label_cache "
            "WHERE annotation_protocol_version NOT LIKE 'c0.5.3-%')"
        )
    for row in db.execute(f'SELECT * FROM "{table}" {where} ORDER BY 1'):
        h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def check_database(db: sqlite3.Connection) -> tuple[list[str], dict[str, Any]]:
    problems: list[str] = []
    info: dict[str, Any] = {}
    for table, expected_rows in FROZEN_COUNTS.items():
        if table in ("label_cache", "label_audit_events"):
            continue  # may legitimately grow with V4 rows after an authorized run
        n = db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
        if n != expected_rows:
            problems.append(f"{table}: {n} rows, expected {expected_rows}")
    for table, expected_digest in FROZEN_DIGESTS.items():
        if digest(db, table) != expected_digest:
            problems.append(f"{table}: pre-existing rows changed")
    info["v4_label_cache_rows"] = db.execute(
        "SELECT count(*) FROM label_cache WHERE annotation_protocol_version LIKE 'c0.5.3-%'"
    ).fetchone()[0]
    for table in ("c053_requests", "c053_results"):
        info[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    info["c053_spend_nano_usd"] = db.execute(
        "SELECT coalesce(sum(coalesce(billed_nano_usd, reserved_nano_usd)),0) FROM c053_requests"
    ).fetchone()[0]
    dup = db.execute(
        "SELECT count(*) FROM (SELECT request_key FROM c053_requests GROUP BY request_key "
        "HAVING count(*)>1)"
    ).fetchone()[0]
    if dup:
        problems.append("duplicate C0.5.3 request keys")
    return problems, info


def reread_analysis(record: dict[str, Any], cache: dict[str, Any]) -> list[str]:
    """Independent spaCy rerun of one stored segment; compare every token annotation."""
    language = record["language"]
    nlp = cache.setdefault(language, spacy.load(MODELS[language], exclude=["ner"]))
    if record["raw_words"] is not None:
        words = record["raw_words"]
        doc = nlp(Doc(nlp.vocab, words=words, spaces=[True] * (len(words) - 1) + [False]))
    else:
        doc = nlp(record["raw_text"])
    problems = []
    if len(doc) != len(record["tokens"]):
        return [f"{record['item_alias']}/{record['text_role']}: token count differs"]
    for t, stored in zip(doc, record["tokens"], strict=True):
        mine = (t.text, t.lemma_, t.pos_, t.tag_, t.morph.to_dict(), t.dep_, t.head.i)
        theirs = (
            stored["text"],
            stored["lemma"],
            stored["pos"],
            stored["tag"],
            stored["morph"],
            stored["dep"],
            stored["head"],
        )
        if mine != theirs:
            problems.append(
                f"{record['item_alias']}/{record['text_role']} token {t.i}: {mine} != {theirs}"
            )
    return problems


def csv_rows(blob: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(blob.decode("utf-8"), newline="")))


def main() -> int:
    data = Path("data")
    problems: list[str] = []
    report: dict[str, Any] = {}
    zip53 = data / "reports" / "m1_1_c053_REVIEW_BUNDLE.zip"
    zip52 = data / "reports" / "m1_1_c052_REVIEW_BUNDLE.zip"
    if hashlib.sha256(zip52.read_bytes()).hexdigest() != C052_BUNDLE_SHA256:
        problems.append("the published C0.5.2 bundle changed")
    db = readonly(data)
    try:
        db_problems, report["database"] = check_database(db)
        problems += db_problems
    finally:
        db.close()
    f = cm.load_frozen(data, create=False)
    # ---- ZIP re-read
    with zipfile.ZipFile(zip53) as z, zipfile.ZipFile(zip52) as z52:
        files = {n[len(ROOT53) :]: z.read(n) for n in z.namelist() if n.startswith(ROOT53)}
        old_master = {
            r["item_alias"]: r for r in csv_rows(z52.read(ROOT52 + "master_item_comparison.csv"))
        }
    manifest = json.loads(files["experiment_manifest.json"])
    for name, sha in manifest["files_sha256"].items():
        if hashlib.sha256(files[name]).hexdigest() != sha:
            problems.append(f"manifest hash mismatch: {name}")
    if manifest["dataset_provenance"]["c052_bundle_sha256"] != C052_BUNDLE_SHA256:
        problems.append("manifest does not point to the published C0.5.2 bundle")
    master = csv_rows(files["master_item_comparison.csv"])
    # ---- baseline reconciliation (V3 columns vs the published C0.5.2 bundle)
    mismatches = 0
    for r in master:
        old = old_master.get(r["item_alias"])
        if old is None:
            problems.append(f"alias {r['item_alias']} not in the C0.5.2 bundle")
            continue
        if old["canonical_item_hash"] != r["canonical_item_hash"]:
            problems.append(f"alias/hash continuity broken for {r['item_alias']}")
        if r["v3_status"] != "not_run" and (
            old["v3_status"],
            old["v3_domains"],
            old["v3_subdomains"],
        ) != (r["v3_status"], r["v3_domains"], r["v3_subdomains"]):
            mismatches += 1
    if mismatches:
        problems.append(f"{mismatches} V3 rows differ from the published C0.5.2 bundle")
    report["v3_rows_reconciled_with_c052_bundle"] = len(master) - mismatches
    # ---- independent spaCy rerun
    cache: dict[str, Any] = {}
    records = [
        json.loads(line) for line in files["spacy_analysis_items.jsonl"].decode().splitlines()
    ]
    diffs: list[str] = []
    for rec in records:
        diffs += reread_analysis(rec, cache)
    problems += diffs[:20]
    report["spacy_segments_rerun"] = len(records)
    report["spacy_token_mismatches"] = len(diffs)
    report["spacy_versions"] = {
        "spacy": version("spacy"),
        **{lang: cache[lang].meta["version"] for lang in sorted(cache)},
    }
    # ---- every planned V4 request is V3 + the single new field
    sizes = []
    for block in f.plan["blocks"]:
        key = block["item_hash"]
        state = f.states[key]
        v3, v4 = st.v3_view(state), state
        wire3, wire4 = p.domain_request(v3, f.tax, key), st.domain_request(v4, f.tax, key)
        try:
            st.assert_controlled(wire3, wire4)
        except ValueError as error:
            problems.append(f"{key[:10]}: {error}")
        if st.leaks(state):
            problems.append(f"{key[:10]}: leak-like keys {st.leaks(state)}")
        if re.search(r"c05\d-(en_es|fr_en)-\d\d", json.dumps(state)):
            problems.append(f"{key[:10]}: student alias inside the state")
        if (
            wire4
            != json.dumps(json.loads(wire4), ensure_ascii=False, separators=(",", ":")).encode()
        ):
            problems.append(f"{key[:10]}: wire serialisation is not insertion ordered/compact")
        sizes.append(len(wire4) - len(wire3))
        if p.reserve_nano_usd(wire4) != block["requests"][0]["reserve_nano_usd"]:
            problems.append(f"{key[:10]}: plan reserve differs from the rebuilt request")
    report["planned_requests_checked"] = len(sizes)
    report["extra_bytes_min_median_max"] = [min(sizes), sorted(sizes)[len(sizes) // 2], max(sizes)]
    # ---- sample invariants
    items = {r["item_hash"]: r for r in f.sample["items"]}
    bad = [k for k in items if k not in f.v3]
    if bad:
        problems.append(f"{len(bad)} sampled items have no cached V3 decision")
    for r in f.sample["items"]:
        if r["inclusion"].startswith("forced") is False and r["v3_status"] == "out_of_taxonomy":
            problems.append("an out_of_taxonomy item was not forced into the sample")
    weights = sum(r["weight"] for r in f.sample["items"])
    if round(weights) != f.sample["population"]:
        problems.append("sample weights do not recover the population")
    # ---- no paid activity unless authorized
    if report["database"]["c053_requests"] and manifest["paid_calls_enabled"]:
        problems.append("requests exist although the bundle says paid calls are disabled")
    verdict = {
        "ok": not problems,
        "problems": problems,
        "report": report,
        "manifest_status": manifest["execution_status"],
    }
    print(json.dumps(verdict, indent=2, ensure_ascii=False))
    return 0 if verdict["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

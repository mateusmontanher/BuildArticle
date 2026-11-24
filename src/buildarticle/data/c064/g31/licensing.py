"""P1: per-corpus licensing and external-processing preflight (must be frozen before any corpus text is transmitted).

Evidence was collected in G3.1-FC from authoritative public sources (Harvard Dataverse API records, the official
CodaLab competition terms, the official shared-task site, the Creative Commons deed) and from files that ship with the
local data. No corpus text was sent to any search engine or web tool. ``assert_permitted`` is the gate used by every
transmission code path of this stage.
"""

import json
from typing import Any

from buildarticle.data.c064.g31 import common as c

RETRIEVAL_DATE = "2026-11-24"
STATUSES = (
    "VERIFIED",
    "UNVERIFIED",
    "PROCESSING_PERMITTED",
    "PROCESSING_UNRESOLVED",
    "PROCESSING_PROHIBITED",
)
CC_NOTE = (
    "CC BY-NC 4.0 (deed, retrieved 2026-11-24): share and adapt for NonCommercial purposes only; give appropriate "
    "credit, link the license and indicate changes; no additional restrictions on others. The deed is silent about "
    "processing by third-party services; NonCommercial is defined by the purpose of the use, not by who runs the "
    "computation."
)
COMMON_CONDITIONS = [
    "The NonCommercial purpose of the project is a fact about the researcher's use. It is declared by the researcher's "
    "research framing and cannot be verified by the executor; the researcher must confirm it before scale execution.",
    "Provider-side handling (retention, training use) of text sent through the researcher's Claude Code subscription is "
    "not documented in any licensor source and was not verified; it is a researcher-side condition.",
]

SLAM: dict[str, Any] = {
    "dataset": "SLAM-2018 (Duolingo Shared Task on Second Language Acquisition Modeling)",
    "release": "Dataverse version 4.0 (released 2019-02-13); local files named *.slam.20190204",
    "subset": "en_es track, as frozen in the G1 selection manifest (selected_slam_track en_es; Spanish-source prompts, es>en direction)",
    "source": "https://doi.org/10.7910/DVN/8SWHNO (Harvard Dataverse API record, retrieved 2026-11-24) and datasets/LICENSE.md, datasets/CHANGELOG.md, datasets/CITING.md shipped with the local copy",
    "license_identifier": "CC-BY-NC-4.0",
    "license_evidence": [
        "Dataverse record: termsOfUse/notesText 'This work is released under the Creative Commons Attribution-NonCommercial 4.0 International License (CC BY-NC 4.0)'; latest version 4.0, released 2019-02-13.",
        "Local datasets/LICENSE.md line 5 carries the identical sentence, headed by the identical dataset title ('Data for the 2018 Duolingo Shared Task on Second Language Acquisition Modeling (SLAM)').",
        "Local datasets/CHANGELOG.md is titled with the same dataset title and its latest entry is 4.0 dated February 13, 2019, identical to the Dataverse release.",
        "Local datasets/CITING.md cites DOI 10.7910/DVN/8SWHNO.",
        CC_NOTE,
    ],
    "license_verification_status": "VERIFIED",
    "correspondence_local_to_licensed_source": "release level: license text, title, changelog version/date and DOI of the local copy match the Dataverse record. Byte level: not verifiable, because Dataverse publishes MD5 only for the .tar.gz archives and the local files are extracted/renamed (slam.20190204 names do not appear in the Dataverse listing).",
    "external_processing_status": "PROCESSING_PERMITTED",
    "external_processing_basis": "CC BY-NC 4.0 permits reproduction and sharing for NonCommercial purposes and states no restriction on service providers; no licensor source (Dataverse record, shipped LICENSE.md) adds any. The use is automated linguistic annotation of exercise prompts for academic research.",
    "required_attribution": "Cite B. Settles, C. Brust, E. Gustafson, M. Hagiwara and N. Madnani (2018), Second Language Acquisition Modeling, BEA workshop, ACL (DOI 10.7910/DVN/8SWHNO); give the CC BY-NC 4.0 license link; indicate that prompts were annotated and aggregated (changes).",
    "distribution_constraints": "NonCommercial only. This stage distributes no corpus text: the review bundle holds only structured labels over opaque ids, aggregates and author-written fixtures. Original prompts remain in git-ignored local storage.",
    "retrieval_date": RETRIEVAL_DATE,
    "authorization_decision": "AUTHORIZE external classification of SLAM training-present prompts under the frozen protocol, subject to the common conditions. Reserved held-out-only prompts stay DEFERRED.",
    "remaining_uncertainties": COMMON_CONDITIONS
    + [
        "The 2018 shared-task web page (sharedtask.duolingo.com/2018.html) was retrieved but is not a licensing instrument and was not relied upon."
    ],
}

STAPLE: dict[str, Any] = {
    "dataset": "STAPLE-2020 (Duolingo Shared Task on Simultaneous Translation And Paraphrase for Language Education)",
    "release": "Dataverse record version 6.0 (RELEASED 2020-05-26); local copy is the non-blind full-data release (datasets/staple-2020/README.txt: 'non-blind release of all splits'), gold files dated 2020-01-13 (train) and 2020-02-20 (dev, test)",
    "subset": "en_pt (English prompts, Portuguese accepted translations): train 4000 / dev 500 / test 500 prompts",
    "source": "https://doi.org/10.7910/DVN/38OJR6 (Harvard Dataverse API record), https://competitions.codalab.org/api/competition/23643/ (official competition pages incl. Terms and Conditions), https://sharedtask.duolingo.com/ (official data table)",
    "license_identifier": "CC-BY-NC-4.0",
    "license_evidence": [
        "Dataverse record DVN/38OJR6 ('Data for the 2020 Duolingo Shared Task on Simultaneous Translation And Paraphrase for Language Education (STAPLE)', author Duolingo): termsOfUse and notesText 'This work is released under the Creative Commons Attribution-NonCommercial 4.0 International License (CC BY-NC 4.0)'; four files, none access-restricted: staple-2020-train, -dev-blind, -test-blind and -full-data tarballs.",
        "Official CodaLab competition 23643, page 'Terms and Conditions' (public API record): 'The shared task data set is released under the Creative Commons Attribution-NonCommercial 4.0 International License (CC BY-NC 4.0).'",
        "The GitHub repository duolingo/duolingo-sharedtask-2020 and its README state no license (no LICENSE file); this concerns the starter code, not the data, and does not contradict the two data statements.",
        CC_NOTE,
    ],
    "license_verification_status": "VERIFIED",
    "correspondence_local_to_licensed_source": "release and subset level. The official shared-task table lists en_pt as 4000/500/500 prompts with 526,466/60,294/67,865 accepted translations (total 5,000 prompts and 654,625 accepted translations). The local gold files, counted in this stage (counts only), give exactly 4000/526,466, 500/60,294 and 500/67,865. File names and the local README text match the Dataverse file descriptions. Byte level: not verifiable (Dataverse publishes MD5 only for tarballs; the local files are extracted). The local folder itself ships no license text.",
    "external_processing_status": "PROCESSING_PERMITTED",
    "external_processing_basis": "Same instrument and same reasoning as SLAM: two independent official sources state CC BY-NC 4.0 with no further condition, and neither restricts service providers.",
    "required_attribution": "Cite Stephen Mayhew, Klinton Bicknell, Chris Brust, Bill McDowell, Will Monroe and Burr Settles (2020), Simultaneous Translation And Paraphrase for Language Education, ACL WNGT; give the CC BY-NC 4.0 link; indicate changes.",
    "distribution_constraints": "NonCommercial only. No STAPLE text is distributed in the G3.1 bundle.",
    "retrieval_date": RETRIEVAL_DATE,
    "authorization_decision": "AUTHORIZE-IN-PRINCIPLE (license and processing conditions verified), but G3.1-FC transmits no STAPLE text: the errata are covered by author-created English fixtures, so no additional exposure is needed. Any STAPLE scale processing still awaits the researcher's decision and attestation of the common conditions.",
    "remaining_uncertainties": COMMON_CONDITIONS
    + [
        "Byte-level identity between the local extracted files and the Dataverse tarballs was not verified.",
        "The G3 transmissions of 39 STAPLE prompts x 2 classification passes and 35 STAPLE prompts for reference annotation preceded this verification. The license now verified would have permitted them, but compliance cannot be claimed retroactively: the procedural deviation stays on record.",
    ],
}

CORPORA: dict[str, dict[str, Any]] = {"slam": SLAM, "staple": STAPLE}

HISTORICAL_DEVIATION = """# Historical processing deviation (G3) — preserved, not repeated

During G3, before any license verification existed, the following STAPLE (en_pt) texts were transmitted to external
model workers (native Claude Code Agent tool):

| Transmission | STAPLE prompts | Outputs / annotations |
|---|---|---|
| Haiku classification, targeted regression (2 passes) | 9 | 18 |
| Haiku classification, fresh sample (2 passes) | 30 | 60 |
| Total Haiku classification | 39 prompts x 2 passes | 78 |
| Blind reference annotation A1 (G2 pilot prompts) | 20 | 20 |
| Blind reference annotation A4 (fresh sample) | 15 | 15 |
| Total reference annotation | 35 prompts | 35 |

Counts were recomputed in G3.1-FC from the G3 artifacts (counts only; no prompt text was read).

Status: the license of the data was verified afterwards (see staple_license_status.md): CC BY-NC 4.0, no stated restriction
on service providers. That outcome means the deviation is unlikely to have breached the license, but it was a procedural
deviation (transmission before verification). It is not retroactively cleared: the pilot outputs are kept with their
provenance, they are not discarded and they are not promoted to any production cache. G3.1-FC transmitted no STAPLE
text (see processing_preflight.json, transmitted_corpus_text).
"""


def preflight_document() -> dict[str, Any]:
    return {
        "stage": "G3.1-FC",
        "retrieval_date": RETRIEVAL_DATE,
        "preflight_frozen_before_any_transmission": True,
        "records": CORPORA,
        "statuses_vocabulary": list(STATUSES),
        "gate_rule": "a corpus may be transmitted only if license_verification_status == VERIFIED and external_processing_status == PROCESSING_PERMITTED; otherwise nothing from that corpus is sent to any model, agent or web tool",
        "planned_transmissions": {
            "slam": "up to 10 existing SLAM training-present prompts already inspected in G2/G3 (development or regression cases)",
            "staple": "none: author-created English fixtures replace STAPLE prompts",
            "author_fixtures": "author-created Spanish and English sentences (no license constraint)",
        },
        "reserved_held_out_only_slam_prompts": "DEFERRED; never transmitted in this stage",
        "transmitted_corpus_text": {
            "slam": 0,
            "staple": 0,
            "note": "updated by the execution manifest after inference",
        },
        "search_engine_policy": "no dataset prompt was submitted to any search engine or web tool during verification",
    }


def license_status_md(key: str) -> str:
    r = CORPORA[key]
    lines = [f"# {key.upper()} license status (G3.1-FC)", ""]
    for field in (
        "dataset",
        "release",
        "subset",
        "source",
        "license_identifier",
        "license_verification_status",
        "correspondence_local_to_licensed_source",
        "external_processing_status",
        "external_processing_basis",
        "required_attribution",
        "distribution_constraints",
        "retrieval_date",
        "authorization_decision",
    ):
        lines.append(f"- **{field}**: {r[field]}")
    lines += ["", "## license_evidence", ""]
    lines += [f"- {e}" for e in r["license_evidence"]]
    lines += ["", "## remaining_uncertainties", ""]
    lines += [f"- {u}" for u in r["remaining_uncertainties"]]
    return "\n".join(lines) + "\n"


def freeze() -> dict[str, Any]:
    """Write the preflight once, before inference; refuse to overwrite a differing frozen preflight."""
    doc = preflight_document()
    d = c.OUT / "licensing"
    files = {
        "processing_preflight.json": json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True)
        + "\n",
        "provenance_evidence.json": json.dumps(
            CORPORA, indent=2, ensure_ascii=False, sort_keys=True
        )
        + "\n",
        "slam_license_status.md": license_status_md("slam"),
        "staple_license_status.md": license_status_md("staple"),
        "historical_deviation_record.md": HISTORICAL_DEVIATION,
    }
    for name, text in files.items():
        p = d / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, text)
    sha = c.sha256_text(files["processing_preflight.json"])
    if not any(e["step"] == "p1_licensing_preflight_frozen" for e in c.read_log()):
        c.log_event("p1_licensing_preflight_frozen", preflight_sha256=sha)
    return {"preflight_sha256": sha}


def load_preflight() -> dict[str, Any]:
    p = c.OUT / "licensing" / "processing_preflight.json"
    if not p.exists():
        raise PermissionError("licensing preflight not frozen: no corpus text may be transmitted")
    doc: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
    return doc


def assert_permitted(corpus: str) -> None:
    """Gate for every transmission path: raises unless the corpus is VERIFIED and PROCESSING_PERMITTED."""
    if corpus == "author_fixture":
        return
    rec = load_preflight()["records"].get(corpus)
    if rec is None:
        raise PermissionError(f"unknown corpus {corpus!r}: transmission refused")
    if rec["license_verification_status"] != "VERIFIED":
        raise PermissionError(f"{corpus}: license not VERIFIED")
    if rec["external_processing_status"] != "PROCESSING_PERMITTED":
        raise PermissionError(
            f"{corpus}: external processing is {rec['external_processing_status']}"
        )


def stage_policy(corpus: str) -> str:
    """Per-stage decision: STAPLE text is never transmitted in G3.1-FC even though processing is permitted."""
    return (
        "transmit_allowed"
        if corpus in ("slam", "author_fixture")
        else "no_transmission_in_this_stage"
    )


if __name__ == "__main__":
    print(freeze())

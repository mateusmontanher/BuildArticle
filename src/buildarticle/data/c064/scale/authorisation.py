"""Per-corpus authorisation gate (P0/P1). Corpus text may be written to a run directory only after this gate passes.

A phase is executable only when ALL of the following hold, evaluated independently per corpus:

* the G3.1-FC licensing preflight records the corpus as VERIFIED and PROCESSING_PERMITTED;
* the researcher record holds ``authorize_<phase>_<CORPUS> is True`` and the three attestations
  (``noncommercial_academic_purpose``, ``required_attribution_preserved``,
  ``external_processing_conditions_verified``) are literally ``True``;
* the record carries provenance (who/where/when, quoted statement).

No field is ever defaulted to true. Phase B (reserved SLAM prompts) is permanently refused in this stage.
"""

import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.scale import common as c

PHASES = {"A1": ("slam", "authorize_A1_SLAM"), "A2": ("staple", "authorize_A2_STAPLE")}
ATTESTATIONS = (
    "noncommercial_academic_purpose",
    "required_attribution_preserved",
    "external_processing_conditions_verified",
)
RECORD_FILE = c.OUT / "authorisation" / "phase_authorisation.json"
PREFLIGHT_FILE = c.G31_OUT / "licensing" / "processing_preflight.json"
SCHEMA = "c064-scale-authorisation-v1"


def template() -> dict[str, Any]:
    """The unfilled record: every researcher field is null (not recorded), never true."""
    rec = {
        phase: {
            "corpus": corpus,
            flag: None,
            **dict.fromkeys(ATTESTATIONS),
            "provenance": None,
        }
        for phase, (corpus, flag) in PHASES.items()
    }
    return {
        "schema": SCHEMA,
        "status": "NOT_RECORDED",
        "records": rec,
        "phase_B": {"status": "DEFERRED", "transmission": "refused in this stage"},
        "note": "Fields are set only from an explicit researcher confirmation present in the execution conversation; the implementation prompt alone is not an attestation.",
    }


def ensure_template(path: Path = RECORD_FILE) -> dict[str, Any]:
    """Create the unfilled record if absent; never overwrite an existing (possibly filled) record."""
    if path.exists():
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return data
    doc = template()
    c.write_text(path, json.dumps(doc, indent=2, sort_keys=True) + "\n")
    return doc


def load(path: Path = RECORD_FILE) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def record_confirmation(
    phase: str,
    *,
    authorize: bool,
    noncommercial_academic_purpose: bool,
    required_attribution_preserved: bool,
    external_processing_conditions_verified: bool,
    source: str,
    statement: str,
    recorded_at: str,
    path: Path = RECORD_FILE,
) -> dict[str, Any]:
    """Store an explicit researcher confirmation for ONE phase, with provenance. Use only on a real confirmation."""
    if phase not in PHASES:
        raise ValueError(f"phase {phase!r} cannot be authorised in this stage (A1 or A2 only)")
    if not (source.strip() and statement.strip()):
        raise ValueError("a confirmation requires its provenance: source and quoted statement")
    doc = ensure_template(path)
    corpus, flag = PHASES[phase]
    doc["records"][phase] = {
        "corpus": corpus,
        flag: authorize,
        "noncommercial_academic_purpose": noncommercial_academic_purpose,
        "required_attribution_preserved": required_attribution_preserved,
        "external_processing_conditions_verified": external_processing_conditions_verified,
        "provenance": {"source": source, "statement": statement, "recorded_at": recorded_at},
    }
    doc["status"] = "RECORDED"
    c.write_text(path, json.dumps(doc, indent=2, sort_keys=True) + "\n")
    c.log_event("p1_authorisation_recorded", phase=phase, authorize=authorize)
    return doc


def load_preflight(path: Path = PREFLIGHT_FILE) -> dict[str, Any]:
    if not path.exists():
        raise PermissionError("G3.1-FC licensing preflight is missing: no corpus text may be sent")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def blockers(
    phase: str,
    *,
    preflight: dict[str, Any] | None = None,
    record: dict[str, Any] | None = None,
) -> list[str]:
    """Blockers of ONE phase (empty = may transmit). Never looks at the other phase."""
    if phase == "B":
        return ["phase B (reserved SLAM prompts) is DEFERRED and refused in this stage"]
    if phase not in PHASES:
        return [f"unknown phase {phase!r}"]
    corpus, flag = PHASES[phase]
    out: list[str] = []
    pf = load_preflight() if preflight is None else preflight
    lic = pf["records"].get(corpus)
    if lic is None:
        out.append(f"{corpus}: no licensing record")
    else:
        if lic["license_verification_status"] != "VERIFIED":
            out.append(f"{corpus}: license not VERIFIED")
        if lic["external_processing_status"] != "PROCESSING_PERMITTED":
            out.append(f"{corpus}: external processing {lic['external_processing_status']}")
    rec_doc = load() if record is None else record
    rec = (rec_doc or {}).get("records", {}).get(phase)
    if rec is None:
        return [*out, f"no researcher confirmation recorded for {phase}"]
    if rec.get(flag) is not True:
        out.append(f"{flag} is not True")
    out += [f"{a} is not True" for a in ATTESTATIONS if rec.get(a) is not True]
    prov = rec.get("provenance")
    if not prov or not prov.get("source") or not prov.get("statement"):
        out.append("confirmation has no provenance (source and statement)")
    return out


def assert_transmission_permitted(
    phase: str,
    *,
    preflight: dict[str, Any] | None = None,
    record: dict[str, Any] | None = None,
) -> None:
    b = blockers(phase, preflight=preflight, record=record)
    if b:
        raise PermissionError(f"phase {phase}: transmission of corpus text refused: {b}")


def status(preflight: dict[str, Any] | None = None) -> dict[str, Any]:
    """Independent verdict per phase, for reports (no side effects)."""
    out: dict[str, Any] = {}
    for phase in ("A1", "A2", "B"):
        b = blockers(phase, preflight=preflight)
        out[phase] = {
            "status": "DEFERRED" if phase == "B" else ("AUTHORIZED" if not b else "NOT_AUTHORIZED"),
            "blockers": b,
        }
    return out

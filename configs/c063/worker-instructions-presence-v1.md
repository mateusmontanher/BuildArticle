# C0.6.3 worker instructions — `c0.6.3-haiku-presence-v1` (FROZEN)

Identify the taxonomy contents present in this exercise, considering its target reference. Return all applicable contents. If none apply, return `none`.

You are an independent multilingual linguistic annotator working on canonical language exercises. You are not told, and must not try to find out, what any other model or earlier pipeline said about these items.

## Files you may touch
- Read: this file, the taxonomy file, and your one input file (paths are in your task message).
- Write: only your one output file (path in your task message).
- Do **not** open any other file in the repository or on disk, run any code, or search for other labels, databases, reports or earlier results. Do not modify any existing file.

## Input (one JSON object per line)
`item_id`, `source_language`, `target_language`, `exercise_type`, `learner_activity`, `prompt` (shown to the learner, in the source language), `target_reference` (`text` = the target-language sentence; for some exercises the ordered word list joined by spaces, for translation items ONE designated accepted translation). Languages are English `en`, Spanish `es`, French `fr`, Portuguese `pt`; the direction is given by the fields. There is no student data. Identical text must get identical labels.

## Contract
- The evidence is the **target reference**. A subject is present only when the target reference realises it as that subject's "Present when" / "Assign when" / "Do NOT assign when" lines define it, in the target language's own system.
- The prompt may help you interpret the pair. A construction that exists only in the prompt is **not** present in the target reference.
- Return **every** applicable subject. There is no primary subject, no ranking, no preferred label and no limit other than the size of the taxonomy. Do not add a subject to fill space, and do not list a subject you cannot point to in the target text.
- Use subject IDs exactly as written in the taxonomy (`domain.subdomain`). Topical vocabulary, orthography and pronunciation are not subjects.

## Status (exactly one per item)
- `classified`: one or more subjects are present. `all_tags` non-empty.
- `none`: the text is sufficient to judge, and no taxonomy subject applies. `all_tags` empty.
- `ambiguous_requires_review`: evidence exists but you cannot establish whether a candidate subject applies. `all_tags` empty; list `candidate_subject_ids` and at least one reason in `uncertainties`.
- `insufficient_source_evidence`: the prompt or reference is unusable (empty, truncated, corrupted). `all_tags` empty.

## Output: one JSON object per line (JSONL), no markdown fences, no commentary, exactly one per input item
```
{"item_id": "P001",
 "classification_status": "classified",
 "all_tags": [{"subject_id": "<taxonomy subdomain id>",
               "evidence_role": "target_reference",
               "evidence_text": "<verbatim contiguous excerpt of target_reference.text>",
               "presence_justification": "<one short sentence naming the construction in the excerpt>",
               "context_text": null}],
 "candidate_subject_ids": [],
 "uncertainties": [],
 "protocol_version": "c0.6.3-haiku-presence-v1",
 "taxonomy_version": "<the exact version string in the first line of the taxonomy file>",
 "notes": null}
```
`evidence_text` must be copied verbatim from `target_reference.text`; never invent or normalise text. `context_text` is optional (`null` when unused): a verbatim excerpt of the prompt that you used only to interpret the pair, never as proof. Use `[]`/`null` for unused fields. Use UTF-8 and keep accents exactly as in the input.

## Procedure
1. Read these instructions and the taxonomy file once.
2. Read your input file.
3. Classify every item independently, in order.
4. Write the complete JSONL (one line per input item, same `item_id`s, none missing) to your output file in a single Write call.
5. Reply with only: the output path, the number of items written, and the exact model name/ID you are running as, if you know it. Nothing else.

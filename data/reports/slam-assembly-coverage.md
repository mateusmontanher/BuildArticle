# SLAM assembly coverage (milestone M1, Agent P)

> **annotation_status = `provisional_gate_b_not_met`.** The tags behind these events are PROVISIONAL: the taxonomy Gate B verdict is **NOT MET** (`data/reports/taxonomy-gate-b.md`). Reference labels of that audit are AI-assisted reviews, not human ground truth. Any model trained on these events inherits that status.

An exercise becomes a `StudentEvent` only if its item has a usable taxonomy annotation and an observed `Y`; every other exercise is written to the `unannotated` stream with its reason (no tag is fabricated, nothing is a `Question` or an offline event). Each dropped exercise is a **gap in the student's longitudinal record**: `sequence_index` keeps the source position, so gaps stay visible.

| item | value |
| --- | --- |
| annotation_status | `provisional_gate_b_not_met` |
| annotations sha256 | `e568df8f60318f8844658d64b45d5080d36aa4c8a83d6b56e4035c4eeddde9c5` |
| taxonomy version (annotator manifest) | `v1.0.0` |
| taxonomy sha256 (annotator manifest) | `ffd4bcf827433dea115edf30dfed8b790c79f9eea85cac6c847a47d38b76c406` |
| annotator (id, version) | `rule-based-ud`, `1.0.0` |
| annotator's own status | PROVISIONAL (Gate B NOT MET; AI-assisted review; fresh re-audit needed) |
| Gate B report | `data/reports/taxonomy-gate-b.md` |
| Gate B report sha256 | `fdc68289aa96bc27dfe2c769e3911463cb4218b4e766e3efc3d150e55ac1e037` |
| Gate B verdict | NOT MET |
| taxonomy version filter | n/a |
| annotator filter | n/a |
| clock kind | `relative_synthetic_anchor` |
| synthetic time anchor (NOT an observed date) | `1970-01-01T00:00:00+00:00` |

Every event repeats the provisional marker in `provenance.record_ref` (`...|taxonomy:<version>|annotator:<id>|annotation_status:<status>`) and in `taxonomy_version`; no schema field was added for it.

> **INCOMPLETE track(s): es_en** (no train file): their event streams start mid-course (`history_complete = false`).


## Coverage per track

| track | exercises | events | coverage | routed to `unannotated` | share | reasons | distinct items affected |
| --- | --- | --- | --- | --- | --- | --- | --- |
| en_es | 1,054,368 | 1,036,979 | 98.35% | 17,389 | 1.65% | unclassifiable: 17,389 | 65 of 16,904 |
| es_en | 189,148 | 185,976 | 98.32% | 3,172 | 1.68% | unclassifiable: 3,172 | 117 of 13,694 |
| fr_en | 412,155 | 396,774 | 96.27% | 15,381 | 3.73% | unclassifiable: 15,381 | 117 of 11,991 |

## Coverage per official partition

| track | partition | exercises | events | to `unannotated` | share |
| --- | --- | --- | --- | --- | --- |
| en_es | dev | 115,770 | 113,131 | 2,639 | 2.28% |
| en_es | test | 114,586 | 111,825 | 2,761 | 2.41% |
| en_es | train | 824,012 | 812,023 | 11,989 | 1.45% |
| es_en | dev | 96,003 | 94,536 | 1,467 | 1.53% |
| es_en | test | 93,145 | 91,440 | 1,705 | 1.83% |
| fr_en | dev | 43,610 | 42,943 | 667 | 1.53% |
| fr_en | test | 41,753 | 41,047 | 706 | 1.69% |
| fr_en | train | 326,792 | 312,784 | 14,008 | 4.29% |

## Effect on the longitudinal records

| track | students | left with an EMPTY history | with at least one gap | more than half dropped | dropped fraction p50 / p95 / p99 / max | mean share of an event's prior history that is missing | quarantined (chronology) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| en_es | 2,593 | 0 | 2,421 (93.4%) | 0 | 0.011 / 0.038 / 0.047 / 0.086 | 1.39% | 0 |
| es_en | 2,642 | 0 | 1,306 (49.4%) | 0 | 0.000 / 0.060 / 0.098 / 0.194 | 1.53% | 0 |
| fr_en | 1,213 | 0 | 1,211 (99.8%) | 0 | 0.041 / 0.064 / 0.087 / 0.130 | 6.03% | 0 |

## Students by share of their exercises that lost their event

| track | dropped fraction >0 | dropped fraction >=0.01 | dropped fraction >=0.05 | dropped fraction >=0.1 | dropped fraction >=0.25 | dropped fraction >=0.5 |
| --- | --- | --- | --- | --- | --- | --- |
| en_es | 2,421 | 1,404 | 13 | 0 | 0 | 0 |
| es_en | 1,306 | 1,175 | 198 | 26 | 0 | 0 |
| fr_en | 1,211 | 1,206 | 311 | 4 | 0 | 0 |

## Does dropping change the outcome mix? (descriptive, after the fact)

| track | `Y=1` among events | `Y=1` among routed exercises | routed exercises |
| --- | --- | --- | --- |
| en_es | 28.9% | 25.2% | 17,389 |
| es_en | 33.7% | 27.0% | 3,172 |
| fr_en | 32.0% | 13.5% | 15,381 |

## Where the gaps are: exercise length and format

| track | tokens | exercises | routed | share |
| --- | --- | --- | --- | --- |
| en_es | 1 | 55,107 | 13,559 | 24.60% |
| en_es | 2 | 277,475 | 2,256 | 0.81% |
| en_es | 3 | 289,537 | 1,555 | 0.54% |
| en_es | 4 | 306,479 | 19 | 0.01% |
| es_en | 1 | 7,816 | 1,693 | 21.66% |
| es_en | 2 | 70,665 | 1,190 | 1.68% |
| es_en | 3 | 46,720 | 282 | 0.60% |
| es_en | 4 | 44,666 | 7 | 0.02% |
| fr_en | 1 | 41,717 | 12,483 | 29.92% |
| fr_en | 2 | 150,057 | 2,473 | 1.65% |
| fr_en | 3 | 84,002 | 425 | 0.51% |

| track | format | exercises | routed | share |
| --- | --- | --- | --- | --- |
| en_es | listen | 297,005 | 4,482 | 1.51% |
| en_es | reverse_tap | 334,351 | 8,352 | 2.50% |
| en_es | reverse_translate | 423,012 | 4,555 | 1.08% |
| es_en | listen | 86,036 | 1,688 | 1.96% |
| es_en | reverse_tap | 45,109 | 823 | 1.82% |
| es_en | reverse_translate | 58,003 | 661 | 1.14% |
| fr_en | listen | 88,431 | 5,121 | 5.79% |
| fr_en | reverse_tap | 170,309 | 7,453 | 4.38% |
| fr_en | reverse_translate | 153,415 | 2,807 | 1.83% |

## Tags per event, low-confidence events, item statuses

| track | events by number of tags | low-confidence events | items by status |
| --- | --- | --- | --- |
| en_es | 1 tag(s): 227,520; 2 tag(s): 223,474; 3 tag(s): 178,571; 4 tag(s): 157,792; 5 tag(s): 204,159; 6 tag(s): 40,932; 7 tag(s): 3,776; 8 tag(s): 673; 9 tag(s): 75; 10 tag(s): 6; 11 tag(s): 1 | 1,985 | low_confidence: 6; tagged: 16,833; unclassifiable: 65 |
| es_en | 1 tag(s): 23,975; 2 tag(s): 63,843; 3 tag(s): 39,528; 4 tag(s): 33,047; 5 tag(s): 16,847; 6 tag(s): 7,372; 7 tag(s): 1,268; 8 tag(s): 79; 9 tag(s): 16; 10 tag(s): 1 | 235 | low_confidence: 4; tagged: 13,573; unclassifiable: 117 |
| fr_en | 1 tag(s): 45,729; 2 tag(s): 130,119; 3 tag(s): 82,160; 4 tag(s): 72,060; 5 tag(s): 55,257; 6 tag(s): 9,521; 7 tag(s): 1,788; 8 tag(s): 113; 9 tag(s): 9; 10 tag(s): 7; 11 tag(s): 9; 12 tag(s): 2 | 1,379 | low_confidence: 11; tagged: 11,863; unclassifiable: 117 |

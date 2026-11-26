# G6 Phase I — baseline checkpoint

Metadata-only verification at HEAD `75a1cd685d246c3612c52ce1f07477df50ac9c4d` used the G5.2-R read-only store fingerprint routines and partition verifier. No token outcomes were opened. This is a checkpoint, not independent G6 QA.

* Physical store SHA-256: `c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303`.
* A1 logical SHA-256: `ae0485ab0bdb2ae2a1e9068886617a1e1a422cab400baa80d4c66e184dcd073e` (5,098 prompts).
* A2 logical SHA-256: `0fb13b65eff83958beadd3a5f0951270b8f851bb62432a70a5e57b0a0284272c` (5,000 prompts).
* Whole-store logical SHA-256: `38bc173b3b537be87708935cdd08c03d044118ced6adff39f1d615f3b4d2e928`; 145 revisions. All recomputed table and logical fingerprints matched full manifest references.
* Partition verifier: 14/14 checks passed using the training metadata projection and split membership metadata; no outcome columns. Protocol fingerprint: `82fa25f58cdb7f76ed4d20d878e050544813ac57f4e867551fdbacab52aa8e7d`.

The existing guard is application-level, and raw SLAM sources contain mixed project splits. Any G6 outcome reader must establish membership before decoding outcome values and explicitly reject held-out students and Population B. The previous historical C0.6.3 exposure remains disclosed in the G5.2-R report.

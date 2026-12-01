"""FSE-3 analysis pipeline (Analyses A-E) over sealed trajectories and committed replay predictions.

Modules:

* ``io``: deterministic CSV/JSON writing and hashing.
* ``inputs``: lesson records, private states, prediction commits / ``predictions_long.csv``,
  ``paid_calls.csv`` and the local benchmark JSON.
* ``performance``: anchor validity, coverage, common intersection, Analysis A metrics.
* ``longitudinal``: Analysis B milestones, groups and paired contrasts.
* ``retention``: Analysis C (C4 and error by target gap).
* ``costs``: Analysis D (economics and Pareto fronts).
* ``figures``: Analysis E (data-backed figures).
* ``pipeline``: orchestration and ``results.json``.

Every statistic delegates to the frozen ``buildarticle.fse.stats`` package (and the
``scientific_v2`` / ``evaluation_v2`` functions it wraps); nothing here redefines a metric.
"""

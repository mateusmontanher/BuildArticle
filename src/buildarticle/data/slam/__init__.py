"""SLAM 2018 parsing and longitudinal reconstruction (milestone M1, Agent P).

Pipeline (see ``docs/slam-processing.md``)::

    datasets/*.slam.*  --parser-->  exercises  --pipeline-->  interim tables
    interim tables + taxonomy annotations  --assemble-->  validated StudentEvent records

Modules: ``policy`` (named constants and flags), ``ids`` (id encoding, item key), ``records``
(frozen pydantic records), ``parser`` (strict streaming reader and ``.key`` merge),
``pipeline`` (parse run), ``validate``, ``assemble``, ``bias`` and ``report``; the CLI
subcommands are registered by ``commands``.
"""

# ADR-0009: Source-folder immutability and manifest / provenance format

Status: Accepted (M1)

## Context

`datasets/` holds the researcher's downloaded originals (SLAM 2018, STAPLE 2020). They cannot be
re-created offline, they are licensed (CC BY-NC for SLAM; STAPLE licence unknown from local files)
and they must not enter git. M1 needs a tracked, reviewable record of exactly which bytes were
used, produced by a reproducible tool.

## Decision

1. **Immutability.** The folder named by `engineering_defaults.directories.source_datasets` is
   read-only input. The tool opens source files only with `open(path, "rb")`, never extracts an
   archive to disk (members are streamed from the container), never follows symbolic links (they
   are listed, not read), and refuses to write any output inside the source folder
   (`write_bytes_outside` raises `PermissionError`). Every run recomputes the tree digest at the
   end and fails with exit code 3 if it differs from the start. Tests assert: tree digest and
   (size, mtime) snapshot identical before and after, writer guard, no destructive call names in
   the modules. Deduplication is a manifest decision (ADR-0008), never filesystem cleanup.
2. **Memory.** All passes are streamed in bounded chunks (1 MiB reads, lines capped at 4 MiB, hash
   sets of 64-bit hashes, `array('d')` columns). Measured peak working set 406 MB for 1.166 GiB.
3. **Manifest content.** Per file: relative POSIX path, size, SHA-256, normalised-content digest,
   compression, text/UTF-8 flags, family/track/partition/role from the name, a head sample of at
   most 6 lines cut to 200 characters with `# user:` values redacted, streamed counts (lines,
   blank lines, blocks, exercises, tokens, prompts, alternatives, label counts, UTF-8 and column
   consistency), AppleDouble verdict by magic bytes. Archive members appear as `archive!/member`
   rows. The source tree digest is SHA-256 over sorted `(path, size, sha256)` rows plus directory
   names and can be recomputed by any independent tool (done once with a separate script before
   the first read: identical).
4. **Determinism.** JSON bodies use sorted keys, 2-space indent, ASCII escapes, LF and a trailing
   newline; lists are sorted; there is no timestamp in any manifest or report body, so a rerun on
   the same source is byte-identical. Each body records `tool`, `package_version`, `config_hash`
   (`ProjectConfig.config_hash()`), `schema_version` and `source_tree_sha256`. Run-specific facts
   (`generated_at`, Python version, platform, git commit and dirty flag, runtime, peak memory,
   argument list with absolute paths reduced to repo-relative, SHA-256 of each output) live in the
   sidecar `source-inventory.run.json`; `--generated-at` pins its timestamp. The git commit is
   deliberately not in the bodies, otherwise every commit would change the manifests.
5. **Privacy and size.** User ids are pseudonymous but personal-data-like: they are redacted in
   samples and never printed (cross-file comparisons use in-process hashes and report counts).
   Tracked files stay small (inventory JSON 208 KB, CSV 37 KB, profile 107 KB, canonical map 61 KB).
   Raw data stays in `datasets/` (git-ignored) and derived data in `data/interim/` and
   `data/processed/` (git-ignored).

## Consequences

- Provenance is checkable: `source_tree_sha256` plus per-file SHA-256 in the manifests identifies
  the exact input of every derived dataset; a changed or re-downloaded file changes the digest.
- The sidecar changes at every run (timestamp, runtime), so it will show as modified in git even
  when the manifests do not; commit it or ignore it as the lead prefers.
- `os.walk` order, locale and Windows path separators do not influence the output (paths are
  sorted POSIX strings).
- **Still open:** SHA-256 of the official files is not available locally to compare against (no
  checksum list in the folder); the DOI in `CITING.md` is the only pointer to the official source.
  Access-time updates by the operating system on read are outside the tool's control (content,
  size and modification time are checked, not access time). Whether the sidecar should be tracked.

## Spec refs

Roadmap M1 deliverables 1 and DoD (source manifests, no improper redistribution of raw data), spec 2
(sources and limitations), `docs/assumptions.md` A-07 and A-31.

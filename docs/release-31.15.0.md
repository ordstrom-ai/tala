# Tala 31.15.0 release preparation

**Status: prepared locally, not published; review and final tagged-source
validation are pending.** PyPI 31.14.0 was the latest published version when
this release was prepared. The additive public APIs warrant the next minor
version. Preparation does not create a tag or authorize publication.

The generation-control API from
[PR #48](https://github.com/ordstrom-ai/tala/pull/48) is merged into `main`.
This preparation is based on that source and includes all pending public
changes since 31.14.0. The final release SHA must be recorded only after this
preparation is reviewed/merged and the resulting required `tests` check passes.

Local validation of the complete preparation passed 2,023 package tests with
four existing live-service skips, full Pylint (10.00/10), Flake8 and a
development wheel/source-distribution build. All three public feature modules
are present; consumer-specific integration fixtures are excluded from both
distributions. These are development artifacts, not tagged 31.15.0 artifacts
or a successful publication result.

## Prepared GitHub Release title

Tala 31.15.0

## Prepared GitHub Release body

### Output generation validation

Add versioned JSON schemas and validation helpers for proposal-scoped output
generation control. Validate opaque identifiers, requested scope and status
consistency without performing network requests or changing application state.

### Experimental XML V2 source front end

Add `DDDXMLV2Frontend` for named plan definitions, ordered goal candidates,
reference validation and source-located diagnostics. Parsed definitions are
immutable source data, not executable dialogue objects. Existing V1 loading
is unchanged; ontology synthesis and executable runtime support are not included.

### Incremental interaction testing

Add `IncrementalTDMClient` and `incremental_speech_content` scripts for hypothesis
revisions, finalization and acknowledgement timing before an ordinary speech
turn. Incremental scripts require explicit `incremental_input: true` opt-in;
ordinary session starts retain their existing wire payload. Use returned session
identifiers and per-session streaming endpoints when supplied.

## Finalization checklist

- Merge the reviewed preparation changes. Inspect the actual final `main`
  source, including every change since tag 31.14.0.
- Confirm the dated changelog matches the code and `Unreleased` is empty when
  all pending changes are included. Do not re-list functionality already
  released in 31.14.0.
- Complete the public-package content audit for both wheel and source
  distribution. No private implementation or integration details may ship.
- Run the required application, lint, build and artifact checks through the
  normal review/release workflow. Freshness belongs to submission preparation,
  not repeated publication checks.
- Record the exact resulting `main` SHA after its required `tests` check passes.
  **Final tag target: pending.** Do not use a preparation-branch or older `main`
  commit as the release target.
- Leave version derivation to `setuptools-scm`; do not hard-code a package
  version in `pyproject.toml` or create a local tag as part of preparation.
- Publish only with separate release approval for that exact tested source.
  Copy only the prepared release body, not this status/checklist, into the release.
- Verify the publishing workflow and version-specific PyPI artifacts after
  publication; smoke-test the installed package without replacing the shared
  development environment.

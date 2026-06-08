# Contributing to WDIF

WDIF is evidence and regression infrastructure. Correctness, abstention, and
reproducibility take priority over feature count.

## Development Setup

```bash
git clone https://github.com/Lahari99-cloud/whydiditfail.git
cd whydiditfail
python -m pip install -e .
python -m pip install pytest pytest-cov hypothesis build twine
python -m pytest -q
```

Use Python 3.10-3.12. CI runs the supported-version matrix and a clean wheel
installation smoke test.

## Change Categories

### Evidence contracts

Changes to EvidenceBundle, canonical encoding, hashing, fingerprints,
alignment, or EvidenceDiff must:

- preserve unknown source evidence;
- avoid synthesizing missing timestamps or fields;
- keep randomized-ID and randomized-input-order tests;
- explicitly version intentional semantic changes;
- document backward compatibility and migration impact.

### Replay and diagnostics

Changes affecting normalization, ranking, diagnostics, or snapshot semantics
must preserve deterministic replay or introduce a documented contract version.

### Ingestion

Add fixtures from the relevant official schema. Test unknown fields, dropped
counts, malformed values, and partial evidence. Lossless ingestion means the
source value remains recoverable even when WDIF cannot interpret it.

### Performance

Performance changes require a reproducible benchmark description. Do not trade
away ambiguity or evidence preservation for a favorable throughput number.

## Determinism Rules

- Never use dictionary, filesystem, or input iteration order as identity.
- Never use timestamps to resolve otherwise ambiguous operations.
- Never use status, errors, outputs, token counts, or diagnostics as operation
  identity.
- Canonical output must be byte-stable for semantically equivalent inputs.
- Duplicate indistinguishable operations must remain ambiguous.
- Missing evidence must remain absent or be marked as legacy loss.

## Required Tests

```bash
python -m pytest -q
python -m compileall wdif tests
python -m build
python -m twine check dist/*
```

Changes to v2 evidence or regression code should include applicable tests for:

- randomized trace and span IDs;
- randomized input order;
- duplicate sibling operations;
- missing parents and partial traces;
- fan-out and fan-in;
- cross-trace span-ID collisions;
- JSON/protobuf preservation;
- canonical byte stability.

## Pull Requests

Keep each PR focused. Include:

- the contract or behavior changed;
- compatibility implications;
- tests added;
- benchmark impact, if any;
- documentation changes;
- known ambiguity or evidence-loss risks.

Do not mix an evidence-contract change with unrelated refactoring.

## Documentation

Update the README only when the adoption path changes. Put detailed contracts
in `docs/`. Comparison claims must link to primary project documentation and
avoid absolute feature claims.

## Security

Do not post suspected vulnerabilities in public issues. Follow
[SECURITY.md](SECURITY.md).

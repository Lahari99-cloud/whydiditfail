# Release and Versioning Strategy

WDIF uses version numbers to communicate reliability contracts, not just feature count.

## Version Goals

### v0.1: Deterministic Replay Foundation

- `.wdif` evidence snapshots
- snapshot integrity hashes
- determinism manifests
- deterministic replay verification
- snapshot diffing

### v0.2: Distributed Causality Foundation

- logical ordering metadata
- clock-skew tolerant trace reconciliation
- partial-trace confidence degradation
- causal graph pruning controls

### v0.3: Adaptive Reliability Memory

- remediation outcome tracking
- learned propagation priors
- recurring failure pattern detection
- topology-aware RCA weighting

### v1.0: Stable Evidence Contract

- documented snapshot schema compatibility
- stable CLI contracts
- stable diagnostic event schema
- reproducible benchmark suite
- published package release workflow

## Compatibility Rules

- Patch releases should not change snapshot semantics.
- Minor releases may add fields but should preserve older snapshot replay.
- Breaking snapshot schema changes require a migration note.
- CLI output used by CI should remain stable across patch releases.

## Publishing Setup

Releases publish to PyPI through GitHub Actions trusted publishing. Before the
first release:

1. Create or claim the `whydiditfail` project on PyPI.
2. In the PyPI project settings, add a GitHub trusted publisher for:
   - owner: `Lahari99-cloud`
   - repository: `whydiditfail`
   - workflow: `publish.yml`
   - environment: `pypi`
3. In the GitHub repository, create an environment named `pypi`. Add required
   reviewers if release publication should require manual approval.

The publish job uses GitHub OIDC and does not require a PyPI API token.
Distribution attestations are produced by `pypa/gh-action-pypi-publish`.

## Release Checklist

1. Update the version in `pyproject.toml` and the release notes.
2. Run `python -m pytest -q` and `python -m compileall wdif tests`.
3. Build and inspect the package with:

   ```bash
   python -m pip install build twine
   python -m build
   python -m twine check dist/*
   ```

4. Create a GitHub release whose tag is exactly `vX.Y.Z`, matching the
   `pyproject.toml` version. Publishing a release starts `publish.yml`.
5. Confirm the workflow builds in its unprivileged job and the `pypi`
   environment approves the isolated publishing job.
6. Verify the release on PyPI and install it in a clean environment:

   ```bash
   python -m venv /tmp/wdif-release-check
   /tmp/wdif-release-check/bin/python -m pip install whydiditfail==X.Y.Z
   /tmp/wdif-release-check/bin/wdif --help
   ```

The workflow stops before publication if the release tag and package version
do not match. Feature work for distributed causality and graph pruning remains
the next milestone after the release path is verified.

The `v0.1.0` GitHub Release predates the publishing workflow. After trusted
publishing is configured, run the `Publish` workflow manually with tag
`v0.1.0` to perform its one-time PyPI publication. Manual runs still check out
and build the named tag; they do not publish the default branch.

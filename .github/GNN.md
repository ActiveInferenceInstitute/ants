# GNN conformance

`gnn conformance (pinned)` is defined in `.github/workflows/ci.yml` under the
job key `gnn-conformance` and reads `gnn/upstream.json`, a
`gnn-importer-pin/v1` record pinning
`ActiveInferenceInstitute/Generalized_Notation_Notation` at `v6.0.0`
(`574a43ed25670d52e1e6c0a8418ab25cb2f47041`).

Hosted GitHub Actions is currently unavailable for the organization; the local
gate on the exact PR head — `uv run python scripts/gate.py gnn` — is the
evidence for this job.

The job calls the `gnn` arm of `scripts/gate.py`, which reuses an explicit
`GNN_ROOT` or a sibling checkout carrying the pinned revision. Otherwise, the
gate provisions the checkout in `.gate-cache/gnn`, installs `numpy` and
`defusedxml` into `.gate-cache/gnn-venv`, and extracts `src/gnn` at the pinned
commit into `.gate-cache/gnn-src`. From that environment the arm runs
`python -m gnn.importers check --repo .` — the reader shipped in the pinned
revision, which reads this pin and validates the specification with the pinned
parser. The arm then runs `scripts/validate_gnn_spec.py` and
`tests/test_gnn_conformance.py`: the script parses `gnn/ant_colony_foraging.gnn.md`
with the pinned extractor and checks the extracted dimensions plus the A, B, C,
D and E matrices against `config.py` and `ants.py`, and the test asserts the
required GNN sections and the dimensions each one declares. It does not scan the
rest of the repository for `*.gnn.md`; only that one specification is in scope.

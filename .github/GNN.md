# GNN conformance

`gnn conformance (pinned)` is defined in `.github/workflows/ci.yml` under the
job key `gnn-conformance` and reads `gnn/upstream.json`, a
`gnn-importer-pin/v1` record pinning
`ActiveInferenceInstitute/Generalized_Notation_Notation` at `v6.0.0`
(`fe5f9cc0d717e71e3855e0029843da4cc98ef3d4`).

Hosted GitHub Actions is currently unavailable for the organization and the
workflow is disabled, so this job produces no run on push or pull requests; the
local gate on the exact PR head — `uv run python scripts/gate.py gnn` — is the
evidence for this job.

The job calls the `gnn` arm of `scripts/gate.py`, which reuses an explicit
`GNN_ROOT` or a sibling checkout carrying the pinned revision. Otherwise, the
gate provisions the checkout in `.gate-cache/gnn`, installs the exact pins in
`gnn/runtime-requirements.txt` (`numpy==2.5.4`, matching `uv.lock`, and
`defusedxml==0.7.1`) into `.gate-cache/gnn-venv` with `--no-deps`, and extracts
`src/gnn` at the pinned commit into `.gate-cache/gnn-src`. From that environment
the arm runs
`python -m gnn.importers check --repo .` — the reader shipped in the pinned
revision, which reads this pin and validates the specification with the pinned
parser. The arm then runs `scripts/validate_gnn_spec.py` and
`tests/test_gnn_conformance.py`: the script parses `gnn/ant_colony_foraging.gnn.md`
with the pinned extractor and checks the extracted dimensions plus the A, B, C,
D and E matrices against `config.py` and `ants.py`, and the test asserts the
required GNN sections and the dimensions each one declares. It does not scan the
rest of the repository for `*.gnn.md`; only that one specification is in scope.

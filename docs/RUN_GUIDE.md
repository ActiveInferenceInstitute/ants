# Gate and CI run guide

One entry point, separately runnable arms, one command per arm. The CI workflow
defines the same `scripts/gate.py` arms described here; there is no second copy
of a command in `.github/workflows/ci.yml`. The hosted workflow is currently
disabled and produces no run on push or pull requests, so the local arms are
the executable evidence.

```sh
uv sync --extra dev                        # once per checkout
uv run python scripts/gate.py --list       # show the arms
uv run python scripts/gate.py fast         # default: lint + docs + test-fast
uv run python scripts/gate.py all          # every arm, stopping at the first failure
```

`fast` is the default so the ordinary edit loop skips the full-simulation test;
`all` is the pre-PR check.

## Arms

| Arm | Command (as run by `scripts/gate.py`) | What it proves |
| --- | --- | --- |
| `lint` | `python -m ruff check .`<br>`python -m ruff format --check .` | Style and import hygiene across the tree. |
| `test-fast` | `python -m pytest -q --no-cov -m "not slow"` | The suite minus the `slow`-marked full simulation; coverage instrumentation is off, so the 90% floor does not apply. |
| `test` | `python -m pytest` | Full suite with the `--cov-fail-under=90` floor from `pyproject.toml`. |
| `docs` | `python scripts/check_docs.py` | Every relative link in tracked Markdown resolves, the model reference parameter table matches `config.py`, and the generated metrics page matches its JSON source without absolute host paths. |
| `gnn` | `python -m gnn.importers check --repo .` then `python scripts/validate_gnn_spec.py` then `python -m pytest tests/test_gnn_conformance.py -q --no-cov` | The pin and the specification conform to the reader and parser shipped in the pinned upstream, and the extracted model conforms to `ants.py`/`config.py`. |

There is no `types` arm: this repository has no type checker configured
(`pyproject.toml` declares none, and `TO-DO.md` records mypy as deliberately not
added for this numpy-heavy research code). Adding an arm without a configured
checker would prove nothing.

Each arm writes a receipt (exit code, wall time, parsed pytest/ruff facts) to
the ignored `.gate-cache/latest.json`; the `metrics` command folds the receipts
into the checked-in [`_generated/gate-metrics.json`](_generated/gate-metrics.json)
and regenerates [`_generated/gate-metrics.md`](_generated/gate-metrics.md).
Measured per-arm wall times, including the pre-gate baseline, live on that
generated page — read it there, never from prose.

## `slow` marker

`pyproject.toml` registers the `slow` marker. Exactly one test carries it:
`tests/test_ants.py::test_main_save_true_writes_outputs`, which runs the full
`main()` path with GIF/PNG/NumPy output (the dominant cost of the suite).
The `test` arm still runs it; only `test-fast` deselects it. Coverage stays
enforced on the arm that measures it.

## GNN conformance arm

- Canonical pin: [`../gnn/upstream.json`](../gnn/upstream.json), schema
  `gnn-importer-pin/v1`, pinning
  `ActiveInferenceInstitute/Generalized_Notation_Notation` at tag `v6.0.0`
  (commit `fe5f9cc0d717e71e3855e0029843da4cc98ef3d4`).
- The pin is read by `gnn.importers`, the reader shipped in that revision, not by a
  local copy. The arm runs `python -m gnn.importers check --repo .` from the pinned
  environment before the strict validator and the conformance tests.
- [`.github/GNN.md`](../.github/GNN.md) records what the conformance job parses:
  the pinned extractor reads `gnn/ant_colony_foraging.gnn.md` and the checks
  compare the extracted dimensions and the A, B, C, D and E matrices against
  `config.py` and `ants.py`; no other specification is in scope.
- CI job key `gnn-conformance`, display name `gnn conformance (pinned)`.
- Local resolution: an explicit `GNN_ROOT` wins after `verify_pin` confirms it
  carries the pinned tag and commit; otherwise a sibling
  `../Generalized_Notation_Notation` checkout is used when it carries them. If
  neither exists, the arm fetches the pinned commit into `.gate-cache/gnn` and
  provisions `.gate-cache/gnn-venv` from the exact pins in
  `gnn/runtime-requirements.txt` (`numpy==2.5.4`, matching `uv.lock`, and
  `defusedxml==0.7.1`) with `--no-deps` — the same provisioning the CI job
  defines, defined once in `scripts/gate.py`. `src/gnn` at the
  pinned commit is extracted into `.gate-cache/gnn-src` and exported on
  `PYTHONPATH`, so the reader check and the extractor both run the pinned
  revision rather than a checkout's working tree.

### GNN–FEP reader migration: adopted

The [GNN–FEP workflow contract](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/workflows/gnn-fep.md)
requires this arm to call `python -m gnn.importers check --repo .` from the pinned
environment and to carry no pin reader of its own. That is the state of this
repository: the arm runs the reader, `gnn_conformance.py` imports
`gnn.importers.find_pin`/`read_pin` instead of parsing `gnn/upstream.json` itself,
and the pin-shape tests that duplicated the reader's findings are deleted.

The migration was blocked while the pin named `v5.0.3`
(`8f293d9ba810e6eda5c09842d9c7ed9ffa5f92c1`): that revision predates
`src/gnn/importers.py`, so `python -m gnn.importers` failed with
`No module named gnn.importers` in exactly the environment the arm builds. GNN
`v5.4.0` (`e2bba8ae2bb5c656558a59cfa5927229f3f4e436`) ships the reader, so the pin
advanced to it in the same change that deleted the local reader. Nothing was
vendored and no newer reader was overlaid on the old pinned parser.

## CI mapping

`.github/workflows/ci.yml` keeps two jobs so the GNN arm runs in parallel with
the suite:

| Job key | Display name | Commands |
| --- | --- | --- |
| `test` | `lint and tests` | `uv sync --extra dev` once, then `uv run python scripts/gate.py lint docs test` |
| `gnn-conformance` | `gnn conformance (pinned)` | `uv sync --extra dev` once, then `uv run python scripts/gate.py gnn` |

Both jobs pin `astral-sh/setup-uv` at
`68559e99cc807c1eb7e9238fd43a15bba460eec2` (v10.3.3) with uv `0.13.7`; the
`test` job runs the `3.12`/`3.13`/`3.14` matrix while `gnn-conformance` uses
Python `3.13`, and both share the repository's single `uv.lock`. The workflow does not
use the organization composite action
`ActiveInferenceInstitute/.github/.github/actions/setup-python-uv`; it invokes
`astral-sh/setup-uv` directly. The earlier inline GNN fetch, venv creation,
version-reporting step and per-job Python-version split are gone: provisioning
lives in the `gnn` arm and `scripts/gate.py` appends the arm table to
`$GITHUB_STEP_SUMMARY`.

Hosted GitHub Actions is currently unavailable for the organization and the `CI`
workflow is disabled: no run is produced on push or pull requests, so the local
arms are the only executable gate. The local gate on the exact PR head —
`uv run python scripts/gate.py all` — is the evidence recorded in pull requests.

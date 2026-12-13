# Active Inferants

[![CI](https://github.com/ActiveInferenceInstitute/ants/actions/workflows/ci.yml/badge.svg)](https://github.com/ActiveInferenceInstitute/ants/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Code for the computational model in [Active Inferants: An Active Inference Framework for Ant Colony Behavior](https://doi.org/10.3389/fnbeh.2021.647732) by Daniel Ari Friedman, Alec Tschantz, Maxwell J. D. Ramstead, Karl Friston, and Axel Constant.

The simulation models ant-colony foraging in a 40 × 40 T-maze. Individual simulated ants use a Markov decision process (MDP) to infer local pheromone observations, move through the environment, and deposit trail pheromone while returning from food. The repository contains the implementation used for the paper's in-silico experiments.

## Documentation

- [Documentation hub](docs/README.md) — the folder guide for `docs/`.
- [Documentation index](docs/documentation-index.md) — the flat list of long-lived documents.
- [Gate and CI run guide](docs/RUN_GUIDE.md) — the gate entry point, its arms, and measured timings.
- [Running the simulations](docs/guides/running.md) — installation, commands, outputs, and runtime notes.
- [Model overview](docs/reference/model.md) — environment, observations, MDP components, and parameters.
- [Tests](tests/README.md) — what the suite covers and how to run it.
- [Contributing](CONTRIBUTING.md) — scope, tests, and development guidance.
- [Review TODO](TO-DO.md) — documentation review findings and status.

## Quick start

The project requires Python 3.12 or later. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python figure_1.py
```

With [uv](https://docs.astral.sh/uv/), the same setup is `uv sync --extra dev` followed by `uv run figure_1.py`.

The figure scripts create an `imgs/` directory containing PNG snapshots, GIFs, NumPy arrays, text summaries, and (for `figure_1.py`) path plots. Generated output is ignored by Git. The default experiments are intentionally larger runs; see [Running the simulations](docs/guides/running.md) for the smaller API smoke test and experiment details.

## Tests

The test suite lives in `tests/` and runs under pytest with a 90% coverage floor:

```sh
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python scripts/gate.py fast   # default arm: lint + docs + fast tests
.venv/bin/python scripts/gate.py all    # every arm, including the full suite
```

With uv, `uv sync --extra dev` followed by `uv run python scripts/gate.py all`.
The arms are `lint`, `test-fast`, `test`, `docs`, and `gnn`; `test` runs the full
suite under the 90% coverage floor and `gnn` re-validates the specification
against the pinned parser. The arm table, measured timings, and the CI job
mapping are in [`docs/RUN_GUIDE.md`](docs/RUN_GUIDE.md) and
[`docs/_generated/gate-metrics.md`](docs/_generated/gate-metrics.md).

Continuous integration is defined in `.github/workflows/ci.yml` and runs the same gate arms on every push and pull request. Hosted GitHub Actions is currently unavailable for the organization, so the local gate on the exact PR head — `uv run python scripts/gate.py all` — is the evidence.

## Model specification (GNN)

The ant-colony foraging MDP is specified in
[`gnn/ant_colony_foraging.gnn.md`](gnn/ant_colony_foraging.gnn.md) in
[Generalized Notation Notation](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation)
(GNN): the 9 focal-cell states, 10 pheromone-level observations, 9 actions, the
environment-driven likelihood, the deterministic transition tensor, the log-preference
vector, and the habit prior.

The specification is validated against the GNN revision pinned in
[`gnn/upstream.json`](gnn/upstream.json), read from that pinned commit rather than from
the GNN checkout's working tree. The pin itself is read by `gnn.importers`, the reader
shipped in that revision — this repository carries no pin reader of its own:

```sh
uv run python scripts/gate.py gnn           # reader check + strict validator + conformance tests
uv run pytest tests/test_gnn_conformance.py # specification sections and dimensions under pytest
```

The arm first runs `python -m gnn.importers check --repo .` from the pinned environment,
which reads the pin and validates the specification with the pinned parser; the gate then
parses the specification with the pinned GNN extractor and checks the extracted matrices
against `ants.py`. The test module runs the same model checks under pytest and skips only
the pinned-parser half when the GNN checkout is unavailable. For specification
edits, use the guides at the pinned GNN release. Start with [Start Here](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/v6.0.0/docs/START_HERE.md),
the [framework integration guide](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/v6.0.0/docs/gnn/integration/framework_integration_guide.md),
and the [syntax reference](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/v6.0.0/docs/gnn/reference/gnn_syntax.md).
For the wider picture (the adoption patterns sibling repositories use, pin discipline, and
the drift guard these checks implement), see GNN's
[downstream adoption guide](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/v6.0.0/docs/gnn/integration/downstream_adoption.md).

### Related repositories

- [Active_InferAnts](https://github.com/ActiveInferenceInstitute/Active_InferAnts) — the
  multi-language Active Inference framework that grew out of this model. Its framework
  agent is specified separately, in that repository's `gnn/` directory.
- [Active_Skillference](https://github.com/ActiveInferenceInstitute/Active_Skillference) —
  the Active Inference / Free Energy Principle micro-learning platform; its discrete
  active-inference agent kernel is specified in that repository's `gnn/` directory.

Each concept has one canonical home: this repository owns the 2021 ant-colony foraging
MDP; the other two specify their own models.

## Citation

For the published article:

> Friedman DA, Tschantz A, Ramstead MJD, Friston K, Constant A (2021). Active Inferants: An Active Inference Framework for Ant Colony Behavior. *Frontiers in Behavioral Neuroscience*, 15, 647732. https://doi.org/10.3389/fnbeh.2021.647732

Machine-readable citation metadata is provided in [CITATION.cff](CITATION.cff). The repository's source code is released under the MIT License. See [LICENSE](LICENSE). The article is open access under the license specified by its publisher; consult the publication for the article's reuse terms.

## InstituteOS sidecar

This repository carries a committed [`.aii/`](.aii/README.md) sidecar with curated
InstituteOS metadata (`aii-sidecar/v1`): category, maturity, ecosystem relations,
key artifacts, provenance, and portable tasks. InstituteOS reads this metadata.

## Active Inference Skills

See the [repository skill bundle](skills/README.md) for portable procedures, their source revisions, and installation instructions.

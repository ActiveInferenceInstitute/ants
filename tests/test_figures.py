"""Regression tests for the experiment scripts (figure_1/2/3.py)."""

import hashlib
import importlib
import json
import sys
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
import pytest
from PIL import Image

import ants as implementation
import config as cf
from ants import MDP

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def preserve_random_state():
    state = np.random.get_state()
    try:
        yield
    finally:
        np.random.set_state(state)


def _artifact_hashes(directory):
    return {
        str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in directory.rglob("*")
        if path.is_file()
    }


def _observe_real_simulation(monkeypatch):
    environments = []
    actual_environment = implementation.Env
    actual_factory = implementation.create_ant

    class ObservedEnv(actual_environment):
        def __init__(self):
            super().__init__()
            self.initial_food = list(self.food_location)
            self.food_history = []
            self.preference_inputs = []
            environments.append(self)

        def decay(self):
            self.food_history.append(list(self.food_location))
            return super().decay()

    def observed_factory(init_x, init_y, preferences):
        environments[-1].preference_inputs.append(np.asarray(preferences).ravel().tolist())
        return actual_factory(init_x, init_y, preferences)

    monkeypatch.setattr(implementation, "Env", ObservedEnv)
    monkeypatch.setattr(implementation, "create_ant", observed_factory)
    return environments


def _assert_saved_run(record):
    prefix = Path(record["artifact_prefix"])
    frames = imageio.mimread(str(prefix) + ".gif")
    assert frames
    assert all(frame.ndim == 3 and frame.shape[2] in (3, 4) for frame in frames)
    assert all(frame.shape[0] > 0 and frame.shape[1] > 0 for frame in frames)
    for step in range(record["num_steps"]):
        snapshot = imageio.imread(str(prefix) + f"_{step}.png")
        assert snapshot.shape[0] > 0 and snapshot.shape[1] > 0
    locations = np.load(str(prefix) + "_locations.npy", allow_pickle=True)
    round_trips = np.load(str(prefix) + "_round_trips.npy")
    assert len(locations) == record["num_steps"]
    assert all(len(row) == record["init_ants"] for row in locations)
    assert round_trips.shape == (record["num_steps"],)
    assert round_trips[-1] == record["num_round_trips"] / record["max_ants"]
    assert np.isfinite(record["coeff"]) and record["coeff"] >= 0


def _import_figure(name, monkeypatch, tmp_path):
    """Import a figure module from a scratch directory so its ``imgs/``
    mkdir side effect never touches the repository."""
    monkeypatch.chdir(tmp_path)
    sys.path.insert(0, str(REPO_ROOT))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(REPO_ROOT))


def test_figure_1_constants(monkeypatch, tmp_path):
    fig = _import_figure("figure_1", monkeypatch, tmp_path)
    assert fig.NAME == "main"
    assert fig.NUM_STEPS == 2000
    assert fig.INIT_ANTS == fig.MAX_ANTS == 70


def test_published_comparison_design(monkeypatch, tmp_path):
    fig = _import_figure("figure_2", monkeypatch, tmp_path)
    assert fig.COLONY_SIZES == (10, 30, 50, 70)
    assert fig.NUM_AVERAGE == 5
    assert fig.NUM_STEPS == 2000


def test_figure_3_strict_prior_is_column_vector(monkeypatch, tmp_path):
    """The strict-preference vector must be a (NUM_OBSERVATIONS, 1) column;
    as a row vector it normalizes to a uniform (flat) preference."""
    fig = _import_figure("figure_3", monkeypatch, tmp_path)
    assert fig.C.shape == (cf.NUM_OBSERVATIONS, 1)
    normalized = MDP.normdist(fig.C + np.exp(-16))
    assert not np.isnan(normalized).any()
    assert normalized.min() < 1e-6
    assert normalized.max() > 0.3
    # low pheromone levels (0-4) get no preference
    assert np.all(normalized[:5] < 1e-6)
    assert np.all(normalized[5:] > normalized[4])


def test_invalid_strict_priors_do_not_reserve_a_replication_slot(monkeypatch, tmp_path):
    gradual = _import_figure("figure_2", monkeypatch, tmp_path)
    strict = _import_figure("figure_3", monkeypatch, tmp_path)
    monkeypatch.setattr(gradual, "COLONY_SIZES", (1,))
    monkeypatch.setattr(gradual, "NUM_AVERAGE", 1)
    monkeypatch.setattr(gradual, "NUM_STEPS", 2)
    settings = {"num_steps": 2, "colony_size": 1, "batch_id": "strict-column", "seed": 11}
    gradual.run(**settings)
    existing_entries = set(Path("imgs").iterdir())

    with pytest.raises(ValueError, match="T-maze prior must be.*column"):
        gradual.run_comparison("strict", strict.C.T, **settings)
    flat_prior = np.zeros_like(strict.C)
    with pytest.raises(ValueError, match="strict replication requires the canonical T-maze prior"):
        gradual.run_comparison("strict", flat_prior, **settings)
    assert set(Path("imgs").iterdir()) == existing_entries
    with pytest.raises(ValueError, match="missing repetitions"):
        gradual.require_full_replication(settings["batch_id"])

    smoke = gradual.run_comparison("strict", flat_prior, **{**settings, "num_steps": 1})
    assert smoke["mode"] == "smoke"
    strict.run(**settings)
    assert gradual.require_full_replication(settings["batch_id"]) == 1


def test_replication_receipt_requires_generated_artifacts(monkeypatch, tmp_path):
    gradual = _import_figure("figure_2", monkeypatch, tmp_path)
    monkeypatch.setattr(gradual, "COLONY_SIZES", (1,))
    monkeypatch.setattr(gradual, "NUM_AVERAGE", 1)
    monkeypatch.setattr(gradual, "NUM_STEPS", 1)
    actual_main = implementation.main

    def save_with_missing_gif(**settings):
        result = actual_main(**settings)
        Path(f"imgs/{settings['name']}.gif").unlink()
        return result

    monkeypatch.setattr(gradual, "main", save_with_missing_gif)
    with pytest.raises(ValueError, match=r"missing replication artifact: .*\.gif"):
        gradual.run(num_steps=1, colony_size=1, batch_id="no-gif", seed=11)
    assert not Path("imgs/compare_1_no-gif.jsonl").exists()


@pytest.mark.parametrize(
    ("module_name", "preference"),
    [("figure_2", "gradual"), ("figure_3", "strict")],
)
def test_seeded_smoke_repetitions_preserve_separate_artifacts(
    monkeypatch,
    tmp_path,
    module_name,
    preference,
):
    figure = _import_figure(module_name, monkeypatch, tmp_path)
    original_food = list(cf.FOOD_LOCATION)
    environments = _observe_real_simulation(monkeypatch)
    legacy = Path("imgs") / ("compare.txt" if preference == "gradual" else "compare_strict.txt")
    legacy.parent.mkdir(exist_ok=True)
    legacy.write_text("retained historical summary\n", encoding="utf-8")
    settings = {"num_steps": 5, "colony_size": 2}

    np.random.seed(81)
    first = figure.run(**settings, batch_id="batch-one", repetition=1, seed=173)
    _assert_saved_run(first)
    first_directory = Path(first["artifact_prefix"]).parent
    first_hashes = _artifact_hashes(first_directory)
    second = figure.run(**settings, batch_id="batch-one", repetition=2, seed=184)
    _assert_saved_run(second)
    assert first["run_id"] != second["run_id"]
    assert first["artifact_prefix"] != second["artifact_prefix"]
    assert _artifact_hashes(first_directory) == first_hashes
    assert first["summary_path"] == second["summary_path"]

    rows = [
        json.loads(line)
        for line in Path(first["summary_path"]).read_text(encoding="utf-8").splitlines()
    ]
    assert rows == [first, second]
    for record, env, repetition, seed in zip(rows, environments, (1, 2), (173, 184)):
        assert record["batch_id"] == "batch-one"
        assert record["mode"] == "smoke"
        assert Path("imgs/smoke") in Path(record["artifact_prefix"]).parents
        assert Path(record["summary_path"]).parent == Path("imgs/smoke")
        assert record["seed"] == seed
        assert record["repetition"] == repetition
        assert record["num_steps"] == record["completed_steps"] == 5
        assert record["colony_size"] == record["init_ants"] == record["max_ants"] == 2
        assert record["initial_food_location"] == env.initial_food == original_food
        assert record["switch"] is True
        assert record["preference"] == preference
        assert env.preference_inputs
        assert all(values == record["preference_values"] for values in env.preference_inputs)
        assert record["preference_values"] == figure.C.ravel().tolist()
        mirrored = [cf.GRID[0] - original_food[0], original_food[1]]
        assert env.food_history == [original_food, original_food, mirrored, mirrored, mirrored]
        _assert_saved_run(record)
    assert cf.FOOD_LOCATION == original_food

    np.random.seed(42)
    rng_before = np.random.get_state()
    third = figure.run(**settings, batch_id="batch-two", repetition=1, seed=173)
    rng_after = np.random.get_state()
    assert rng_before[0] == rng_after[0]
    np.testing.assert_array_equal(rng_before[1], rng_after[1])
    assert rng_before[2:] == rng_after[2:]
    _assert_saved_run(third)
    assert third["num_round_trips"] == first["num_round_trips"]
    assert third["coeff"] == first["coeff"]
    for suffix in ("locations", "round_trips"):
        np.testing.assert_array_equal(
            np.load(f"{first['artifact_prefix']}_{suffix}.npy", allow_pickle=True),
            np.load(f"{third['artifact_prefix']}_{suffix}.npy", allow_pickle=True),
        )
    assert third["batch_id"] != first["batch_id"]
    assert third["artifact_prefix"] not in (first["artifact_prefix"], second["artifact_prefix"])
    assert third["summary_path"] != first["summary_path"]
    assert _artifact_hashes(first_directory) == first_hashes
    assert legacy.read_text(encoding="utf-8") == "retained historical summary\n"

    before_collision = _artifact_hashes(Path("imgs"))
    rng_before = np.random.get_state()
    with pytest.raises(FileExistsError):
        figure.run(**settings, batch_id="batch-one", repetition=1, seed=123)
    rng_after = np.random.get_state()
    assert _artifact_hashes(Path("imgs")) == before_collision
    assert rng_before[0] == rng_after[0]
    np.testing.assert_array_equal(rng_before[1], rng_after[1])
    assert rng_before[2:] == rng_after[2:]


@pytest.mark.parametrize("module_name", ["figure_2", "figure_3"])
def test_figure_invocations_generate_new_batch_identity(monkeypatch, tmp_path, module_name):
    figure = _import_figure(module_name, monkeypatch, tmp_path)
    first = figure.run(num_steps=1, colony_size=1)
    first_directory = Path(first["artifact_prefix"]).parent
    first_hashes = _artifact_hashes(first_directory)
    second = figure.run(num_steps=1, colony_size=1)
    assert first["batch_id"] != second["batch_id"]
    assert first["run_id"] != second["run_id"]
    assert first["artifact_prefix"] != second["artifact_prefix"]
    _assert_saved_run(first)
    _assert_saved_run(second)
    assert _artifact_hashes(first_directory) == first_hashes


def test_full_replication_requires_exactly_one_complete_run_per_policy_size_and_repetition(
    monkeypatch,
    tmp_path,
):
    gradual = _import_figure("figure_2", monkeypatch, tmp_path)
    strict = _import_figure("figure_3", monkeypatch, tmp_path)
    # Scale the design for real, brief simulations without changing the published constants.
    monkeypatch.setattr(gradual, "COLONY_SIZES", (1, 2))
    monkeypatch.setattr(gradual, "NUM_AVERAGE", 2)
    monkeypatch.setattr(gradual, "NUM_STEPS", 2)
    batch = "paired"
    for figure in (gradual, strict):
        monkeypatch.setattr(sys, "argv", [figure.__file__, "--batch-id", batch, "--seed", "11"])
        gradual.run_comparison_cli(figure.run)
    assert gradual.require_full_replication(batch) == 4

    summary = Path("imgs") / f"compare_strict_2_{batch}.jsonl"
    complete = summary.read_text(encoding="utf-8")
    first_line, last_line = complete.splitlines()
    summary.unlink()
    with pytest.raises(ValueError, match=r"compare_strict_2_.*missing repetitions \[1, 2\]"):
        gradual.require_full_replication(batch)

    smoke = strict.run(num_steps=1, colony_size=2, batch_id=batch, repetition=1, seed=12)
    assert smoke["mode"] == "smoke"
    with pytest.raises(ValueError, match=r"missing repetitions \[1, 2\]"):
        gradual.require_full_replication(batch)

    summary.write_text(first_line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"missing repetitions \[2\]"):
        gradual.require_full_replication(batch)

    summary.write_text(complete + last_line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate repetition"):
        gradual.require_full_replication(batch)

    last = json.loads(last_line)
    last["seed"] += 1
    summary.write_text(first_line + "\n" + json.dumps(last) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="different seeds"):
        gradual.require_full_replication(batch)

    last = json.loads(last_line)
    last["preference_values"][0] = False
    summary.write_text(first_line + "\n" + json.dumps(last) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="does not match the replication design"):
        gradual.require_full_replication(batch)

    summary.write_text(complete, encoding="utf-8")
    prefix = last["artifact_prefix"]
    for suffix in ("_round_trips.npy", "_locations.npy", ".gif", "_0.png", "_1.png"):
        artifact = Path(f"{prefix}{suffix}")
        original = artifact.read_bytes()
        artifact.unlink()
        with pytest.raises(ValueError, match="missing replication artifact") as missing:
            gradual.require_full_replication(batch)
        assert str(artifact) in str(missing.value)
        artifact.touch()
        with pytest.raises(ValueError, match="not a nonempty file") as empty:
            gradual.require_full_replication(batch)
        assert str(artifact) in str(empty.value)
        if suffix.endswith((".gif", ".png")):
            artifact.write_bytes(original[:1])
            with pytest.raises(ValueError, match="unreadable replication image") as unreadable:
                gradual.require_full_replication(batch)
            assert str(artifact) in str(unreadable.value)
        artifact.write_bytes(original)

    animation = Path(f"{prefix}.gif")
    original = animation.read_bytes()
    # Use distinct frames so the encoder cannot merge them. Damage only the second frame.
    frames = np.random.default_rng(32).integers(0, 256, (2, 32, 32), dtype=np.uint8)
    imageio.mimsave(animation, frames)
    animation.write_bytes(animation.read_bytes()[:-128])
    with Image.open(animation) as image:
        image.load()
        image.seek(1)
    with pytest.raises(ValueError, match=r"unreadable replication image: .*\.gif"):
        gradual.require_full_replication(batch)
    animation.write_bytes(original)

    locations = Path(f"{prefix}_locations.npy")
    original = locations.read_bytes()
    np.save(locations, np.load(locations, allow_pickle=True)[:, :1, :])
    with pytest.raises(ValueError, match="incomplete location history"):
        gradual.require_full_replication(batch)
    locations.write_bytes(original)

    history = Path(f"{prefix}_round_trips.npy")
    original = history.read_bytes()
    np.save(history, np.load(history)[:-1])
    with pytest.raises(ValueError, match="incomplete step history"):
        gradual.require_full_replication(batch)
    history.write_bytes(original)
    assert gradual.require_full_replication(batch) == 4


def test_cli_shared_batch_id_and_seed_pair_policy_variants(monkeypatch, tmp_path):
    gradual = _import_figure("figure_2", monkeypatch, tmp_path)
    strict = _import_figure("figure_3", monkeypatch, tmp_path)
    monkeypatch.setattr(gradual, "COLONY_SIZES", (1,))
    monkeypatch.setattr(gradual, "NUM_AVERAGE", 1)
    monkeypatch.setattr(gradual, "NUM_STEPS", 1)
    batch = "documented-pair"
    for figure in (gradual, strict):
        monkeypatch.setattr(sys, "argv", [figure.__file__, "--batch-id", batch, "--seed", "11"])
        gradual.run_comparison_cli(figure.run)

    gradual_record = json.loads(
        Path(f"imgs/compare_1_{batch}.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    strict_record = json.loads(
        Path(f"imgs/compare_strict_1_{batch}.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert gradual_record["batch_id"] == strict_record["batch_id"] == batch
    assert gradual_record["repetition"] == strict_record["repetition"] == 1
    assert gradual_record["seed"] == strict_record["seed"] == 11
    assert gradual.require_full_replication(batch) == 1

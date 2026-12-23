"""Gradual T-maze comparison and shared control for Figures 2 and 3."""

import argparse
import json
import re
from pathlib import Path
from secrets import randbits
from stat import S_ISREG
from struct import error as StructError
from uuid import uuid4
from zlib import crc32

import numpy as np
from PIL import Image, ImageSequence

import config as cf
from ants import main

NUM_AVERAGE = 5
NUM_STEPS = 2000
COLONY_SIZES = (10, 30, 50, 70)
C = np.asarray(cf.T_MAZE_PREFERENCES["gradual"], dtype=float)[:, None]

_OUTPUT = Path("imgs")
_CONDITIONS = {"gradual": "compare", "strict": "compare_strict"}
_SEED_LIMIT = 2**32


def _batch_id(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("batch ID must contain only letters, digits, underscores or hyphens")
    return value


def _valid_seed(value):
    return type(value) is int and 0 <= value < _SEED_LIMIT


def _run_paths(root, preference, batch_id, colony_size, repetition):
    condition = f"{_CONDITIONS[preference]}_{colony_size}"
    run_id = f"{condition}_{batch_id}_r{repetition}"
    return condition, run_id, root / f"{condition}_{batch_id}.jsonl", root / run_id / run_id


def _records(summary_path):
    try:
        handle = summary_path.open(encoding="utf-8")
    except FileNotFoundError:
        return []
    with handle:
        rows = [json.loads(line) for line in handle]
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"invalid repetition record in {summary_path}")
    return rows


def _completed_steps(history_path):
    history = np.load(history_path, mmap_mode="r", allow_pickle=False)
    (steps,) = history.shape
    return steps


def _replication_file(name):
    path = Path(name)
    try:
        info = path.stat()
    except FileNotFoundError:
        raise ValueError(f"missing replication artifact: {path}") from None
    if not S_ISREG(info.st_mode) or info.st_size == 0:
        raise ValueError(f"replication artifact is not a nonempty file: {path}")
    return path


def _require_replication_image(name, image_format):
    path = _replication_file(name)
    try:
        with Image.open(path, formats=[image_format]) as image:
            # Decode each frame without retaining the animation or copying pixel arrays.
            for frame in ImageSequence.Iterator(image):
                frame.load()
    except (
        OSError,
        SyntaxError,
        ValueError,
        IndexError,
        StructError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValueError(f"unreadable replication image: {path}") from exc


def _require_replication_artifacts(artifact_prefix, num_steps, colony_size):
    history = _replication_file(f"{artifact_prefix}_round_trips.npy")
    if _completed_steps(history) != num_steps:
        raise ValueError(f"incomplete step history: {history}")

    locations = _replication_file(f"{artifact_prefix}_locations.npy")
    # The producer saves object arrays. Inspect their headers without unpickling data.
    with locations.open("rb") as handle:
        version = np.lib.format.read_magic(handle)
        if version == (1, 0):
            shape, _, dtype = np.lib.format.read_array_header_1_0(handle)
        elif version == (2, 0):
            shape, _, dtype = np.lib.format.read_array_header_2_0(handle)
        else:
            raise ValueError(f"unsupported location history format: {locations}")
        if shape != (num_steps, colony_size, 2) or dtype.kind != "O" or not handle.read(1):
            raise ValueError(f"incomplete location history: {locations}")

    _require_replication_image(f"{artifact_prefix}.gif", "GIF")
    # Match the zero-based snapshot cadence in ants.main.
    for step in range(0, num_steps, max(1, num_steps // 20)):
        _require_replication_image(f"{artifact_prefix}_{step}.png", "PNG")


def run_comparison(
    preference,
    prior,
    *,
    num_steps,
    colony_size,
    batch_id=None,
    repetition=1,
    seed=None,
):
    """Save one successful run, isolating exploratory runs from replication records."""
    if prior.shape != (cf.NUM_OBSERVATIONS, 1):
        raise ValueError(f"T-maze prior must be a ({cf.NUM_OBSERVATIONS}, 1) column")

    batch_id = uuid4().hex if batch_id is None else _batch_id(batch_id)
    seed = randbits(32) if seed is None else seed
    if not _valid_seed(seed):
        raise ValueError("seed must be an integer in [0, 2**32)")
    if any(type(value) is not int or value < 1 for value in (num_steps, colony_size, repetition)):
        raise ValueError("steps, colony size and repetition must be positive integers")

    is_replication = (
        num_steps == NUM_STEPS and colony_size in COLONY_SIZES and repetition <= NUM_AVERAGE
    )
    if is_replication:
        canonical = cf.T_MAZE_PREFERENCES[preference]
        if prior.dtype.kind not in "iuf" or not np.array_equal(prior[:, 0], canonical):
            raise ValueError(f"{preference} replication requires the canonical T-maze prior")
        preference_values = list(canonical)
    else:
        preference_values = prior.ravel().tolist()

    root = _OUTPUT if is_replication else _OUTPUT / "smoke"
    condition, run_id, summary_path, artifact_prefix = _run_paths(
        root,
        preference,
        batch_id,
        colony_size,
        repetition,
    )
    if any(row.get("repetition") == repetition for row in _records(summary_path)):
        raise FileExistsError(f"repetition already recorded: {summary_path} #{repetition}")
    # Refuse existing partial runs as well as previously recorded successes.
    artifact_prefix.parent.mkdir(parents=True)

    initial_food = list(cf.FOOD_LOCATION)
    random_state = np.random.get_state()
    try:
        np.random.seed(seed)
        num_round_trips, _paths, coeff = main(
            num_steps=num_steps,
            init_ants=colony_size,
            max_ants=colony_size,
            C=prior,
            save=True,
            switch=True,
            name=str(artifact_prefix.relative_to(_OUTPUT)),
        )
    finally:
        np.random.set_state(random_state)

    if is_replication:
        _require_replication_artifacts(artifact_prefix, num_steps, colony_size)
        completed_steps = num_steps
    else:
        completed_steps = _completed_steps(f"{artifact_prefix}_round_trips.npy")
        if completed_steps != num_steps:
            raise ValueError(f"{run_id} completed {completed_steps} of {num_steps} steps")
    print(f"num_round_trips_{colony_size} {num_round_trips} / coeff {coeff}")
    record = {
        "run_id": run_id,
        "batch_id": batch_id,
        "condition": condition,
        "mode": "replication" if is_replication else "smoke",
        "repetition": repetition,
        "seed": seed,
        "colony_size": colony_size,
        "num_steps": num_steps,
        "completed_steps": completed_steps,
        "init_ants": colony_size,
        "max_ants": colony_size,
        "initial_food_location": initial_food,
        "switch": True,
        "preference": preference,
        "preference_values": preference_values,
        "num_round_trips": int(num_round_trips),
        "coeff": float(coeff),
        "artifact_prefix": str(artifact_prefix),
        "summary_path": str(summary_path),
    }
    with summary_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    return record


def require_full_replication(batch_id):
    """Return the number of complete pairs or refuse; scientific review is separate."""
    _batch_id(batch_id)
    repetitions = set(range(1, NUM_AVERAGE + 1))
    used_seeds = set()
    for colony_size in COLONY_SIZES:
        pair_seeds = {}
        for preference in _CONDITIONS:
            _, _, summary_path, _ = _run_paths(_OUTPUT, preference, batch_id, colony_size, 1)
            seeds = {}
            for row in _records(summary_path):
                repetition = row.get("repetition")
                if type(repetition) is not int or repetition not in repetitions:
                    raise ValueError(f"unexpected repetition in {summary_path}: {repetition}")
                if repetition in seeds:
                    raise ValueError(f"duplicate repetition in {summary_path}: {repetition}")
                condition, run_id, _, artifact_prefix = _run_paths(
                    _OUTPUT,
                    preference,
                    batch_id,
                    colony_size,
                    repetition,
                )
                expected = {
                    "run_id": run_id,
                    "batch_id": batch_id,
                    "condition": condition,
                    "mode": "replication",
                    "preference": preference,
                    "colony_size": colony_size,
                    "num_steps": NUM_STEPS,
                    "completed_steps": NUM_STEPS,
                    "init_ants": colony_size,
                    "max_ants": colony_size,
                    "initial_food_location": cf.FOOD_LOCATION,
                    "switch": True,
                    "preference_values": list(cf.T_MAZE_PREFERENCES[preference]),
                    "artifact_prefix": str(artifact_prefix),
                    "summary_path": str(summary_path),
                }
                seed = row.get("seed")
                if (
                    not _valid_seed(seed)
                    or any(row.get(key) != value for key, value in expected.items())
                    or any(type(value) not in (int, float) for value in row["preference_values"])
                ):
                    raise ValueError(f"{run_id} does not match the replication design")
                _require_replication_artifacts(artifact_prefix, NUM_STEPS, colony_size)
                seeds[repetition] = seed
            missing = repetitions - seeds.keys()
            if missing:
                raise ValueError(f"{summary_path} is missing repetitions {sorted(missing)}")
            pair_seeds[preference] = seeds

        seeds = pair_seeds["gradual"]
        if seeds != pair_seeds["strict"]:
            raise ValueError(f"policy variants use different seeds at colony size {colony_size}")
        for seed in seeds.values():
            if seed in used_seeds:
                raise ValueError(f"seed {seed} is reused across replication pairs")
            used_seeds.add(seed)
    return len(used_seeds)


def run_comparison_cli(run):
    parser = argparse.ArgumentParser(description="Run one policy variant of the T-maze comparison")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true", help="run five steps with two ants")
    mode.add_argument("--check-replication", metavar="BATCH", help="check both policy variants")
    parser.add_argument("--batch-id", help="reuse the same batch ID for both policy variants")
    parser.add_argument("--seed", type=int, help="base seed; defaults to one derived from batch ID")
    args = parser.parse_args()
    try:
        if args.check_replication is not None:
            count = require_full_replication(args.check_replication)
            print(f"{count} complete paired repetitions; scientific review still required.")
            return
        batch_id = uuid4().hex if args.batch_id is None else _batch_id(args.batch_id)
        seed = crc32(batch_id.encode()) if args.seed is None else args.seed
        if not _valid_seed(seed):
            raise ValueError("seed must be an integer in [0, 2**32)")
        print(f"Batch {batch_id}, base seed {seed}")
        if args.smoke:
            run(batch_id=batch_id, seed=seed, num_steps=5, colony_size=2)
            return
        for repetition in range(1, NUM_AVERAGE + 1):
            for index, colony_size in enumerate(COLONY_SIZES):
                offset = (repetition - 1) * len(COLONY_SIZES) + index
                run(
                    batch_id=batch_id,
                    repetition=repetition,
                    seed=(seed + offset) % _SEED_LIMIT,
                    num_steps=NUM_STEPS,
                    colony_size=colony_size,
                )
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


def run(*, num_steps, colony_size, batch_id=None, repetition=1, seed=None):
    return run_comparison(
        "gradual",
        C,
        num_steps=num_steps,
        colony_size=colony_size,
        batch_id=batch_id,
        repetition=repetition,
        seed=seed,
    )


if __name__ == "__main__":
    run_comparison_cli(run)

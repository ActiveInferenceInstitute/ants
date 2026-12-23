"""Strict T-maze comparison for Figure 3."""

import numpy as np

import config as cf
from figure_2 import run_comparison, run_comparison_cli

C = np.asarray(cf.T_MAZE_PREFERENCES["strict"])[:, None]


def run(*, num_steps, colony_size, batch_id=None, repetition=1, seed=None):
    return run_comparison(
        "strict",
        C,
        num_steps=num_steps,
        colony_size=colony_size,
        batch_id=batch_id,
        repetition=repetition,
        seed=seed,
    )


if __name__ == "__main__":
    run_comparison_cli(run)

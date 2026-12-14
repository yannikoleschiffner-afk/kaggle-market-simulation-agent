"""Consistency check for m1_state_core.step.

step() does not re-implement the rules: it loads an observation into a fresh
official environment and advances it by one turn. This test checks that doing
so reproduces the engine's own next state (farms, shed and market inventory)
over 5 seeds x 50 turns of random farmer moves.
"""
import os
import random
import pytest
import kaggle_environments

from m1_state_core import step

def get_random_action(obs):
    acts = ["NORTH", "SOUTH", "EAST", "WEST", "WATER", "HARVEST", "PASS"]

    return {
        "farmer": [random.choice(acts)],
        "market": []
    }

@pytest.mark.skipif(os.environ.get("TWIN_AVAILABLE", "true").lower() == "false", reason="Skipping the step-wrapper check")
def test_step_wrapper_matches_engine():
    for seed in range(42, 47):
        env = kaggle_environments.make('kaggriculture', configuration={'episodeSteps': 50, 'seed': seed})
        env.reset()

        while not env.done:
            obs = env.state[0].observation

            a1 = get_random_action(obs)
            a2 = get_random_action(obs)

            actions = [a1, a2]

            # One step through the m1 wrapper
            m1_next_obs = step(obs, {'episodeSteps': 50, 'seed': seed}, a1, a2)

            # The same step in the original environment
            env.step(actions)
            engine_next_obs = env.state[0].observation

            assert m1_next_obs["farms"] == engine_next_obs["farms"]
            assert m1_next_obs["private"]["shed"] == engine_next_obs["private"]["shed"]
            assert m1_next_obs["market"]["inventory"] == engine_next_obs["market"]["inventory"]

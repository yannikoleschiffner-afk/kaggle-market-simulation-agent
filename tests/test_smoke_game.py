"""One full game (720 turns) of the agent against the Kaggle starter agent."""
import os
from kaggle_environments import make

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_full_game_against_starter():
    env = make("kaggriculture", configuration={"episodeSteps": 720, "seed": 42}, debug=True)
    env.run([os.path.join(REPO, "main.py"), "starter"])
    final = env.steps[-1]
    assert len(env.steps) == 720
    assert [s.status for s in final] == ["DONE", "DONE"]
    assert final[0].reward > final[1].reward

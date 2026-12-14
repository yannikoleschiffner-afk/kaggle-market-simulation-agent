<!-- header:start: banner and badges are generated; edit the generator, not this block -->
<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/banner-dark.svg">
  <img alt="Rule-based agent for a Kaggle market simulation. Kaggriculture: daily planner, tiered task dispatch and paced market selling. The agent&#x27;s 10 by 10 farm at the start of days 0, 5, 10, 15, 20 and 25 and after the last turn in one local game (seed 42, against the Kaggle starter agent), which it ended with 137,537 in money to 3,421; at the end it held 14 crop tiles (10 wheat, 4 strawberry), 11 animals (8 cows, 2 geese, 1 sheep), 3 empty pens, 9 weeds, 38 empty tiles and 25 locked tiles." src=".github/assets/banner-light.svg" width="100%">
</picture>
</p>
<!-- header:end -->

A rule-based agent for [**Kaggriculture**](https://www.kaggle.com/competitions/kaggriculture), a Kaggle simulation competition (2026). Two players run competing farms for a 30-day season (720 turns, 24 per day), each with a farmer and hireable farm hands. They plant crops, raise animals and sell into a shared market whose prices react to supply and to the shops that unlock in town. The richest farm at the end wins.

**Result:** top 100 of 10,000+ participants in the final ranking (September 2026).

The game is hard for a simple bot: prices fall as both players sell, animals escape if they go unfed for two days, crops turn to weeds after two days without water, each extra hand hired in a day costs the next Fibonacci number (and all hands are dismissed at midnight), and the random shop draw changes which products are worth producing.

## Architecture

The agent separates *what to produce* (m3) from *who does it* (m4) and *when to sell* (m5). Each turn runs the same pipeline:

```mermaid
flowchart TD
    obs["Observation (every turn)"]
    m1h["m1 helpers<br/>town demand per product, opponent farm scan"]
    m3["m3 RulePlanner (hour 0 only)<br/>herd, crop mix, hires, land"]
    m4["m4 MultiAgentDispatcher<br/>tasks in priority tiers, quadrant routes"]
    m5["m5 MicroTrader<br/>paced sales, then the day's buys"]
    lint["m1 lint_actions<br/>pre-submit check"]
    act["Actions: farmer, hands, up to 10 market orders"]
    m6["m6 plan genome<br/>(off in this repository)"]

    obs --> m1h
    obs --> m3
    obs --> m4
    obs --> m5
    m1h --> m3
    m1h --> m5
    m3 -->|planting plan| m4
    m3 -->|buy plan, hire target| m5
    m4 -->|seed needs| m5
    m4 -->|farmer and hand actions| lint
    m5 -->|market orders| lint
    lint --> act
    m6 -.-> m3
    m6 -.-> m4
    m6 -.-> m5
```

| Module | Role |
|---|---|
| `m1_state_core.py` | Helpers around the game state: the town's daily demand per product, a summary of the opponent's visible farm, a one-step wrapper around the official environment (used in the tests) and a pre-submit action check. |
| `m2_shadow_market.py` | Price-curve model that mirrors the environment's published formula (the tests check that the two agree) and a prototype for tracking the opponent's hidden stock. The agent itself does not import this module. |
| `m3_planner.py` | Daily rule-based planner: herd sizes, crop mix, hires and land purchases, conditioned on the shop draw and the opponent's farm. |
| `m4_dispatcher.py` | Task dispatcher for the farmer and the hands. It builds feeding, watering, harvesting, care, building and planting tasks, ranks them in strict priority tiers and assigns them by quadrant and route. |
| `m5_micro_trader.py` | Market orders each turn: paced sales first, then the buys for the day's plan (seeds, animals, feed wheat, land, hires). It holds wool and strawberries while their prices are low and liquidates the shed in stages from day 26. |
| `m6_plan_genome.py` | Optional rule genome that can shift the planner's targets, the dispatcher's tiers and the trader's pacing. During development an evolutionary search set it; that search code is not included, and here `GLOBAL_GENOME = None`, so the agent runs on the default values in m3, m4 and m5. |
| `main.py` | Kaggle entry point that runs the pipeline each turn. |
| `arena/` | Scripted sparring opponents (melon dumper, fertiliser crasher, pure cropper, wheat buyer). |
| `run_ladder.py` | Ladder: plays the agent against built-in and arena opponents over fixed seeds. |
| `tests/` | Checks that the copied rules and price formula match the environment, that the one-step wrapper reproduces the engine, and that a full game runs. |

## Design notes

A few of the rules, as implemented:

- **Task assignment (m4).** Every task gets a priority tier: feeding 100 (130 if the animal already missed a day), watering a plant that was dry yesterday 95, collecting fertiliser 91, care 90, watering inside the yield window 84, fertilising 83, collecting animal products 82, harvesting and building 80, routine watering 72, planting 70 (79 on days 0–6) and clearing weeds 65. Each worker first continues a task it has started (an animal visit, a build, a placement, fertilising), then takes the most urgent unclaimed animal visit (cost −1000 × tier + distance, so distance only breaks ties), and otherwise does field work in its home quadrant. Quadrants are staffed in proportion to their planted tiles; inside a quadrant, tiles are dealt to the workers in tier order and each worker walks its share as a nearest-neighbour route.
- **Watering by yield window (m4).** Watering counts as yield-relevant only inside a window: for one-time crops from day ⌈max_yield_day / 2⌉ to max_yield_day after planting, for recurring crops on their production days. Outside the window a plant only needs water to survive, so that task drops below harvests. A plant that was already dry yesterday jumps to tier 95.
- **Paced selling (m5).** The market prices every unit separately, so a large sale walks far down the price curve. When at least one shop in town buys milk, wool or eggs, the agent sells them in slices of ⌈d / 4⌉ units per turn (at least 2), where d is the town's daily consumption of that product; without such a shop, the fallback at the end of the order list sells whatever is left. Wool is held while its price is below 150 (205 when the town has at least two milk shops and two Yarn Stores) before day 25. The exception is an opponent with 8 or more sheep on days 10–24: the agent then sells its whole wool stock at once, before the opponent's supply reaches the market.
- **Hiring under a Fibonacci wage (m3).** Hand number k hired in a day costs the k-th Fibonacci number, and the crew is dismissed every midnight. The planner hires the largest crew for which money ≥ 2 × (that day's wages + 10 per animal for wheat seed) + 300, within a cap that rises from 5 hands on days 0–1 to 12 from day 12 (and at least 4 hands whenever money is at least 50). Before day 28 it never hires fewer hands than the day before.
- **Opponent-aware herd size (m3).** Both farms sell into the same town demand. With at most two Yarn Stores, the sheep target falls by one for every opposing sheep above five, and the cow target falls by two once the opponent has seven cows (neither below 2).
- **Staggered liquidation (m5).** From day 26 every turn sells part of each product in the shed: a third on day 26, half on days 27 and 28, and everything on day 29. Waiting until the last day would mean selling into a market that both farms are flooding.

## Results

Local ladder (`python run_ladder.py`, seeds 42–51, the agent is player 0). Margin is the agent's final money minus the opponent's. These opponents are simple scripted baselines, so the ladder is a sanity and regression check rather than a measure of strength.

| Opponent | Record | Mean margin | Min | Max |
|---|---|---|---|---|
| Kaggle `starter` | 10–0 | +118,050 | +101,369 | +134,116 |
| `random`\* | 30–0 | +118,369 | +79,221 | +142,071 |
| `pass` | 10–0 | +112,030 | +93,954 | +141,303 |
| `naive_melon_dumper` | 10–0 | +119,786 | +103,299 | +135,737 |
| `fertilizer_crasher` | 10–0 | +120,086 | +103,599 | +136,037 |
| `pure_cropper` | 10–0 | +118,606 | +102,119 | +134,557 |
| `wheat_buyer` | 10–0 | +110,436 | +67,607 | +135,549 |

\* The environment's `random` opponent is not seeded, so this row varies between runs. It pools three runs of the ten seeds (run means +117,016, +118,324 and +119,765); min and max are over all 30 games.

Rerun on 14 December 2026 with kaggle-environments 1.32.7 and Python 3.12: every game won, about 3.4 s per game. The six deterministic rows give identical results on every run.

On the live Kaggle leaderboard I used replays of losses against strong opponents to find and fix weaknesses.

## Running

From the repository root:

```bash
pip install -r requirements.txt   # kaggle-environments 1.32.7, pytest
python run_ladder.py              # the ladder above (70 games, about 4 minutes)
pytest                            # rule and price-formula conformance, wrapper check, one full game
```

Single game:

```python
from kaggle_environments import make
env = make("kaggriculture", debug=True)
env.run(["main.py", "arena/pure_cropper.py"])
print([s.reward for s in env.steps[-1]])
```

The Kaggle entry point is `agent()` in `main.py`, which imports the other modules.

## Stack

Python 3.12 · kaggle-environments 1.32.7 · pytest

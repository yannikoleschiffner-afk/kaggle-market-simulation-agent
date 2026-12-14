"""Kaggle entry point: one call to agent() per turn.

Turn pipeline:
  1. m3 RulePlanner sets the day's targets (at hour 0 only).
  2. m4 MultiAgentDispatcher assigns one task to the farmer and each hand.
  3. m5 MicroTrader composes up to 10 market orders (sales, then buys).
  4. m1 lint_actions checks the composed actions before they are returned.
"""
from typing import Dict, Any

from m1_state_core import lint_actions
from m3_planner import get_planner
from m4_dispatcher import MultiAgentDispatcher
from m5_micro_trader import MicroTrader

class AgentContext:
    def __init__(self):
        self.planner = get_planner()
        self.dispatcher = MultiAgentDispatcher()
        self.trader = MicroTrader()

ctx = AgentContext()

def _step(obs: Dict[str, Any], c: "AgentContext") -> Dict[str, Any]:
    # m3: daily plan, computed at the start of each day
    if obs["hour"] == 0:
        c.planner.solve(obs)

    # m4: task dispatch for the farmer and the hands
    decisions = c.planner.prev_solution if c.planner.prev_solution else {"plant": {}, "buy_animal": {}, "hires": 0}
    farmer_action, hand_actions, intents = c.dispatcher.dispatch(obs, decisions)

    # m5: market orders
    market_orders = c.trader.compose_orders(obs, intents, decisions)

    actions = {
        "farmer": farmer_action,
        "hands": hand_actions,
        "market": market_orders
    }

    # m1: pre-submit check (reports problems on stderr, does not alter actions)
    lint_actions(obs, actions)

    return actions

def agent(obs: Dict[str, Any], config: Dict[str, Any] = None) -> Dict[str, Any]:
    return _step(obs, ctx)

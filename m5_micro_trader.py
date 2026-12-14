"""Sell-side trader (m5).

Builds the market order list every turn (at most 10 orders): paced sales of
animal products, premium crops and staples, fertiliser and surplus wheat,
then the buys for the day's plan (seeds, animals, feed wheat, land, hires),
queued after the sales. From ENDGAME_LIQUIDATE_DAY it switches to a
staggered liquidation of the shed.
"""
from typing import Dict, Any, List, Set
import math

from turn_intents import TurnIntents
from m1_state_core import scan_enemy
from constants import (
    MARKET_I0, MARKET_PARAMS, ALL_RESOURCES,
    ENDGAME_LIQUIDATE_DAY, SHED_OVERFLOW_THRESHOLD,
    CROPS
)

# ── Tunable parameters (part of the same tuning search space as in m3; the
# genome can shift them) ──────────────────────────────────────────────────────
PACE_DIV = 4.0           # sell pacing: daily town demand / PACE_DIV units per turn
WOOL_HOLD = 150          # hold wool while its price is below this (before day 25)
WHEAT_RESERVE_MULT = 2.0 # feed reserve = number of animals * this
_BASE_KNOBS = {'PACE_DIV': PACE_DIV, 'WOOL_HOLD': WOOL_HOLD,
               'WHEAT_RESERVE_MULT': WHEAT_RESERVE_MULT}
try:
    from m6_plan_genome import consult as _genome_consult
    _HAS_GENOME = True
except ImportError:
    _genome_consult = None
    _HAS_GENOME = False

class MicroTrader:
    def __init__(self):
        self.trade_day = -1
        self.bought_cow = 0
        self.bought_sheep = 0
        self.bought_goose = 0
        self.bought_land = False

    def compose_orders(self, obs: Dict[str, Any], intents: TurnIntents, decisions: Dict[str, Any]) -> List[List[Any]]:
        global PACE_DIV, WOOL_HOLD, WHEAT_RESERVE_MULT
        # Genome deltas for the sell side. Always recomputed from the base
        # values, so a change made in one call cannot leak into the next.
        if _HAS_GENOME:
            g = _genome_consult(obs["day"], 0, 0, obs["farms"][obs["player"]]["money"])
            PACE_DIV = max(1.5, min(8.0, _BASE_KNOBS['PACE_DIV'] + g.get('pace_delta', 0)))
            WOOL_HOLD = max(40, min(280, _BASE_KNOBS['WOOL_HOLD'] + g.get('wool_hold_delta', 0)))
            WHEAT_RESERVE_MULT = max(0.5, min(4.0, _BASE_KNOBS['WHEAT_RESERVE_MULT'] + g.get('wheat_reserve_delta', 0)))
        # Draws with at least two milk shops and two Yarn Stores: hold wool
        # for a higher price (+55). The rule came out of earlier tuning
        # experiments; the combined demand absorbs the larger stock without a
        # price collapse. It is active whenever m6 imports, with or without
        # a genome.
        if _HAS_GENOME:
            shops = obs['town']['unlocked_shops']
            milk_n = sum(1 for s in shops if s in ('PIZZA_SHOP', 'ICE_CREAM_SHOP', 'SMOOTHIE_SHOP'))
            yarn_n = sum(1 for s in shops if s == 'YARN_STORE')
            if milk_n >= 2 and yarn_n >= 2:
                WOOL_HOLD = max(40, min(280, WOOL_HOLD + 55))
        orders = []
        private_shed = obs["private"]["shed"]
        day = obs["day"]
        cash = obs["farms"][obs["player"]]["money"]
        # Cash for the buy checks below (proceeds of this turn's sales are not counted).
        proj_cash = cash

        # Track which resources have been claimed by a handler this turn
        claimed: Set[str] = set()

        # =====================================================================
        # Phase 0: ENDGAME LIQUIDATION (day >= ENDGAME_LIQUIDATE_DAY = 26)
        # =====================================================================
        if day >= ENDGAME_LIQUIDATE_DAY:
            # Animals cannot be sold (they are not market PRODUCTS), so only
            # the tradeable resources are listed. Each turn sells a fraction of
            # the shed: a third on day 26, half on days 27 and 28, everything
            # on day 29. Spreading the sales from day 26 avoids selling into a
            # market that both players flood at the very end.
            if day == 26:
                frac = 3
            elif day == 27:
                frac = 2
            elif day == 28:
                frac = 2
            else:
                frac = 1
            for resource in ALL_RESOURCES:
                held = private_shed.get(resource, 0)
                if held > 0 and len(orders) < 10:
                    qty = held if frac == 1 else max(0, (held // frac) + (1 if day >= 29 else 0))
                    if qty > 0:
                        orders.append(["SELL", resource, qty])
                        claimed.add(resource)
            # Keep hiring: the final harvests and deliveries to the shed still
            # need workers (the environment dismisses every hand at midnight).
            hires_target = decisions.get("hires", 0)
            total_hands = len(obs["farms"][obs["player"]]["hands"])
            while total_hands < hires_target and len(orders) < 10:
                orders.append(["HIRE"])
                total_hands += 1
            return orders[:10]

        # =====================================================================
        # Phase 1: SELL TO FUND - continuous sales of animal products.
        # Paced only while a shop in town buys the product. Without one, the
        # product is left unclaimed here and the Phase 7 fallback sells it.
        # =====================================================================
        from m1_state_core import demand_drain_rate
        drain_map = demand_drain_rate(obs)
        enemy = scan_enemy(obs)
        enemy_sheep = enemy.get("animals", {}).get("SHEEP", 0)
        for resource in ["MILK", "WOOL", "EGG"]:
            held = private_shed.get(resource, 0)
            if held <= 0:
                continue
            demand_ok = drain_map.get(resource, 1) >= 7
            # Hold wool below WOOL_HOLD (it does not spoil). Selling into a
            # crashed market locks in the low price; town demand lifts the
            # price again before the endgame.
            price = obs["market"]["prices"].get(resource, 0)
            # Pre-emptive selling: a large opposing flock (8+ sheep) means
            # their wool is coming, so sell ours first while the price is still
            # high instead of holding into a joint endgame sale. This is a
            # prisoner's dilemma: the first seller gets the high price, the
            # one who holds may be left with the $1 floor.
            enemy_flock = resource == "WOOL" and enemy_sheep >= 8 and 10 <= day < 25
            if resource == "WOOL" and price < WOOL_HOLD and day < 25 and not enemy_flock:
                claimed.add(resource)
                continue
            if (demand_ok or day >= 26 or enemy_flock) and len(orders) < 10:
                # Paced selling: the market re-prices after every unit, so
                # selling the whole stock at once pushes far down the glut
                # side of the curve. Sell ceil(daily demand / PACE_DIV) units
                # per turn (at least 2) instead, so the shed empties at about
                # the production rate and the price stays near the scarcity
                # side. (Estimated at about +21.5k per game when introduced.)
                # In the endgame, or when pre-empting a large flock, sell
                # everything.
                if day >= 26 or enemy_flock:
                    qty = held
                else:
                    qty = min(held, max(2, int(math.ceil(drain_map.get(resource, 6) / PACE_DIV))))
                orders.append(["SELL", resource, qty])
                claimed.add(resource)

        # =====================================================================
        # Phase 1.5: Melon sales on days 8-13, as they mature
        # =====================================================================
        if day in [8, 9, 10, 11, 12, 13] and "MELON" not in claimed:
            shed_melons = private_shed.get("MELON", 0)
            if shed_melons > 0 and len(orders) < 10:
                orders.append(["SELL", "MELON", shed_melons])
                claimed.add("MELON")

        # =====================================================================
        # Phase 2: PACING CONTROLLER (premium crops)
        # Sell about 5 units plus kappa times the distance of the market
        # inventory below I0, capped per product.
        # =====================================================================
        kappa = 0.25
        for resource in ["STRAWBERRY", "MELON"]:
            if resource in claimed:
                continue
            my_shed = private_shed.get(resource, 0)
            if my_shed <= 0:
                continue
            inv = obs["market"]["inventory"].get(resource, MARKET_I0)
            diff = MARKET_I0 - inv
            # Crash guard: when the shared market is glutted (both players sell
            # the same harvest), hold rather than lock in a low price.
            price = obs["market"]["prices"].get(resource, 999)
            if resource == "STRAWBERRY" and price < 80 and day < 25 and my_shed < 60:
                claimed.add(resource)
                continue
            sell_caps = {"STRAWBERRY": 8, "MELON": 15}
            max_sell = sell_caps.get(resource, 5)
            drain = min(max_sell, 5.0)
            q = drain + kappa * diff
            q_int = int(round(max(1, q)))
            q_int = min(q_int, my_shed, max_sell)
            if q_int > 0 and len(orders) < 10:
                orders.append(["SELL", resource, q_int])
                claimed.add(resource)

        # =====================================================================
        # Phase 2.5: staples (carrot, tomato). They sell after the premium
        # crops (orders clear in sequence), but they must sell: carrots and
        # tomatoes left in the shed used to be unrealised revenue at the end.
        # =====================================================================
        for resource in ["CARROT", "TOMATO"]:
            if resource in claimed:
                continue
            held = private_shed.get(resource, 0)
            if held <= 0:
                continue
            demand_ok = drain_map.get(resource, 1) >= 7
            # Mid-game, only clear backlogs: small holdings are not worth the
            # order slots that the animal buys and premium sales need.
            if held > 15 and (demand_ok or day >= 26) and len(orders) < 10:
                orders.append(["SELL", resource, min(held, 10)])
                claimed.add(resource)

        # =====================================================================
        # Phase 3: FERTILIZER - sell the excess over a reserve for the field.
        # =====================================================================
        if "FERTILIZER" not in claimed:
            fert_held = private_shed.get("FERTILIZER", 0)
            reserve = 15 if day < 26 else 0
            excess = max(0, fert_held - reserve)
            if excess > 0 and len(orders) < 10:
                orders.append(["SELL", "FERTILIZER", excess])
                claimed.add("FERTILIZER")

        # =====================================================================
        # Phase 4: WHEAT - keep a feed reserve, sell the surplus.
        # =====================================================================
        if "WHEAT" not in claimed:
            wheat_held = private_shed.get("WHEAT", 0)
            wheat_price = obs["market"]["prices"].get("WHEAT", 25)
            total_shed = sum(private_shed.get(r, 0) for r in ALL_RESOURCES)

            # Daily feed need (field animals + shed animals awaiting placement)
            daily_feed_need = 0
            for row in obs["farms"][obs["player"]]["tiles"]:
                for t in row:
                    if isinstance(t, dict) and t.get("animal"):
                        daily_feed_need += 1
            daily_feed_need += private_shed.get("COW", 0) + private_shed.get("SHEEP", 0) + private_shed.get("GOOSE", 0)
            feed_reserve = daily_feed_need * 2

            # Sell when the shed holds more than the 2-day feed buffer and the
            # price is reasonable. The surplus should not sit until the
            # endgame: home-grown wheat is worth about 30-45 in cash, not just
            # feed.
            if wheat_held > feed_reserve + 6 and wheat_price >= 25 and day < 27:
                excess = wheat_held - feed_reserve - 3
                if excess > 0 and len(orders) < 10:
                    orders.append(["SELL", "WHEAT", excess])
                claimed.add("WHEAT")
            elif wheat_held > feed_reserve + 40:
                excess = wheat_held - feed_reserve
                if len(orders) < 10:
                    orders.append(["SELL", "WHEAT", excess])
                claimed.add("WHEAT")
            else:
                claimed.add("WHEAT")  # hold for the feed reserve

        # =====================================================================
        # Phase 5: BUYS, queued after the sales above (any hour).
        # m3 sets the daily plan; m5 places the buys as soon as cash allows.
        # =====================================================================
        def cash_after(amount):
            nonlocal proj_cash
            proj_cash -= amount

        if self.trade_day != day:
            self.trade_day = day
            self.bought_cow = 0
            self.bought_sheep = 0
            self.bought_goose = 0
            self.bought_land = False

        # Seeds first: cheap, and they drive growth.
        seed_prices = {"MELON": 80, "WHEAT": 10, "STRAWBERRY": 100, "CARROT": 30, "TOMATO": 50}
        for crop, qty in intents.next_turn_seed_needs.items():
            already_have = obs["private"]["seeds"].get(crop, 0)
            need = max(0, qty - already_have)
            price = seed_prices.get(crop, 50)
            if price >= 50:
                budget = min(2500, max(0, proj_cash - 100))
                affordable = max(0, budget // max(price, 1))
                need = min(need, affordable)
            if need > 0 and len(orders) < 10:
                orders.append(["BUY_SEED", crop, need])
                cash_after(need * price)

        # Animals: m3's daily plan, bought as soon as cash allows. Early-game
        # cash floor: animal buys must leave the day's essential budget (hires
        # and feed) intact. In earlier versions, buys that ate into it caused
        # bankruptcies around day 4.
        day_reserve = 150 if obs["day"] <= 6 else 50
        plan_animal = decisions.get("buy_animal", {})
        want_cow = max(0, plan_animal.get("COW", 0) - self.bought_cow)
        want_sheep = max(0, plan_animal.get("SHEEP", 0) - self.bought_sheep)
        want_goose = max(0, plan_animal.get("GOOSE", 0) - self.bought_goose)
        if len(orders) < 10:
            if want_cow > 0 and proj_cash >= 400 + day_reserve:
                qty = min(want_cow, 2)
                orders.append(["BUY_ANIMAL", "COW", qty])
                cash_after(qty * 400)
                self.bought_cow += qty
            if want_sheep > 0 and proj_cash >= 500 + day_reserve:
                qty = min(want_sheep, 2)
                orders.append(["BUY_ANIMAL", "SHEEP", qty])
                cash_after(qty * 500)
                self.bought_sheep += qty

        if len(orders) < 10:
            # Top up the wheat feed reserve. This covers days 0-3, before the
            # first home-grown wheat is harvested. Counts the animals already
            # owned plus the ones bought this turn.
            daily_feed_need = 0
            for row in obs["farms"][obs["player"]]["tiles"]:
                for t in row:
                    if isinstance(t, dict) and t.get("animal"):
                        daily_feed_need += 1
            daily_feed_need += private_shed.get("COW", 0) + private_shed.get("SHEEP", 0) + private_shed.get("GOOSE", 0)
            daily_feed_need += self.bought_cow + self.bought_sheep
            wheat_held = private_shed.get("WHEAT", 0)
            for inv in obs.get("private", {}).get("inventories", []):
                wheat_held += inv.get("WHEAT", 0)
            wheat_price = obs["market"]["prices"].get("WHEAT", 25)
            reserve_goal = daily_feed_need * WHEAT_RESERVE_MULT
            if daily_feed_need > 0 and wheat_held < reserve_goal:
                need = min(20, reserve_goal + 6 - wheat_held)
                affordable = max(0, (proj_cash - 200) // max(1, wheat_price))
                need = min(need, affordable)
                cost = need * wheat_price
                if need > 0 and len(orders) < 10:
                    orders.append(["BUY_PRODUCT", "WHEAT", need])
                    cash_after(cost)

        # Geese last: feed wheat comes first (a goose that leaves the day-0
        # herd without feed costs far more than its expected egg income).
        if want_goose > 0 and proj_cash >= 300 + day_reserve and len(orders) < 10:
            qty = min(want_goose, 2)
            orders.append(["BUY_ANIMAL", "GOOSE", qty])
            cash_after(qty * 300)
            self.bought_goose += qty

        # Land: at most one purchase per day. Prices: 1000, 2000, 4000.
        if decisions.get("buy_land", 0) and not self.bought_land and len(orders) < 10:
            n_extra = len(obs["farms"][obs["player"]]["unlocked_quadrants"]) - 1
            land_cost = [1000, 2000, 4000][min(2, max(0, n_extra))]
            if proj_cash >= land_cost + 100:
                orders.append(["BUY_LAND"])
                cash_after(land_cost)
                self.bought_land = True

        # Buying fertiliser at low prices was tried and removed. The town does
        # not consume fertiliser, so a crashed price never recovers, and the
        # buys were simply sold back in Phase 3 (about 1,125 units churned
        # for roughly zero net in self-play, at the cost of order slots and
        # shed space).

        # Hires last (the Fibonacci wage bill must not crowd out the buys above)
        hires_target = decisions.get("hires", 0)
        total_hands = len(obs["farms"][obs["player"]]["hands"])
        while total_hands < hires_target and len(orders) < 10 and proj_cash > 0:
            orders.append(["HIRE"])
            total_hands += 1

        # =====================================================================
        # Phase 6: SHED OVERFLOW safety net (sell the cheapest goods first)
        # =====================================================================
        total_shed = sum(private_shed.get(r, 0) for r in ALL_RESOURCES)
        if total_shed > SHED_OVERFLOW_THRESHOLD and len(orders) < 10:
            overflow = total_shed - SHED_OVERFLOW_THRESHOLD
            resource_by_price = []
            for r in ALL_RESOURCES:
                held = private_shed.get(r, 0)
                if held > 0:
                    resource_by_price.append((obs["market"]["prices"].get(r, 1), r, held))
            resource_by_price.sort()
            for price, r, held in resource_by_price:
                if overflow <= 0:
                    break
                sell_qty = min(held, overflow)
                if sell_qty > 0 and len(orders) < 10:
                    orders.append(["SELL", r, sell_qty])
                    claimed.add(r)
                    overflow -= sell_qty

        # =====================================================================
        # Phase 7: DEFAULT SELL (fallback: anything not handled above is sold,
        # keeping a 2-day wheat feed reserve)
        # =====================================================================
        for resource in ALL_RESOURCES:
            if resource in claimed:
                continue
            held = private_shed.get(resource, 0)
            if resource == "WHEAT":
                daily_feed_need = sum(
                    1 for row in obs["farms"][obs["player"]]["tiles"]
                    for t in row if isinstance(t, dict) and t.get("animal"))
                sellable = max(0, held - daily_feed_need * 2)
            else:
                sellable = held
            if sellable > 0 and len(orders) < 10:
                orders.append(["SELL", resource, sellable])
                claimed.add(resource)

        return orders[:10]

"""Daily planner (m3).

Runs once per day at hour 0 and returns the day's targets: animals to buy,
crops to plant, hands to hire and whether to buy the next land quadrant. The
rules are hand-written and conditioned on the shop draw and on the opponent's
visible farm. The trader (m5) executes the buys and the dispatcher (m4) turns
the planting plan into field tasks.
"""
from typing import Dict, Any
from m1_state_core import scan_enemy, demand_drain_rate
from m6_plan_genome import consult as genome_consult

FIB_SEQ = [1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233, 377]

# ── Herd targets ────────────────────────────────────────────────────────────
# Reference point: a top-scoring replay (final money about 136k) ran 7 cows and
# 13 sheep, bought from day 0 and complete by day 11. Here the herd is scaled
# to the shop draw: wool only pays when there are Yarn Stores, while milk
# usually pays (Pizza Shop, Ice Cream Shop and Smoothie Shop are common draws).
HERD_COWS_MAX = 7
HERD_SHEEP_BY_YARN = {0: 0, 1: 5, 2: 11, 3: 15, 4: 18}

DAY0_COWS = 2            # opening bet before the first shop is revealed on day 3;
                         # in one recorded game, opening with 3 cows on a draw
                         # without milk demand ran out of cash on day 4
DAY0_SHEEP = 2

# ── Tunable parameters ───────────────────────────────────────────────────────
# These were the search space of an evolutionary tuner used during
# development; the tuner itself is not part of this repository.
COW_BASE = 4            # cow target from the day-6 gate onwards (3 was too few:
                        # in lost games the opponent had 8-9 cows against our 5
                        # on draws with milk demand)
COW_PER_MILK = 3.0      # extra cows per milk shop (2.5 left milk draws under-herded)
COW_PREGATE = 3         # cow cap before the day-6 gate
STRAW_RATE = 5          # strawberry plantings per day
MELON_TOTAL = 16        # total melon plants (replays of top agents show a melon
                        # harvest spike around day 10 behind a cash lead of
                        # about 2.8 times)
HIRE_D0 = 5             # maximum hires on days 0-1 (the early wheat sales pay for
                        # the extra hand)
CAP_PLANTS = 60         # maximum number of plants on the field
WHEAT_TARGET_MULT = 1.0 # wheat target = max(6, mouths * this)

def _daily_hire_cost(num_hands):
    return sum(FIB_SEQ[i] for i in range(num_hands))

class RulePlanner:
    def __init__(self):
        self.prev_solution = None

    def solve(self, state: Dict[str, Any]) -> Dict[str, Any]:
        day = state["day"]
        me = state["farms"][state["player"]]
        money = me["money"]
        unlocked = len(me.get("unlocked_quadrants", ["NW"]))

        num_cows = 0; num_sheep = 0; num_geese = 0; num_animals = 0; num_plants = 0
        num_wheat_planted = 0; num_straw_planted = 0; num_melon_planted = 0
        num_carrot_planted = 0
        for row in me["tiles"]:
            for t in row:
                if isinstance(t, dict):
                    if t.get("animal") == "COW": num_cows += 1; num_animals += 1
                    elif t.get("animal") == "SHEEP": num_sheep += 1; num_animals += 1
                    elif t.get("animal") == "GOOSE": num_geese += 1; num_animals += 1
                    elif t.get("animal"): num_animals += 1
                    elif t.get("kind") == "PLANT":
                        num_plants += 1
                        c = t.get("crop")
                        if c == "WHEAT": num_wheat_planted += 1
                        elif c == "STRAWBERRY": num_straw_planted += 1
                        elif c == "MELON": num_melon_planted += 1
                        elif c == "CARROT": num_carrot_planted += 1

        cows_in_shed = state.get("private", {}).get("shed", {}).get("COW", 0)
        sheep_in_shed = state.get("private", {}).get("shed", {}).get("SHEEP", 0)
        geese_in_shed = state.get("private", {}).get("shed", {}).get("GOOSE", 0)
        total_cows = num_cows + cows_in_shed
        total_sheep = num_sheep + sheep_in_shed
        total_geese = num_geese + geese_in_shed

        # ── Shop draw ──
        shops = state.get("town", {}).get("unlocked_shops", [])
        drain = demand_drain_rate(state)
        yarn = sum(1 for s in shops if s == "YARN_STORE")
        milk_shops = sum(1 for s in shops if s in ("PIZZA_SHOP", "ICE_CREAM_SHOP", "SMOOTHIE_SHOP"))
        pet_cafes = sum(1 for s in shops if s == "PET_CAFE")
        # Cows only pay if there is milk demand. Delayed step ramp: at most 3
        # cows up to day 5 (with 5 or more cows, milk prices collapse on draws
        # without milk shops), then from day 6 a base of COW_BASE plus
        # COW_PER_MILK per visible milk shop, and only 2 cows once a draw is
        # confirmed to have no milk shop. A variant that started from a base of
        # 5 cows scored better on the local suite but lost about 14k against
        # one strong opponent, because it bought cows into markets with no
        # milk demand.
        if day <= 5:
            # Before the gate, buy up to COW_PREGATE only if a milk shop has
            # been revealed; otherwise nothing is added to the opening herd.
            cows_target = COW_PREGATE if milk_shops >= 1 else 1
        elif milk_shops == 0 and day >= 9:
            cows_target = 2
        else:
            cows_target = min(13, COW_BASE + COW_PER_MILK * milk_shops)
        sheep_target = HERD_SHEEP_BY_YARN.get(min(yarn, 4), 0)
        # Wool demand is shared with the opponent, so the two flocks together
        # should stay within what the town absorbs. Town demand grows with the
        # number of Yarn Stores, so the cut only applies to draws with 0-2 of
        # them. With 3 Yarn Stores (37 units of wool demand per day) a full
        # flock still sells at high prices.
        enemy = scan_enemy(state)
        enemy_sheep = enemy.get("animals", {}).get("SHEEP", 0)
        if enemy_sheep >= 5 and yarn <= 2:
            sheep_target = max(2, sheep_target - (enemy_sheep - 5))
        # Same logic for milk: if the opponent already has 7 or more cows, the
        # milk price will be depressed, so buy fewer.
        enemy_cows = enemy.get("animals", {}).get("COW", 0)
        if enemy_cows >= 7:
            cows_target = max(2, cows_target - 2)
        bakeries = sum(1 for s in shops if s == "BAKERY")
        brunches = sum(1 for s in shops if s == "BRUNCH_SPOT")
        # Egg demand comes from Bakeries and Brunch Spots (SHOPS table). Both
        # count together, so one of each is enough to justify geese.
        egg_shops = bakeries + brunches
        geese_target = min(8, egg_shops * 3) if egg_shops >= 2 else 0

        # ── Optional plan genome (m6): deltas on top of the default targets,
        # clamped to safe ranges. The genome is off (consult returns an empty
        # dict), so this block has no effect in the agent as shipped.
        genome = genome_consult(day, milk_shops, yarn, money, {
            'sheep': enemy.get('animals', {}).get('SHEEP', 0),
            'cows': enemy.get('animals', {}).get('COW', 0),
            'plants': enemy.get('plants', 0),
        })
        if genome:
            cows_target = max(0, min(14, cows_target + genome.get('cow_delta', 0)))
            sheep_target = max(0, min(20, sheep_target + genome.get('sheep_delta', 0)))
            geese_target = max(0, min(8, geese_target + genome.get('goose_delta', 0)))

        # ── Animals: daily buy plan (up to 2 per type per order). m5 places the
        # buys as soon as there is cash for them. ──
        buy_animal = {}
        cow_ok = day <= 17
        sheep_ok = day <= 21
        goose_ok = day <= 12
        if cow_ok and total_cows < cows_target:
            cap = 5 if milk_shops >= 4 else (4 if milk_shops >= 3 else 3)
            want = min(cap, cows_target - total_cows)
            buy_animal["COW"] = want
        if sheep_ok and total_sheep < sheep_target:
            cap = 3 if yarn >= 2 else 2
            buy_animal["SHEEP"] = min(cap, sheep_target - total_sheep)
        if goose_ok and total_geese < geese_target:
            buy_animal["GOOSE"] = min(2, geese_target - total_geese)
        # Day 0: fixed opening herd.
        if day == 0:
            buy_animal["COW"] = min(3, max(0, DAY0_COWS - total_cows))
            buy_animal["SHEEP"] = min(2, max(0, DAY0_SHEEP - total_sheep))

        # ── Land (m5 buys it when cash allows; the timing is set here) ──
        # Land prices are 1000, 2000 and 4000. The agent stops at three
        # quadrants: 75 tiles is about what the crew can keep watered, and
        # expanding further leaves the distant plants unwatered.
        buy_land = 0
        if unlocked == 1 and day >= 2:
            buy_land = 1
        elif unlocked == 2 and day >= 5:
            buy_land = 1
        if genome and 'land' in genome:
            buy_land = genome['land']

        # ── Labour ramp: hire cap rises from 5 to 12 by day 12, provided the
        # Fibonacci wage bill stays affordable ──
        mouths = num_animals + cows_in_shed + sheep_in_shed + geese_in_shed
        max_hires_by_day = 12
        if day <= 1: max_hires_by_day = HIRE_D0
        elif day <= 3: max_hires_by_day = 6
        elif day <= 5: max_hires_by_day = 8
        elif day <= 7: max_hires_by_day = 9
        elif day <= 9: max_hires_by_day = 10
        elif day <= 11: max_hires_by_day = 11
        if genome and 'hire_delta' in genome:
            max_hires_by_day = min(12, max(2, max_hires_by_day + genome['hire_delta']))

        wheat_seed_cost = 10
        mandatory_daily_seed_cost = max(0, mouths) * wheat_seed_cost
        hires = 0
        for h in range(1, max_hires_by_day + 1):
            daily_burn = _daily_hire_cost(h) + mandatory_daily_seed_cost
            if money >= (daily_burn * 2) + 300:
                hires = h
            else:
                break
        if hires < min(4, max_hires_by_day) and money >= 50:
            hires = min(4, max_hires_by_day)
        # The environment dismisses every hand at midnight, so the hire count is
        # re-planned each day. It is kept monotonic before day 28: a temporary
        # dip in cash never shrinks the workforce.
        prev = getattr(self, "prev_hires", 0)
        if day < 28:
            hires = max(hires, prev)
        self.prev_hires = hires

        # ── Wheat feed reserve ──
        # m5 recomputes the reserve every turn from the live shed state; this
        # slot is kept for interface compatibility and left at zero.
        buy_wheat = 0

        # ── Planting ──
        total_tiles = (unlocked * 25) - 4
        if genome:
            melon_total = max(2, min(24, MELON_TOTAL + genome.get('melon_delta', 0)))
            straw_rate = max(0, min(12, STRAW_RATE + genome.get('straw_delta', 0)))
        else:
            melon_total = MELON_TOTAL
            straw_rate = STRAW_RATE
        # Reserve tiles only for the current herd plus a small margin; crops get
        # the rest. From day 20 the herd is complete, the reserve drops to zero
        # and wheat takes every free tile.
        if day >= 20:
            reserved_for_animals = 0
        else:
            reserved_for_animals = min(14, total_cows + total_sheep + 3)
        plantable = max(0, total_tiles - reserved_for_animals - num_animals - num_plants)
        # Cap the field at CAP_PLANTS plants, roughly what the crew can water
        # each day. Planting beyond that leaves distant tiles unwatered, and
        # they turn to weeds.
        plantable = min(plantable, max(0, CAP_PLANTS - num_plants))
        # Genome lever for field density (off by default).
        if genome and 'plantable_delta' in genome:
            plantable = max(0, plantable + genome['plantable_delta'])

        plant = {}
        if plantable > 0:
            if day <= 1:
                # Opening: wheat yields within two days, and the early sales
                # pay for the herd and the field. The first 5 melons go in now;
                # the next batch follows on days 5-7.
                melon_goal = max(0, 5 - num_melon_planted)
                wheat_goal = max(0, 18 - num_wheat_planted)
                melon_take = min(plantable, melon_goal)
                wheat_take = min(plantable - melon_take, wheat_goal)
                if melon_take > 0:
                    plant["MELON"] = melon_take
                if wheat_take > 0:
                    plant["WHEAT"] = wheat_take
            elif day <= 9:
                # Strawberries (the recurring crop) plus wheat for feed.
                # Keep max(12, herd size + 6) wheat plants, so that there is a
                # surplus to sell each cycle; it helps cover the cash gap of
                # days 8-14.
                wheat_target_total = max(12, mouths + 6)
                wheat_need = max(0, min(plantable - 3, wheat_target_total - num_wheat_planted))
                straw_need = max(0, plantable - wheat_need)
                # Carrots: quick two-day cash when a Pet Cafe has been drawn.
                # Taken from the wheat share if there is one, otherwise from
                # the strawberries.
                if pet_cafes >= 1 and day >= 8:
                    carrot_take = min(wheat_need if wheat_need > 0 else straw_need, 6)
                    if wheat_need > 0:
                        wheat_need -= carrot_take
                    else:
                        straw_need -= carrot_take
                    if carrot_take > 0:
                        plant["CARROT"] = carrot_take
                if straw_need > 0:
                    plant["STRAWBERRY"] = straw_need
                if wheat_need > 0:
                    plant["WHEAT"] = wheat_need
                # Second melon batch (days 5-7) for mid-game cash.
                if 5 <= day <= 7 and num_melon_planted < melon_total:
                    melon_extra = min(plantable, melon_total - num_melon_planted, 4)
                    if melon_extra > 0:
                        plant["MELON"] = melon_extra
                # Third melon batch (days 9-14), at most 2 per day and 20 in
                # total. Sold 2-3 a day into town demand, melons hold a price
                # of roughly 230 (estimated at 8-11k extra per game).
                if 9 <= day <= 14 and num_melon_planted < melon_total:
                    melon_extra = min(plantable, 20 - num_melon_planted, 2)
                    if melon_extra > 0:
                        plant["MELON"] = melon_extra
            elif day <= 25:
                # Wheat-dominant phase that sells into town demand, plus
                # strawberries while they still pay (plants from days 13-19
                # yield once or twice, still worth 2-3 times as much per tile
                # as wheat).
                if day <= 12:
                    # Days 10-12: strawberries planted now still reach a
                    # second production, so plant at least 8 per day.
                    straw_take = min(plantable, max(int(straw_rate), 8))
                elif day <= 16:
                    # Days 13-16: back to STRAW_RATE. From day 17 on, no more
                    # strawberries (10 days to first yield, so too little of
                    # the season is left); wheat takes the tiles instead.
                    straw_take = min(plantable, int(straw_rate))
                else:
                    straw_take = 0
                plant["STRAWBERRY"] = straw_take
                wheat_take = plantable - straw_take
                if pet_cafes >= 1 and 8 <= day <= 20:
                    carrot_take = min(wheat_take, 4)
                    wheat_take -= carrot_take
                    if carrot_take > 0:
                        plant["CARROT"] = carrot_take
                plant["WHEAT"] = wheat_take
            else:
                plant["WHEAT"] = plantable

        plant = {k: v for k, v in plant.items() if v > 0}

        decisions = {
            "plant": plant,
            "buy_animal": buy_animal,
            "buy_wheat": buy_wheat,
            "hires": hires,
            "buy_land": buy_land
        }
        self.prev_solution = decisions
        return decisions

def get_planner():
    return RulePlanner()

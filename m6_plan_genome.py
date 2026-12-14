# Plan genome (m6): an optional set of condition-action rules that m3, m4 and
# m5 consult. The first rule whose conditions match returns its actions, which
# are applied as deltas on top of the default values. Fields a rule leaves out
# fall through to the existing logic, so an empty genome is the hand-written
# strategy.
#
# GLOBAL_GENOME is None in this repository, so consult() always returns {} and
# the genome has no effect. During development it was set by an evolutionary
# search before each game; that search code is not included here.
#
# Rule format:
#   {'cond': {'day_lo': 0, 'day_hi': 9, 'milk_min': 2, 'yarn_min': None,
#             'money_min': None, 'enemy_sheep_min': None, 'enemy_cows_min': None,
#             'enemy_plants_min': None},
#    'act':  {'hire_delta': 5, 'cow_delta': 0, 'sheep_delta': 11, ...}}

GLOBAL_GENOME = None  # set by an external search before each game; None = off
LAST_FIRED = -1       # index of the rule that matched last (for credit assignment)

COND_FIELDS = ('day_lo', 'day_hi', 'milk_min', 'yarn_min', 'money_min',
               'enemy_sheep_min', 'enemy_cows_min', 'enemy_plants_min')
# Actions are deltas, so the built-in safety rules survive a bad rule; 'land'
# is an absolute 0/1 flag.
ACT_FIELDS = ('hire_delta', 'cow_delta', 'sheep_delta', 'goose_delta',
              'melon_delta', 'straw_delta', 'plantable_delta', 'land',
              'water_tier_delta', 'plant_tier_delta', 'build_tier_delta',
              'harvest_tier_delta', 'care_tier_delta',
              'pace_delta', 'wool_hold_delta', 'wheat_reserve_delta')

def matches(cond, day, milk, yarn, money, enemy):
    if cond.get('day_lo') is not None and day < cond['day_lo']:
        return False
    if cond.get('day_hi') is not None and day > cond['day_hi']:
        return False
    if cond.get('milk_min') is not None and milk < cond['milk_min']:
        return False
    if cond.get('yarn_min') is not None and yarn < cond['yarn_min']:
        return False
    if cond.get('money_min') is not None and money < cond['money_min']:
        return False
    if enemy is not None:
        if cond.get('enemy_sheep_min') is not None and enemy.get('sheep', 0) < cond['enemy_sheep_min']:
            return False
        if cond.get('enemy_cows_min') is not None and enemy.get('cows', 0) < cond['enemy_cows_min']:
            return False
        if cond.get('enemy_plants_min') is not None and enemy.get('plants', 0) < cond['enemy_plants_min']:
            return False
    return True

def consult(day, milk, yarn, money, enemy=None):
    global LAST_FIRED
    g = GLOBAL_GENOME
    if not g:
        LAST_FIRED = -1
        return {}
    for i, rule in enumerate(g['rules']):
        if matches(rule.get('cond', {}), day, milk, yarn, money, enemy):
            LAST_FIRED = i
            return rule.get('act', {})
    LAST_FIRED = -1
    return {}

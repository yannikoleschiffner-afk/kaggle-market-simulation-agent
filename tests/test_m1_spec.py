from constants import MARKET_I0, get_tile
from m2_shadow_market import get_marginal_price

def test_get_tile():
    farm = {
        "tiles": [
            [None, None],
            [{"kind": "PLANT"}, None]
        ]
    }
    # tiles are indexed [y][x]: x=0, y=1
    tile = get_tile(farm, 0, 1)
    assert tile is not None
    assert tile["kind"] == "PLANT"

def test_price_checkpoints():
    """Hand-computed points on the price curves.

    price(I0 - T) = base * (1 + below_target), since f(T)/f(T) = 1;
    price(I0) = base; price(I0 + T) = base * (1 - above_target), floored at 1.
    """
    # Wheat: base 25, below_target 0.8 -> 25 + 20 = 45
    assert get_marginal_price("WHEAT", MARKET_I0 - 400) == 45
    assert get_marginal_price("WHEAT", MARKET_I0) == 25

    # Carrot: base 35, below_target 1.0, hinge with u = 1 -> 35 + 35 = 70
    assert get_marginal_price("CARROT", MARKET_I0 - 450) == 70

    # Strawberry: base 120, above_target 1.6 -> 120 - 192 < 0 -> floor of 1
    assert get_marginal_price("STRAWBERRY", MARKET_I0 + 100) == 1

    # Melon: base 250, above_target 3.6 -> 250 - 900 < 0 -> floor of 1
    assert get_marginal_price("MELON", MARKET_I0 + 300) == 1

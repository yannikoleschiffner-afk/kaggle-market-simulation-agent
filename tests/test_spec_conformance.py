"""The agent's copy of the game rules must match the official environment.

constants.py copies the crop, animal, shop and market tables from
kaggle_environments, and m2's get_marginal_price re-implements the published
price formula. If a new release of the environment changes either, these
tests fail.
"""
import pytest

kgr = pytest.importorskip("kaggle_environments.envs.kaggriculture.kaggriculture")

from constants import ANIMALS, CROPS, MARKET_I0, MARKET_PARAMS, SHOPS, ALL_RESOURCES
from m2_shadow_market import get_marginal_price


def test_tables_match_environment():
    assert CROPS == kgr.CROPS
    assert ANIMALS == kgr.ANIMALS
    assert SHOPS == kgr.SHOPS
    assert MARKET_PARAMS == kgr.MARKET_PARAMS
    assert MARKET_I0 == kgr.MARKET_I0
    assert ALL_RESOURCES == kgr.PRODUCTS


@pytest.mark.parametrize("item", sorted(MARKET_PARAMS))
def test_marginal_price_matches_environment(item):
    for inventory in range(MARKET_I0 - 2000, MARKET_I0 + 2001):
        assert get_marginal_price(item, inventory) == kgr.market_price(item, inventory), (item, inventory)

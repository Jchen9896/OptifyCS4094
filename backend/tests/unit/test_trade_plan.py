from decimal import Decimal

from app.services.trade_plan import PlannedLeg, plan_trade_legs, whole_shares

PRICES = {"AAA": 10.0, "BBB": 10.0, "CCC": 10.0}


def _plan(*, current, target, holdings=None, prices=None, run_prices=None, capital=1000.0):
    params = {
        "tickers": list(current),
        "current_weights": list(current.values()),
        "initial_capital": capital,
        "reference_prices": run_prices,
    }
    return plan_trade_legs(
        params=params,
        result={"weights": target, "initial_capital": capital},
        holdings=holdings or {},
        setup_prices=PRICES if prices is None else prices,
    )


def test_plans_buys_and_sells_from_weight_changes():
    plan = _plan(
        current={"AAA": 0.1, "BBB": 0.5, "CCC": 0.4},
        target={"AAA": 0.6, "BBB": 0.3, "CCC": 0.1},
    )
    assert plan == {
        "AAA": PlannedLeg("AAA", "buy", 50),
        "BBB": PlannedLeg("BBB", "sell", 20),
        "CCC": PlannedLeg("CCC", "sell", 30),
    }


def test_leaves_out_symbols_that_do_not_change():
    plan = _plan(current={"AAA": 0.5, "BBB": 0.5}, target={"AAA": 0.5, "BBB": 0.5})
    assert plan == {}


def test_stored_holdings_replace_the_weight_based_current_quantity():
    plan = _plan(
        current={"AAA": 0.5, "BBB": 0.5},
        target={"AAA": 0.5, "BBB": 0.5},
        holdings={"AAA": Decimal("40")},
    )
    assert plan == {"AAA": PlannedLeg("AAA", "buy", 10)}


def test_fractional_stored_holdings_round_to_whole_shares():
    plan = _plan(
        current={"AAA": 0.5, "BBB": 0.5},
        target={"AAA": 0.5, "BBB": 0.5},
        holdings={"AAA": Decimal("49.6")},
    )
    assert plan == {}


def test_run_reference_prices_override_saved_setup_prices():
    plan = _plan(
        current={"AAA": 0.0, "BBB": 1.0},
        target={"AAA": 0.5, "BBB": 0.5},
        run_prices={"AAA": 20.0},
    )
    assert plan["AAA"] == PlannedLeg("AAA", "buy", 25)


def test_symbol_with_no_price_is_never_planned():
    plan = _plan(
        current={"AAA": 0.5, "ZZZ": 0.5},
        target={"AAA": 0.5, "ZZZ": 0.5},
        holdings={"ZZZ": Decimal("100")},
    )
    assert "ZZZ" not in plan


def test_symbol_only_in_the_target_is_a_buy():
    plan = _plan(current={"AAA": 1.0, "BBB": 0.0}, target={"AAA": 0.5, "BBB": 0.5})
    assert plan["BBB"] == PlannedLeg("BBB", "buy", 50)
    assert plan["AAA"] == PlannedLeg("AAA", "sell", 50)


def test_zero_capital_plans_nothing():
    assert _plan(current={"AAA": 1.0}, target={"AAA": 0.0}, capital=0.0) == {}


def test_whole_shares_rounds_half_up_and_never_goes_negative():
    assert [whole_shares(value) for value in (2.5, 2.4, 0.49, -3.0, float("nan"))] == [3, 2, 0, 0, 0]

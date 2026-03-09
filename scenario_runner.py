from __future__ import annotations

from dataclasses import dataclass

from simulation import SimulationAssumptions, SimulationResult, simulate_portfolio
from tax_rules import (
    TaxEnvironment,
    gmbh_equity_fund_profile,
    gmbh_stock_profile,
    private_equity_fund_profile,
    private_stock_profile,
    tax_free_profile,
)


@dataclass(frozen=True)
class ScenarioBundle:
    label: str
    result: SimulationResult


def build_results(
    assumptions: SimulationAssumptions,
    env: TaxEnvironment,
    *,
    stock_dividend_holding_fraction: float = 0.0,
) -> list[ScenarioBundle]:
    profiles = [
        tax_free_profile(),
        private_stock_profile(env),
        private_equity_fund_profile(env),
        gmbh_stock_profile(
            env,
            distribute_at_end=False,
            holding_fraction_for_dividends=stock_dividend_holding_fraction,
        ),
        gmbh_stock_profile(
            env,
            distribute_at_end=True,
            holding_fraction_for_dividends=stock_dividend_holding_fraction,
        ),
        gmbh_equity_fund_profile(env, distribute_at_end=False),
        gmbh_equity_fund_profile(env, distribute_at_end=True),
    ]

    return [
        ScenarioBundle(label=profile.name, result=simulate_portfolio(assumptions, profile))
        for profile in profiles
    ]

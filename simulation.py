from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from tax_rules import ScenarioTaxProfile


@dataclass(frozen=True)
class SimulationAssumptions:
    initial_capital: float
    years: int
    annual_price_return: float
    annual_dividend_yield: float
    annual_turnover_ratio: float = 0.0


@dataclass(frozen=True)
class YearRow:
    year: int
    opening_value: float
    tax_basis_start: float
    gross_dividends: float
    dividend_tax: float
    net_dividends_reinvested: float
    gross_price_gain: float
    turnover_value: float
    realized_price_gain: float
    tax_on_realized_gains: float
    closing_value_before_terminal_sale: float
    tax_basis_end: float


@dataclass(frozen=True)
class SimulationResult:
    scenario_name: str
    assumptions: SimulationAssumptions
    tax_profile: ScenarioTaxProfile
    yearly_rows: list[YearRow]
    terminal_gain_before_tax: float
    terminal_gain_tax: float
    value_after_entity_level_taxes: float
    exit_distribution_tax: float
    final_value_for_investor: float
    effective_cagr: float
    cumulative_dividend_tax: float
    cumulative_realized_gain_tax: float
    cumulative_total_tax: float


def calculate_effective_cagr(initial_capital: float, final_value: float, years: int) -> float:
    if years <= 0 or initial_capital <= 0.0 or final_value <= 0.0:
        return 0.0
    return (final_value / initial_capital) ** (1.0 / years) - 1.0


def simulate_portfolio(
    assumptions: SimulationAssumptions,
    tax_profile: ScenarioTaxProfile,
) -> SimulationResult:
    value = assumptions.initial_capital
    tax_basis = assumptions.initial_capital
    rows: list[YearRow] = []
    cumulative_dividend_tax = 0.0
    cumulative_realized_gain_tax = 0.0

    for year in range(1, assumptions.years + 1):
        opening_value = value
        basis_start = tax_basis

        gross_dividends = opening_value * assumptions.annual_dividend_yield
        dividend_tax = gross_dividends * tax_profile.dividend_tax_rate
        net_dividends = gross_dividends - dividend_tax

        gross_price_gain = opening_value * assumptions.annual_price_return
        value_before_turnover = opening_value + net_dividends + gross_price_gain
        basis_before_turnover = basis_start + net_dividends

        turnover_ratio = assumptions.annual_turnover_ratio
        turnover_value = value_before_turnover * turnover_ratio
        allocated_basis = basis_before_turnover * turnover_ratio
        realized_price_gain = turnover_value - allocated_basis
        taxable_realized_gain = max(0.0, realized_price_gain)
        tax_on_realized_gains = taxable_realized_gain * tax_profile.realized_gain_tax_rate

        value = value_before_turnover - tax_on_realized_gains
        tax_basis = basis_before_turnover - allocated_basis + (turnover_value - tax_on_realized_gains)

        cumulative_dividend_tax += dividend_tax
        cumulative_realized_gain_tax += tax_on_realized_gains

        rows.append(
            YearRow(
                year=year,
                opening_value=opening_value,
                tax_basis_start=basis_start,
                gross_dividends=gross_dividends,
                dividend_tax=dividend_tax,
                net_dividends_reinvested=net_dividends,
                gross_price_gain=gross_price_gain,
                turnover_value=turnover_value,
                realized_price_gain=realized_price_gain,
                tax_on_realized_gains=tax_on_realized_gains,
                closing_value_before_terminal_sale=value,
                tax_basis_end=tax_basis,
            )
        )

    terminal_gain_before_tax = max(0.0, value - tax_basis)
    terminal_gain_tax = terminal_gain_before_tax * tax_profile.terminal_gain_tax_rate
    value_after_entity_level_taxes = value - terminal_gain_tax
    exit_distribution_tax = value_after_entity_level_taxes * tax_profile.exit_distribution_tax_rate
    final_value_for_investor = value_after_entity_level_taxes - exit_distribution_tax
    effective_cagr = calculate_effective_cagr(
        assumptions.initial_capital,
        final_value_for_investor,
        assumptions.years,
    )
    cumulative_total_tax = (
        cumulative_dividend_tax
        + cumulative_realized_gain_tax
        + terminal_gain_tax
        + exit_distribution_tax
    )

    return SimulationResult(
        scenario_name=tax_profile.name,
        assumptions=assumptions,
        tax_profile=tax_profile,
        yearly_rows=rows,
        terminal_gain_before_tax=terminal_gain_before_tax,
        terminal_gain_tax=terminal_gain_tax,
        value_after_entity_level_taxes=value_after_entity_level_taxes,
        exit_distribution_tax=exit_distribution_tax,
        final_value_for_investor=final_value_for_investor,
        effective_cagr=effective_cagr,
        cumulative_dividend_tax=cumulative_dividend_tax,
        cumulative_realized_gain_tax=cumulative_realized_gain_tax,
        cumulative_total_tax=cumulative_total_tax,
    )


def write_yearly_csv(result: SimulationResult, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(asdict(result.yearly_rows[0]).keys()))
        writer.writeheader()
        for row in result.yearly_rows:
            writer.writerow(asdict(row))


def write_summary_csv(results: Iterable[SimulationResult], path: Path) -> None:
    rows = []
    for result in results:
        rows.append(
            {
                'scenario_name': result.scenario_name,
                'initial_capital': result.assumptions.initial_capital,
                'years': result.assumptions.years,
                'annual_price_return': result.assumptions.annual_price_return,
                'annual_dividend_yield': result.assumptions.annual_dividend_yield,
                'annual_turnover_ratio': result.assumptions.annual_turnover_ratio,
                'dividend_tax_rate': result.tax_profile.dividend_tax_rate,
                'realized_gain_tax_rate': result.tax_profile.realized_gain_tax_rate,
                'terminal_gain_tax_rate': result.tax_profile.terminal_gain_tax_rate,
                'exit_distribution_tax_rate': result.tax_profile.exit_distribution_tax_rate,
                'terminal_gain_before_tax': result.terminal_gain_before_tax,
                'terminal_gain_tax': result.terminal_gain_tax,
                'value_after_entity_level_taxes': result.value_after_entity_level_taxes,
                'exit_distribution_tax': result.exit_distribution_tax,
                'final_value_for_investor': result.final_value_for_investor,
                'effective_cagr': result.effective_cagr,
                'cumulative_dividend_tax': result.cumulative_dividend_tax,
                'cumulative_realized_gain_tax': result.cumulative_realized_gain_tax,
                'cumulative_total_tax': result.cumulative_total_tax,
                'notes': result.tax_profile.notes,
            }
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

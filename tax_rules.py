from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TaxEnvironment:
    private_capital_income_tax_rate: float = 0.25
    solidarity_surcharge_rate: float = 0.055
    church_tax_rate: float = 0.0
    private_equity_fund_partial_exemption: float = 0.30

    corporate_income_tax_rate: float = 0.15
    trade_tax_assessment_rate: float = 0.035
    trade_tax_multiplier: float = 4.0
    corporate_equity_fund_partial_exemption: float = 0.80
    corporate_share_sale_exemption: float = 0.95

    corporate_dividend_kst_exemption_min_holding: float = 0.10
    corporate_dividend_trade_tax_exemption_min_holding: float = 0.15

    def solidarity_on_private_capital_tax_rate(self) -> float:
        return self.private_capital_income_tax_rate * self.solidarity_surcharge_rate

    def private_total_capital_tax_rate(self) -> float:
        return (
            self.private_capital_income_tax_rate
            + self.solidarity_on_private_capital_tax_rate()
            + self.church_tax_rate
        )

    def solidarity_on_corporate_income_tax_rate(self) -> float:
        return self.corporate_income_tax_rate * self.solidarity_surcharge_rate

    def trade_tax_rate(self) -> float:
        return self.trade_tax_assessment_rate * self.trade_tax_multiplier

    def trade_tax_multiplier_percent(self) -> float:
        return self.trade_tax_multiplier * 100.0

    def corporate_total_tax_rate(self) -> float:
        return (
            self.corporate_income_tax_rate
            + self.solidarity_on_corporate_income_tax_rate()
            + self.trade_tax_rate()
        )

    def private_equity_fund_effective_tax_rate(self) -> float:
        return self.private_total_capital_tax_rate() * (1.0 - self.private_equity_fund_partial_exemption)

    def corporate_equity_fund_effective_tax_rate(self) -> float:
        taxable_fraction_for_kst = 1.0 - self.corporate_equity_fund_partial_exemption
        taxable_fraction_for_trade_tax = 1.0 - (self.corporate_equity_fund_partial_exemption / 2.0)
        return (
            (self.corporate_income_tax_rate + self.solidarity_on_corporate_income_tax_rate()) * taxable_fraction_for_kst
            + self.trade_tax_rate() * taxable_fraction_for_trade_tax
        )

    def corporate_share_sale_effective_tax_rate(self) -> float:
        taxable_fraction = 1.0 - self.corporate_share_sale_exemption
        return self.corporate_total_tax_rate() * taxable_fraction

    def corporate_dividend_effective_tax_rate(self, holding_fraction: float) -> float:
        total_kst = self.corporate_income_tax_rate + self.solidarity_on_corporate_income_tax_rate()
        total_with_trade_tax = self.corporate_total_tax_rate()

        if holding_fraction >= self.corporate_dividend_trade_tax_exemption_min_holding:
            return total_kst * 0.05
        if holding_fraction >= self.corporate_dividend_kst_exemption_min_holding:
            return (total_kst * 0.05) + self.trade_tax_rate()
        return total_with_trade_tax


@dataclass(frozen=True)
class ScenarioTaxProfile:
    name: str
    dividend_tax_rate: float
    realized_gain_tax_rate: float
    terminal_gain_tax_rate: float
    exit_distribution_tax_rate: float = 0.0
    notes: str = ''


def tax_free_profile() -> ScenarioTaxProfile:
    return ScenarioTaxProfile(
        name='Vergleich: keine Steuern',
        dividend_tax_rate=0.0,
        realized_gain_tax_rate=0.0,
        terminal_gain_tax_rate=0.0,
        exit_distribution_tax_rate=0.0,
        notes='Reiner Referenzfall ohne Dividendensteuer, Gewinnsteuer oder Endausschuettungsteuer.',
    )


def private_stock_profile(env: TaxEnvironment) -> ScenarioTaxProfile:
    rate = env.private_total_capital_tax_rate()
    return ScenarioTaxProfile(
        name='Privat: Direktaktien',
        dividend_tax_rate=rate,
        realized_gain_tax_rate=rate,
        terminal_gain_tax_rate=rate,
        notes='Standard-Abgeltungsteuer ohne Kirchensteuer und ohne Sparer-Pauschbetrag.',
    )


def private_equity_fund_profile(env: TaxEnvironment) -> ScenarioTaxProfile:
    rate = env.private_equity_fund_effective_tax_rate()
    return ScenarioTaxProfile(
        name='Privat: Aktien-ETF',
        dividend_tax_rate=rate,
        realized_gain_tax_rate=rate,
        terminal_gain_tax_rate=rate,
        notes='Aktienfonds mit 30% Teilfreistellung; Vorabpauschale wird hier nicht separat modelliert.',
    )


def gmbh_stock_profile(
    env: TaxEnvironment,
    *,
    distribute_at_end: bool,
    holding_fraction_for_dividends: float = 0.0,
) -> ScenarioTaxProfile:
    return ScenarioTaxProfile(
        name=(
            'GmbH: Direktaktien mit Endausschuettung'
            if distribute_at_end
            else 'GmbH: Direktaktien ohne Ausschuettung'
        ),
        dividend_tax_rate=env.corporate_dividend_effective_tax_rate(holding_fraction_for_dividends),
        realized_gain_tax_rate=env.corporate_share_sale_effective_tax_rate(),
        terminal_gain_tax_rate=env.corporate_share_sale_effective_tax_rate(),
        exit_distribution_tax_rate=env.private_total_capital_tax_rate() if distribute_at_end else 0.0,
        notes=(
            'Default: Streubesitzdividenden unter 10% Beteiligung voll steuerpflichtig; '
            'eine Privat-Ausschuettung wird nur am Ende der Haltedauer belastet; '
            'Verkaufsgewinne aus Aktien wegen 95%-Freistellung nur gering belastet.'
        ),
    )


def gmbh_equity_fund_profile(
    env: TaxEnvironment,
    *,
    distribute_at_end: bool,
) -> ScenarioTaxProfile:
    rate = env.corporate_equity_fund_effective_tax_rate()
    return ScenarioTaxProfile(
        name=(
            'GmbH: Aktien-ETF mit Endausschuettung'
            if distribute_at_end
            else 'GmbH: Aktien-ETF ohne Ausschuettung'
        ),
        dividend_tax_rate=rate,
        realized_gain_tax_rate=rate,
        terminal_gain_tax_rate=rate,
        exit_distribution_tax_rate=env.private_total_capital_tax_rate() if distribute_at_end else 0.0,
        notes='Aktienfonds mit 80% Teilfreistellung auf Ebene der GmbH; eine Privat-Ausschuettung wird nur am Ende der Haltedauer belastet.',
    )


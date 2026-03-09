from __future__ import annotations

import argparse
from pathlib import Path

from scenario_runner import build_results
from simulation import SimulationAssumptions, write_summary_csv, write_yearly_csv
from tax_rules import TaxEnvironment


OUTPUT_DIR = Path(__file__).resolve().parent / 'output'


def euro(value: float) -> str:
    return f'{value:,.2f} EUR'.replace(',', 'X').replace('.', ',').replace('X', '.')


def pct(value: float) -> str:
    return f'{value * 100:.2f}%'.replace('.', ',')


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Steuersimulation Privat vs. GmbH')
    parser.add_argument('--hebesatz', type=float, default=479.0, help='Gewerbesteuer-Hebesatz in Prozent, z.B. 479 fuer Essen.')
    parser.add_argument('--aktien-dividenden-beteiligung', type=float, default=0.0, help='Beteiligungsquote fuer GmbH-Direktaktien-Dividenden, z.B. 0.10 fuer 10 Prozent.')
    return parser.parse_args()


def write_markdown_report(results: list[tuple[str, object]], env: TaxEnvironment, stock_dividend_holding_fraction: float) -> Path:
    path = OUTPUT_DIR / 'example_report.md'
    lines = [
        '# GmbH vs. Privat: Steuersimulation',
        '',
        'Annahmen in den Beispielrechnungen:',
        '',
        '- Startkapital: 100.000 EUR',
        '- Laufzeit: 20 Jahre',
        '- Kursrendite: 5,0% p.a.',
        '- Dividendenrendite: 2,0% p.a.',
        '- Keine Kirchensteuer',
        '- Kein Sparer-Pauschbetrag',
        f'- Gewerbesteuer-Hebesatz: {env.trade_tax_multiplier_percent():.0f}% (effektiv {pct(env.trade_tax_rate())})',
        f'- Koerperschaft + Soli + GewSt gesamt in der GmbH: {pct(env.corporate_total_tax_rate())}',
        f'- Beteiligungsquote fuer GmbH-Direktaktien-Dividenden: {pct(stock_dividend_holding_fraction)}',
        '- Aktien-ETF: als Aktienfonds mit Teilfreistellung modelliert; Vorabpauschale wird nicht separat simuliert',
        '',
    ]

    for label in ('buy_and_hold', 'active_trading'):
        friendly = 'Buy and hold' if label == 'buy_and_hold' else 'Aktiver Handel (100% Portfolio-Umschlag p.a.)'
        lines.append(f'## {friendly}')
        lines.append('')
        lines.append('| Szenario | Endwert Investor | CAGR p.a. | Gesamtsteuer | Div.-Steuersatz | Gewinn-Steuersatz | Exit-Steuer |')
        lines.append('| --- | ---: | ---: | ---: | ---: | ---: | ---: |')
        for current_label, result in results:
            if current_label != label:
                continue
            lines.append(
                '| '
                + result.scenario_name
                + ' | '
                + euro(result.final_value_for_investor)
                + ' | '
                + pct(result.effective_cagr)
                + ' | '
                + euro(result.cumulative_total_tax)
                + ' | '
                + pct(result.tax_profile.dividend_tax_rate)
                + ' | '
                + pct(result.tax_profile.terminal_gain_tax_rate)
                + ' | '
                + pct(result.tax_profile.exit_distribution_tax_rate)
                + ' |'
            )
        lines.append('')

    path.write_text('\n'.join(lines), encoding='utf-8')
    return path


def main() -> None:
    args = parse_args()
    env = TaxEnvironment(trade_tax_multiplier=args.hebesatz / 100.0)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    example_sets = [
        (
            'buy_and_hold',
            SimulationAssumptions(
                initial_capital=100_000.0,
                years=20,
                annual_price_return=0.05,
                annual_dividend_yield=0.02,
                annual_turnover_ratio=0.0,
            ),
        ),
        (
            'active_trading',
            SimulationAssumptions(
                initial_capital=100_000.0,
                years=20,
                annual_price_return=0.05,
                annual_dividend_yield=0.02,
                annual_turnover_ratio=1.0,
            ),
        ),
    ]
    results = []
    for scenario_label, assumptions in example_sets:
        for bundle in build_results(
            assumptions,
            env,
            stock_dividend_holding_fraction=args.aktien_dividenden_beteiligung,
        ):
            results.append((scenario_label, bundle.result))

    summary_results = [result for _, result in results]
    write_summary_csv(summary_results, OUTPUT_DIR / 'summary.csv')

    for label, result in results:
        file_name = (
            f'{label}_'
            + result.scenario_name.lower()
            .replace(':', '')
            .replace(' ', '_')
            .replace('.', '')
            .replace('-', '_')
        )
        write_yearly_csv(result, OUTPUT_DIR / f'{file_name}.csv')

    report_path = write_markdown_report(results, env, args.aktien_dividenden_beteiligung)

    print('Beispielsimulationen geschrieben nach:')
    print(f'- {OUTPUT_DIR}')
    print(f'- {report_path}')
    print('')
    print(f'Verwendeter Hebesatz: {env.trade_tax_multiplier_percent():.0f}%')
    print(f'Effektiver Gewerbesteuersatz: {pct(env.trade_tax_rate())}')
    print(f'Gesamtsteuer GmbH (KSt + Soli + GewSt): {pct(env.corporate_total_tax_rate())}')
    print(f'Beteiligungsquote fuer GmbH-Aktiendividenden: {pct(args.aktien_dividenden_beteiligung)}')
    print('')
    print('Kurzuebersicht:')
    for label, result in results:
        print(
            f'[{label}] {result.scenario_name}: '
            f'Endwert {euro(result.final_value_for_investor)}, '
            f'CAGR {pct(result.effective_cagr)}, '
            f'Gesamtsteuer {euro(result.cumulative_total_tax)}'
        )


if __name__ == '__main__':
    main()

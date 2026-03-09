from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import asdict, dataclass
import re

import altair as alt
import pandas as pd
import streamlit as st

from scenario_runner import ScenarioBundle, build_results
from simulation import SimulationAssumptions, SimulationResult
from tax_rules import TaxEnvironment


CASE_ORDER = ("buy_and_hold", "selected_turnover")
CASE_LABELS = {
    "buy_and_hold": "Buy and hold",
    "selected_turnover": "Portfolio-Umschlag",
}
CHART_COLORS = {
    "Vergleich: keine Steuern": "#111111",
    "Privat: Direktaktien": "#1f77b4",
    "Privat: Aktien-ETF": "#2ca02c",
    "GmbH: Direktaktien ohne Ausschuettung": "#d62728",
    "GmbH: Direktaktien mit Endausschuettung": "#ff7f0e",
    "GmbH: Aktien-ETF ohne Ausschuettung": "#9467bd",
    "GmbH: Aktien-ETF mit Endausschuettung": "#8c564b",
}
METRIC_SCENARIOS = {
    "Keine Steuer": "Vergleich: keine Steuern",
    "Privat Aktien": "Privat: Direktaktien",
    "Privat ETF": "Privat: Aktien-ETF",
    "GmbH Aktien": "GmbH: Direktaktien ohne Ausschuettung",
    "GmbH ETF": "GmbH: Aktien-ETF ohne Ausschuettung",
}
DEFAULT_INPUTS = {
    "initial_capital": 100000.0,
    "years": 20,
    "price_return_pct": 5.0,
    "dividend_yield_pct": 2.0,
    "turnover_pct": 25.0,
    "hebesatz_pct": 479.0,
    "holding_fraction_pct": 0.0,
    "church_tax": False,
}
SUMMARY_COLUMNS = [
    "Szenario",
    "Endwert Investor",
    "CAGR p.a. %",
    "Steuerdrag",
    "Laufende Steuer",
    "Schlusssteuer",
    "Gesamtsteuer",
]
DETAIL_COLUMNS = [
    "Jahr",
    "Anfangswert",
    "Steuerbasis Start",
    "Brutto-Dividenden",
    "Dividendensteuer",
    "Netto-Dividenden reinvestiert",
    "Brutto-Kursgewinn",
    "Umschlag",
    "Real. Kursgewinn",
    "Steuer auf real. Gewinne",
    "Endwert vor Schlussverkauf",
    "Steuerbasis Ende",
]


@dataclass(frozen=True)
class CaseView:
    key: str
    label: str
    assumptions: SimulationAssumptions
    bundles: list[ScenarioBundle]
    results_by_name: dict[str, SimulationResult]
    summary_df: pd.DataFrame
    chart_df: pd.DataFrame


def euro(value: float) -> str:
    return f"{value:,.2f} EUR".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(value: float) -> str:
    return f"{value * 100:.2f}%".replace(".", ",")


def load_css() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: linear-gradient(180deg, #f6f7f8 0%, #fbfbfc 100%);
        }
        section[data-testid="stSidebar"] {
            background: #f8fafc;
            border-right: 1px solid #e5e7eb;
        }
        .block-title {
            margin: 0.4rem 0 0.15rem 0;
            color: #111827;
            font-size: 1.15rem;
            font-weight: 650;
        }
        .block-note {
            padding: 0.85rem 1rem;
            margin: 0.25rem 0 0.9rem 0;
            border: 1px solid #e5e7eb;
            border-radius: 14px;
            background: #ffffff;
            color: #374151;
        }
        .metric-card {
            min-height: 146px;
            padding: 0.95rem 1rem;
            border: 1px solid #e5e7eb;
            border-radius: 16px;
            background: #ffffff;
            box-shadow: 0 1px 2px rgba(17, 24, 39, 0.04);
        }
        .metric-card h4 {
            margin: 0 0 0.55rem 0;
            color: #111827;
            font-size: 0.98rem;
            font-weight: 650;
        }
        .metric-card p {
            margin: 0.18rem 0;
            color: #374151;
            font-size: 0.93rem;
        }
        .status-strip {
            padding: 0.75rem 0.9rem;
            border: 1px solid #dbe1e8;
            border-radius: 14px;
            background: #ffffff;
            color: #374151;
            margin-bottom: 0.85rem;
        }
        div[data-testid="stDataFrame"] {
            border: 1px solid #e5e7eb;
            border-radius: 14px;
            overflow: hidden;
            background: #ffffff;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar() -> dict[str, float | bool]:
    if "submitted_inputs" not in st.session_state:
        st.session_state["submitted_inputs"] = dict(DEFAULT_INPUTS)

    defaults = st.session_state["submitted_inputs"]
    with st.sidebar:
        st.header("Parameter")
        with st.form("inputs"):
            initial_capital = st.number_input(
                "Startkapital EUR",
                min_value=0.0,
                value=float(defaults["initial_capital"]),
                step=1000.0,
            )
            years = st.number_input(
                "Jahre",
                min_value=1,
                max_value=100,
                value=int(defaults["years"]),
                step=1,
            )
            price_return_pct = st.number_input(
                "Kursrendite p.a. %",
                value=float(defaults["price_return_pct"]),
                step=0.1,
            )
            dividend_yield_pct = st.number_input(
                "Dividendenrendite p.a. %",
                value=float(defaults["dividend_yield_pct"]),
                step=0.1,
            )
            turnover_pct = st.number_input(
                "Portfolio-Umschlag p.a. %",
                min_value=0.0,
                max_value=100.0,
                value=float(defaults["turnover_pct"]),
                step=1.0,
            )
            hebesatz_pct = st.number_input(
                "Gewerbesteuer-Hebesatz %",
                min_value=0.0,
                value=float(defaults["hebesatz_pct"]),
                step=1.0,
            )
            holding_fraction_pct = st.number_input(
                "Beteiligungsquote GmbH-Aktiendividenden %",
                min_value=0.0,
                max_value=100.0,
                value=float(defaults["holding_fraction_pct"]),
                step=1.0,
            )
            church_tax = st.checkbox(
                "Kirchensteuer 8% auf Abgeltungsteuer",
                value=bool(defaults["church_tax"]),
            )
            submitted = st.form_submit_button("Berechnen", use_container_width=True)

        if submitted:
            st.session_state["submitted_inputs"] = {
                "initial_capital": initial_capital,
                "years": int(years),
                "price_return_pct": price_return_pct,
                "dividend_yield_pct": dividend_yield_pct,
                "turnover_pct": turnover_pct,
                "hebesatz_pct": hebesatz_pct,
                "holding_fraction_pct": holding_fraction_pct,
                "church_tax": church_tax,
            }

        active = st.session_state["submitted_inputs"]
        st.caption(
            "Oben wird immer Buy and hold gezeigt. Unten steht parallel derselbe Vergleich mit "
            "deinem gewaehlten Portfolio-Umschlag. Die Tabellen sind im Browser sortierbar."
        )
    return active


def build_assumptions_and_env(
    inputs: dict[str, float | bool],
) -> tuple[SimulationAssumptions, TaxEnvironment, float]:
    church_tax_rate = 0.08 * 0.25 if bool(inputs["church_tax"]) else 0.0
    env = TaxEnvironment(
        church_tax_rate=church_tax_rate,
        trade_tax_multiplier=float(inputs["hebesatz_pct"]) / 100.0,
    )
    assumptions = SimulationAssumptions(
        initial_capital=float(inputs["initial_capital"]),
        years=int(inputs["years"]),
        annual_price_return=float(inputs["price_return_pct"]) / 100.0,
        annual_dividend_yield=float(inputs["dividend_yield_pct"]) / 100.0,
        annual_turnover_ratio=float(inputs["turnover_pct"]) / 100.0,
    )
    holding_fraction = float(inputs["holding_fraction_pct"]) / 100.0
    return assumptions, env, holding_fraction


def make_buy_and_hold_assumptions(assumptions: SimulationAssumptions) -> SimulationAssumptions:
    return SimulationAssumptions(
        initial_capital=assumptions.initial_capital,
        years=assumptions.years,
        annual_price_return=assumptions.annual_price_return,
        annual_dividend_yield=assumptions.annual_dividend_yield,
        annual_turnover_ratio=0.0,
    )


def case_title(case_key: str, selected_turnover: float) -> str:
    if case_key == "buy_and_hold":
        return "Buy and hold (0,00% Portfolio-Umschlag p.a.)"
    return f"Gewaehlter Portfolio-Umschlag ({pct(selected_turnover)} p.a.)"


def summary_metrics(no_tax_result: SimulationResult, result: SimulationResult) -> dict[str, float]:
    running_tax = result.cumulative_dividend_tax + result.cumulative_realized_gain_tax
    closing_tax = result.terminal_gain_tax + result.exit_distribution_tax
    return {
        "drag": no_tax_result.final_value_for_investor - result.final_value_for_investor,
        "running_tax": running_tax,
        "closing_tax": closing_tax,
        "total_tax": result.cumulative_total_tax,
    }


def build_case_view(
    case_key: str,
    assumptions: SimulationAssumptions,
    env: TaxEnvironment,
    holding_fraction: float,
) -> CaseView:
    bundles = build_results(
        assumptions,
        env,
        stock_dividend_holding_fraction=holding_fraction,
    )
    results_by_name = {bundle.label: bundle.result for bundle in bundles}
    no_tax_result = results_by_name["Vergleich: keine Steuern"]
    summary_rows: list[dict[str, float | str]] = []
    chart_rows: list[dict[str, float | str]] = []

    for bundle in bundles:
        result = bundle.result
        metrics = summary_metrics(no_tax_result, result)
        summary_rows.append(
            {
                "Szenario": bundle.label,
                "Endwert Investor": result.final_value_for_investor,
                "CAGR p.a. %": result.effective_cagr * 100.0,
                "Steuerdrag": metrics["drag"],
                "Laufende Steuer": metrics["running_tax"],
                "Schlusssteuer": metrics["closing_tax"],
                "Gesamtsteuer": metrics["total_tax"],
            }
        )
        for row in result.yearly_rows:
            chart_rows.append(
                {
                    "Jahr": row.year,
                    "Szenario": bundle.label,
                    "Wert": row.closing_value_before_terminal_sale,
                }
            )

    return CaseView(
        key=case_key,
        label=case_title(case_key, assumptions.annual_turnover_ratio),
        assumptions=assumptions,
        bundles=bundles,
        results_by_name=results_by_name,
        summary_df=pd.DataFrame(summary_rows, columns=SUMMARY_COLUMNS),
        chart_df=pd.DataFrame(chart_rows),
    )


def build_case_views(
    assumptions: SimulationAssumptions,
    env: TaxEnvironment,
    holding_fraction: float,
) -> dict[str, CaseView]:
    case_assumptions = {
        "buy_and_hold": make_buy_and_hold_assumptions(assumptions),
        "selected_turnover": assumptions,
    }
    return {
        case_key: build_case_view(case_key, case_specific_assumptions, env, holding_fraction)
        for case_key, case_specific_assumptions in case_assumptions.items()
    }


def private_etf_result(
    assumptions: SimulationAssumptions,
    env: TaxEnvironment,
    holding_fraction: float,
) -> SimulationResult | None:
    for bundle in build_results(
        assumptions,
        env,
        stock_dividend_holding_fraction=holding_fraction,
    ):
        if bundle.label == "Privat: Aktien-ETF":
            return bundle.result
    return None


def break_even_private_etf_note(
    assumptions: SimulationAssumptions,
    env: TaxEnvironment,
    holding_fraction: float,
    buy_and_hold_result: SimulationResult,
) -> str:
    turnover_ratio = assumptions.annual_turnover_ratio
    if turnover_ratio <= 0.0:
        return "Breakeven Privat ETF ggue. Buy and hold: kein Mehrrenditebedarf bei 0% Portfolio-Umschlag."

    target_end_value = buy_and_hold_result.final_value_for_investor
    base_price_return = assumptions.annual_price_return
    low = base_price_return
    high = max(base_price_return + 0.05, 0.20)

    for _ in range(20):
        test_assumptions = SimulationAssumptions(
            initial_capital=assumptions.initial_capital,
            years=assumptions.years,
            annual_price_return=high,
            annual_dividend_yield=assumptions.annual_dividend_yield,
            annual_turnover_ratio=turnover_ratio,
        )
        high_result = private_etf_result(test_assumptions, env, holding_fraction)
        if high_result is not None and high_result.final_value_for_investor >= target_end_value:
            break
        high *= 1.5
    else:
        return "Breakeven Privat ETF ggue. Buy and hold: innerhalb der Suchgrenze nicht gefunden."

    for _ in range(80):
        mid = (low + high) / 2.0
        test_assumptions = SimulationAssumptions(
            initial_capital=assumptions.initial_capital,
            years=assumptions.years,
            annual_price_return=mid,
            annual_dividend_yield=assumptions.annual_dividend_yield,
            annual_turnover_ratio=turnover_ratio,
        )
        mid_result = private_etf_result(test_assumptions, env, holding_fraction)
        if mid_result is None:
            return ""
        if mid_result.final_value_for_investor < target_end_value:
            low = mid
        else:
            high = mid

    required_price_return = (low + high) / 2.0
    extra_return = required_price_return - base_price_return
    return (
        "Breakeven Privat ETF ggue. Buy and hold: "
        f"+{pct(extra_return).replace('%', '')} Prozentpunkte Kursrendite p.a. noetig "
        f"({pct(required_price_return)} statt {pct(base_price_return)}; ohne Transaktionskosten/Vorabpauschale)."
    )


def render_metric_cards(case_view: CaseView) -> None:
    results = case_view.results_by_name
    no_tax_result = results["Vergleich: keine Steuern"]
    columns = st.columns(len(METRIC_SCENARIOS))
    for column, (card_title, scenario_name) in zip(columns, METRIC_SCENARIOS.items()):
        result = results[scenario_name]
        metrics = summary_metrics(no_tax_result, result)
        column.markdown(
            (
                "<div class='metric-card'>"
                f"<h4>{card_title}</h4>"
                f"<p>Endwert: {euro(result.final_value_for_investor)}</p>"
                f"<p>CAGR: {pct(result.effective_cagr)}</p>"
                f"<p>Drag: {euro(metrics['drag'])}</p>"
                f"<p>Gesamtsteuer: {euro(metrics['total_tax'])}</p>"
                "</div>"
            ),
            unsafe_allow_html=True,
        )


def summary_column_config() -> dict[str, object]:
    return {
        "Szenario": st.column_config.TextColumn("Szenario", width="large"),
        "Endwert Investor": st.column_config.NumberColumn("Endwert Investor", format="%.2f EUR"),
        "CAGR p.a. %": st.column_config.NumberColumn("CAGR p.a. %", format="%.2f"),
        "Steuerdrag": st.column_config.NumberColumn("Steuerdrag", format="%.2f EUR"),
        "Laufende Steuer": st.column_config.NumberColumn("Laufende Steuer", format="%.2f EUR"),
        "Schlusssteuer": st.column_config.NumberColumn("Schlusssteuer", format="%.2f EUR"),
        "Gesamtsteuer": st.column_config.NumberColumn("Gesamtsteuer", format="%.2f EUR"),
    }


def yearly_detail_df(result: SimulationResult) -> pd.DataFrame:
    rows = []
    for row in result.yearly_rows:
        rows.append(
            {
                "Jahr": row.year,
                "Anfangswert": row.opening_value,
                "Steuerbasis Start": row.tax_basis_start,
                "Brutto-Dividenden": row.gross_dividends,
                "Dividendensteuer": row.dividend_tax,
                "Netto-Dividenden reinvestiert": row.net_dividends_reinvested,
                "Brutto-Kursgewinn": row.gross_price_gain,
                "Umschlag": row.turnover_value,
                "Real. Kursgewinn": row.realized_price_gain,
                "Steuer auf real. Gewinne": row.tax_on_realized_gains,
                "Endwert vor Schlussverkauf": row.closing_value_before_terminal_sale,
                "Steuerbasis Ende": row.tax_basis_end,
            }
        )
    return pd.DataFrame(rows, columns=DETAIL_COLUMNS)


def detail_column_config() -> dict[str, object]:
    config = {
        "Jahr": st.column_config.NumberColumn("Jahr", format="%d"),
    }
    for column in DETAIL_COLUMNS[1:]:
        config[column] = st.column_config.NumberColumn(column, format="%.2f EUR")
    return config


def make_chart(case_view: CaseView, highlighted_scenario: str) -> alt.Chart:
    color_domain = [bundle.label for bundle in case_view.bundles]
    color_range = [CHART_COLORS.get(label, "#444444") for label in color_domain]
    highlight_test = alt.datum.Szenario == highlighted_scenario

    base = alt.Chart(case_view.chart_df).encode(
        x=alt.X("Jahr:Q", title="Jahr", axis=alt.Axis(format="d", tickMinStep=1)),
        y=alt.Y("Wert:Q", title="Portfoliowert"),
        color=alt.Color(
            "Szenario:N",
            scale=alt.Scale(domain=color_domain, range=color_range),
            legend=alt.Legend(title=None, orient="bottom"),
        ),
        tooltip=[
            alt.Tooltip("Szenario:N", title="Szenario"),
            alt.Tooltip("Jahr:Q", title="Jahr", format="d"),
            alt.Tooltip("Wert:Q", title="Portfoliowert", format=",.2f"),
        ],
    )

    lines = base.mark_line().encode(
        strokeWidth=alt.condition(highlight_test, alt.value(3.6), alt.value(2.0)),
        opacity=alt.condition(highlight_test, alt.value(1.0), alt.value(0.45)),
    )

    final_points = case_view.chart_df.sort_values("Jahr").groupby("Szenario", as_index=False).tail(1)
    points = alt.Chart(final_points).mark_point(filled=True, size=70).encode(
        x="Jahr:Q",
        y="Wert:Q",
        color=alt.Color(
            "Szenario:N",
            scale=alt.Scale(domain=color_domain, range=color_range),
            legend=None,
        ),
        opacity=alt.condition(highlight_test, alt.value(1.0), alt.value(0.75)),
        tooltip=[
            alt.Tooltip("Szenario:N", title="Szenario"),
            alt.Tooltip("Jahr:Q", title="Jahr", format="d"),
            alt.Tooltip("Wert:Q", title="Portfoliowert", format=",.2f"),
        ],
    )

    return (lines + points).properties(height=360)


def sanitize_filename(value: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")


def dataframe_csv_bytes(df: pd.DataFrame) -> bytes:
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    return buffer.getvalue().encode("utf-8")


def dict_rows_to_csv_bytes(rows: list[dict[str, object]]) -> bytes:
    if not rows:
        return b""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def build_export_zip(case_views: dict[str, CaseView]) -> bytes:
    summary_rows: list[dict[str, object]] = []
    raw_summary_rows: list[dict[str, object]] = []
    archive = io.BytesIO()

    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as handle:
        for case_key in CASE_ORDER:
            case_view = case_views[case_key]
            handle.writestr(f"{case_key}_summary.csv", dataframe_csv_bytes(case_view.summary_df))

            for bundle in case_view.bundles:
                result = bundle.result
                no_tax_result = case_view.results_by_name["Vergleich: keine Steuern"]
                metrics = summary_metrics(no_tax_result, result)

                summary_rows.append(
                    {
                        "case_key": case_key,
                        "case_label": CASE_LABELS[case_key],
                        "scenario_name": result.scenario_name,
                        "annual_turnover_ratio": result.assumptions.annual_turnover_ratio,
                        "final_value_for_investor": result.final_value_for_investor,
                        "effective_cagr": result.effective_cagr,
                        "tax_drag_vs_no_tax": metrics["drag"],
                        "running_tax": metrics["running_tax"],
                        "closing_tax": metrics["closing_tax"],
                        "cumulative_total_tax": metrics["total_tax"],
                        "dividend_tax_rate": result.tax_profile.dividend_tax_rate,
                        "terminal_gain_tax_rate": result.tax_profile.terminal_gain_tax_rate,
                        "exit_distribution_tax_rate": result.tax_profile.exit_distribution_tax_rate,
                    }
                )

                raw_summary_rows.append(
                    {
                        "case_key": case_key,
                        "case_label": CASE_LABELS[case_key],
                        "scenario_name": result.scenario_name,
                        "initial_capital": result.assumptions.initial_capital,
                        "years": result.assumptions.years,
                        "annual_price_return": result.assumptions.annual_price_return,
                        "annual_dividend_yield": result.assumptions.annual_dividend_yield,
                        "annual_turnover_ratio": result.assumptions.annual_turnover_ratio,
                        "dividend_tax_rate": result.tax_profile.dividend_tax_rate,
                        "realized_gain_tax_rate": result.tax_profile.realized_gain_tax_rate,
                        "terminal_gain_tax_rate": result.tax_profile.terminal_gain_tax_rate,
                        "exit_distribution_tax_rate": result.tax_profile.exit_distribution_tax_rate,
                        "terminal_gain_before_tax": result.terminal_gain_before_tax,
                        "terminal_gain_tax": result.terminal_gain_tax,
                        "value_after_entity_level_taxes": result.value_after_entity_level_taxes,
                        "exit_distribution_tax": result.exit_distribution_tax,
                        "final_value_for_investor": result.final_value_for_investor,
                        "effective_cagr": result.effective_cagr,
                        "cumulative_dividend_tax": result.cumulative_dividend_tax,
                        "cumulative_realized_gain_tax": result.cumulative_realized_gain_tax,
                        "cumulative_total_tax": result.cumulative_total_tax,
                        "notes": result.tax_profile.notes,
                    }
                )

                yearly_rows = [asdict(row) for row in result.yearly_rows]
                handle.writestr(
                    f"yearly/{case_key}_{sanitize_filename(result.scenario_name)}.csv",
                    dict_rows_to_csv_bytes(yearly_rows),
                )

        handle.writestr("streamlit_summary.csv", dict_rows_to_csv_bytes(summary_rows))
        handle.writestr("streamlit_summary_raw.csv", dict_rows_to_csv_bytes(raw_summary_rows))

    archive.seek(0)
    return archive.getvalue()


def render_section_heading(title: str) -> None:
    st.markdown(f"<div class='block-title'>{title}</div>", unsafe_allow_html=True)


def render_overview_tab(
    case_views: dict[str, CaseView],
    assumptions: SimulationAssumptions,
    env: TaxEnvironment,
    holding_fraction: float,
) -> None:
    for case_key in CASE_ORDER:
        case_view = case_views[case_key]
        render_section_heading(case_view.label)
        if case_key == "buy_and_hold":
            note = "Referenzfall fuer die Breakeven-Mehrertragsrechnung im unteren Block."
        else:
            note = break_even_private_etf_note(
                assumptions,
                env,
                holding_fraction,
                case_views["buy_and_hold"].results_by_name["Privat: Aktien-ETF"],
            )
        st.markdown(f"<div class='block-note'>{note}</div>", unsafe_allow_html=True)
        render_metric_cards(case_view)
        st.dataframe(
            case_view.summary_df,
            use_container_width=True,
            hide_index=True,
            column_config=summary_column_config(),
        )
        st.markdown("")


def render_chart_tab(case_views: dict[str, CaseView]) -> None:
    for case_key in CASE_ORDER:
        case_view = case_views[case_key]
        render_section_heading(case_view.label)
        selected_scenario = st.selectbox(
            "Hervorgehobenes Szenario",
            options=[bundle.label for bundle in case_view.bundles],
            key=f"chart_scenario_{case_key}",
        )
        st.altair_chart(make_chart(case_view, selected_scenario), use_container_width=True)
        st.caption("Verlauf der Jahresendwerte vor Schlussverkauf und finaler Endausschuettung.")
        st.markdown("")


def render_detail_tab(case_views: dict[str, CaseView]) -> None:
    for case_key in CASE_ORDER:
        case_view = case_views[case_key]
        render_section_heading(case_view.label)
        selected_scenario = st.selectbox(
            "Szenario",
            options=[bundle.label for bundle in case_view.bundles],
            key=f"detail_scenario_{case_key}",
        )
        result = case_view.results_by_name[selected_scenario]
        st.caption(result.tax_profile.notes)
        detail_df = yearly_detail_df(result)
        st.dataframe(
            detail_df,
            use_container_width=True,
            hide_index=True,
            column_config=detail_column_config(),
        )
        st.download_button(
            label="Jahresdetails als CSV laden",
            data=dataframe_csv_bytes(detail_df),
            file_name=f"{case_key}_{sanitize_filename(selected_scenario)}_details.csv",
            mime="text/csv",
            key=f"download_details_{case_key}",
        )
        st.markdown("")


def main() -> None:
    st.set_page_config(
        page_title="Steuersimulation GmbH vs. Privat",
        layout="wide",
    )
    load_css()

    st.title("Steuersimulation GmbH vs. Privat")
    st.caption(
        "Streamlit-Version der bestehenden Desktop-Simulation. Die Rechenlogik bleibt identisch; "
        "oben steht immer Buy and hold, unten dein gewaehlter Portfolio-Umschlag."
    )

    inputs = render_sidebar()
    assumptions, env, holding_fraction = build_assumptions_and_env(inputs)
    case_views = build_case_views(assumptions, env, holding_fraction)
    export_zip = build_export_zip(case_views)

    st.markdown(
        (
            "<div class='status-strip'>"
            f"Berechnet mit Hebesatz {inputs['hebesatz_pct']:.0f}% | "
            f"GmbH Gesamtsteuer {pct(env.corporate_total_tax_rate())} | "
            f"Portfolio-Umschlag unten: {pct(assumptions.annual_turnover_ratio)}"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    st.sidebar.download_button(
        label="Alle CSVs als ZIP exportieren",
        data=export_zip,
        file_name="gmbh_tax_sim_streamlit_export.zip",
        mime="application/zip",
        use_container_width=True,
    )

    overview_tab, chart_tab, detail_tab = st.tabs(["Uebersicht", "Chart", "Jahresdetails"])
    with overview_tab:
        render_overview_tab(case_views, assumptions, env, holding_fraction)
    with chart_tab:
        render_chart_tab(case_views)
    with detail_tab:
        render_detail_tab(case_views)


if __name__ == "__main__":
    main()


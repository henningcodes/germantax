from __future__ import annotations

import csv
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from scenario_runner import build_results
from simulation import SimulationAssumptions, SimulationResult, write_summary_csv, write_yearly_csv
from tax_rules import TaxEnvironment


OUTPUT_DIR = Path(__file__).resolve().parent / 'output'
CASE_ORDER = ('buy_and_hold', 'selected_turnover')
CASE_LABELS = {
    'buy_and_hold': 'Buy and hold',
    'selected_turnover': 'Portfolio-Umschlag',
}
CHART_COLORS = {
    'Vergleich: keine Steuern': '#111111',
    'Privat: Direktaktien': '#1f77b4',
    'Privat: Aktien-ETF': '#2ca02c',
    'GmbH: Direktaktien ohne Ausschuettung': '#d62728',
    'GmbH: Direktaktien mit Endausschuettung': '#ff7f0e',
    'GmbH: Aktien-ETF ohne Ausschuettung': '#9467bd',
    'GmbH: Aktien-ETF mit Endausschuettung': '#8c564b',
}
METRIC_SCENARIOS = {
    'Keine Steuer': 'Vergleich: keine Steuern',
    'Privat Aktien': 'Privat: Direktaktien',
    'Privat ETF': 'Privat: Aktien-ETF',
    'GmbH Aktien': 'GmbH: Direktaktien ohne Ausschuettung',
    'GmbH ETF': 'GmbH: Aktien-ETF ohne Ausschuettung',
}
SUMMARY_COLUMNS = ('scenario', 'endwert', 'cagr', 'drag', 'running_tax', 'closing_tax', 'total_tax')
SUMMARY_HEADINGS = {
    'scenario': 'Szenario',
    'endwert': 'Endwert Investor',
    'cagr': 'CAGR p.a.',
    'drag': 'Steuerdrag',
    'running_tax': 'Laufende Steuer',
    'closing_tax': 'Schlusssteuer',
    'total_tax': 'Gesamtsteuer',
}
SUMMARY_WIDTHS = {
    'scenario': 320,
    'endwert': 150,
    'cagr': 100,
    'drag': 135,
    'running_tax': 135,
    'closing_tax': 135,
    'total_tax': 135,
}
SUMMARY_DEFAULT_REVERSE = {
    'scenario': False,
    'endwert': True,
    'cagr': True,
    'drag': True,
    'running_tax': True,
    'closing_tax': True,
    'total_tax': True,
}
DETAIL_COLUMNS = (
    'year',
    'opening',
    'dividends',
    'dividend_tax',
    'gross_gain',
    'turnover',
    'realized_gain',
    'gain_tax',
    'closing',
    'basis',
)


def euro(value: float) -> str:
    return f'{value:,.2f} EUR'.replace(',', 'X').replace('.', ',').replace('X', '.')


def pct(value: float) -> str:
    return f'{value * 100:.2f}%'.replace('.', ',')


class SimulationApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title('Steuersimulation GmbH vs. Privat')
        self.root.geometry('1700x980')

        self.results_by_case: dict[str, dict[str, SimulationResult]] = {case_key: {} for case_key in CASE_ORDER}
        self.summary_results_by_case: dict[str, list[SimulationResult]] = {case_key: [] for case_key in CASE_ORDER}
        self.current_export_items: list[tuple[str, SimulationResult]] = []
        self.summary_sort_state: dict[str, tuple[str, bool] | None] = {case_key: None for case_key in CASE_ORDER}

        self.summary_trees: dict[str, ttk.Treeview] = {}
        self.summary_note_labels: dict[str, ttk.Label] = {}
        self.metric_labels: dict[str, dict[str, ttk.Label]] = {case_key: {} for case_key in CASE_ORDER}
        self.chart_canvases: dict[str, tk.Canvas] = {}
        self.detail_trees: dict[str, ttk.Treeview] = {}
        self.detail_combos: dict[str, ttk.Combobox] = {}
        self.selected_scenario_vars: dict[str, tk.StringVar] = {case_key: tk.StringVar() for case_key in CASE_ORDER}
        self.summary_sections: dict[str, ttk.LabelFrame] = {}
        self.chart_sections: dict[str, ttk.LabelFrame] = {}
        self.detail_sections: dict[str, ttk.LabelFrame] = {}

        self.initial_capital_var = tk.StringVar(value='100000')
        self.years_var = tk.StringVar(value='20')
        self.price_return_var = tk.StringVar(value='5.0')
        self.dividend_yield_var = tk.StringVar(value='2.0')
        self.turnover_ratio_var = tk.StringVar(value='25.0')
        self.hebesatz_var = tk.StringVar(value='479')
        self.holding_fraction_var = tk.StringVar(value='0.0')
        self.church_tax_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value='Bitte Parameter setzen und auf Berechnen klicken.')
        self.current_assumptions: SimulationAssumptions | None = None
        self.current_env: TaxEnvironment | None = None
        self.current_holding_fraction: float = 0.0

        self._build_layout()

    def _build_layout(self) -> None:
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(0, weight=1)

        form = ttk.LabelFrame(container, text='Parameter', padding=12)
        form.grid(row=0, column=0, sticky='nsw', padx=(0, 12))

        fields = [
            ('Startkapital EUR', self.initial_capital_var),
            ('Jahre', self.years_var),
            ('Kursrendite p.a. %', self.price_return_var),
            ('Dividendenrendite p.a. %', self.dividend_yield_var),
            ('Portfolio-Umschlag p.a. %', self.turnover_ratio_var),
            ('Gewerbesteuer-Hebesatz %', self.hebesatz_var),
            ('Beteiligungsquote GmbH-Aktiendividenden %', self.holding_fraction_var),
        ]

        for row_index, (label, variable) in enumerate(fields):
            ttk.Label(form, text=label).grid(row=row_index, column=0, sticky='w', pady=4)
            ttk.Entry(form, textvariable=variable, width=18).grid(row=row_index, column=1, sticky='ew', pady=4)

        ttk.Checkbutton(form, text='Kirchensteuer 8% auf Abgeltungsteuer', variable=self.church_tax_var).grid(
            row=len(fields), column=0, columnspan=2, sticky='w', pady=(8, 4)
        )

        button_row = ttk.Frame(form)
        button_row.grid(row=len(fields) + 1, column=0, columnspan=2, sticky='ew', pady=(12, 0))
        ttk.Button(button_row, text='Berechnen', command=self.calculate).pack(side=tk.LEFT)
        ttk.Button(button_row, text='CSV exportieren', command=self.export_results).pack(side=tk.LEFT, padx=(8, 0))

        info = ttk.LabelFrame(form, text='Hinweise', padding=10)
        info.grid(row=len(fields) + 2, column=0, columnspan=2, sticky='ew', pady=(12, 0))
        ttk.Label(
            info,
            justify=tk.LEFT,
            text=(
                'Oben wird immer Buy and hold mit 0% Portfolio-Umschlag gezeigt.\n'
                'Unten steht derselbe Fall mit deinem gewaehlten Portfolio-Umschlag.\n'
                'Umschlag bedeutet: dieser Anteil des Depots wird pro Jahr verkauft,\n'
                'der darin enthaltene Gewinnanteil wird versteuert und das Geld wieder angelegt.\n'
                'Steuerdrag = Differenz zum steuerfreien Vergleichsfall.\n'
                'Spalten in der Uebersicht sind per Klick auf die Kopfzeile sortierbar.'
            ),
        ).pack(anchor='w')

        right = ttk.Frame(container)
        right.grid(row=0, column=1, sticky='nsew')
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(right)
        notebook.grid(row=0, column=0, sticky='nsew')

        summary_frame = ttk.Frame(notebook, padding=6)
        chart_frame = ttk.Frame(notebook, padding=6)
        detail_frame = ttk.Frame(notebook, padding=6)
        notebook.add(summary_frame, text='Uebersicht')
        notebook.add(chart_frame, text='Chart')
        notebook.add(detail_frame, text='Jahresdetails')

        self._build_summary_tab(summary_frame)
        self._build_chart_tab(chart_frame)
        self._build_detail_tab(detail_frame)

        status = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor='w', padding=(10, 6))
        status.pack(fill=tk.X, side=tk.BOTTOM)

    def _build_summary_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        for row_index, case_key in enumerate(CASE_ORDER):
            section = ttk.LabelFrame(parent, text='-', padding=8)
            section.grid(row=row_index, column=0, sticky='nsew', pady=(0, 8 if row_index == 0 else 0))
            section.columnconfigure(0, weight=1)
            section.rowconfigure(2, weight=1)
            self.summary_sections[case_key] = section

            note_label = ttk.Label(section, text='', anchor='w', justify=tk.LEFT, foreground='#444444', wraplength=1280)
            note_label.grid(row=0, column=0, sticky='ew', pady=(0, 8))
            self.summary_note_labels[case_key] = note_label

            metrics = ttk.Frame(section)
            metrics.grid(row=1, column=0, sticky='ew', pady=(0, 8))
            metrics.columnconfigure((0, 1, 2, 3, 4), weight=1)
            for idx, title in enumerate(METRIC_SCENARIOS):
                card = ttk.LabelFrame(metrics, text=title, padding=8)
                card.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 8, 0))
                label = ttk.Label(card, text='-', justify=tk.LEFT)
                label.pack(anchor='w')
                self.metric_labels[case_key][title] = label

            tree = ttk.Treeview(section, columns=SUMMARY_COLUMNS, show='headings', height=8)
            for column in SUMMARY_COLUMNS:
                anchor = 'w' if column == 'scenario' else 'e'
                tree.heading(column, text=SUMMARY_HEADINGS[column], command=lambda c=column, key=case_key: self._sort_summary_tree(key, c))
                tree.column(column, width=SUMMARY_WIDTHS[column], anchor=anchor)
            tree.grid(row=2, column=0, sticky='nsew')
            tree.bind('<<TreeviewSelect>>', lambda _event, key=case_key: self._on_summary_select(key))
            scroll = ttk.Scrollbar(section, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            scroll.grid(row=2, column=1, sticky='ns')
            self.summary_trees[case_key] = tree

    def _build_chart_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        for row_index, case_key in enumerate(CASE_ORDER):
            section = ttk.LabelFrame(parent, text='-', padding=8)
            section.grid(row=row_index, column=0, sticky='nsew', pady=(0, 8 if row_index == 0 else 0))
            section.columnconfigure(0, weight=1)
            section.rowconfigure(1, weight=1)
            self.chart_sections[case_key] = section

            ttk.Label(
                section,
                text='Verlauf der Jahresendwerte vor Schlussverkauf und finaler Ausschuettung.',
                anchor='w',
            ).grid(row=0, column=0, sticky='ew', pady=(0, 6))

            canvas = tk.Canvas(section, background='#ffffff', highlightthickness=1, highlightbackground='#cfcfcf')
            canvas.grid(row=1, column=0, sticky='nsew')
            canvas.bind('<Configure>', lambda _event, key=case_key: self._draw_chart(key))
            self.chart_canvases[case_key] = canvas

    def _build_detail_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        for row_index, case_key in enumerate(CASE_ORDER):
            section = ttk.LabelFrame(parent, text='-', padding=8)
            section.grid(row=row_index, column=0, sticky='nsew', pady=(0, 8 if row_index == 0 else 0))
            section.columnconfigure(0, weight=1)
            section.rowconfigure(1, weight=1)
            self.detail_sections[case_key] = section

            top = ttk.Frame(section)
            top.grid(row=0, column=0, sticky='ew', pady=(0, 8))
            ttk.Label(top, text='Szenario').pack(side=tk.LEFT)
            combo = ttk.Combobox(top, textvariable=self.selected_scenario_vars[case_key], state='readonly', width=42)
            combo.pack(side=tk.LEFT, padx=(8, 0))
            combo.bind('<<ComboboxSelected>>', lambda _event, key=case_key: self._on_combo_select(key))
            self.detail_combos[case_key] = combo

            tree = ttk.Treeview(section, columns=DETAIL_COLUMNS, show='headings', height=10)
            headings = {
                'year': ('Jahr', 60),
                'opening': ('Anfangswert', 110),
                'dividends': ('Brutto-Div.', 100),
                'dividend_tax': ('Steuer Div.', 95),
                'gross_gain': ('Brutto-Kursgew.', 115),
                'turnover': ('Umschlag', 110),
                'realized_gain': ('Real. Gewinn', 110),
                'gain_tax': ('Steuer Gew.', 95),
                'closing': ('Endwert vor Exit', 125),
                'basis': ('Steuerbasis', 115),
            }
            for column, (heading, width) in headings.items():
                tree.heading(column, text=heading)
                anchor = 'center' if column == 'year' else 'e'
                tree.column(column, width=width, anchor=anchor)
            tree.grid(row=1, column=0, sticky='nsew')
            scroll = ttk.Scrollbar(section, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            scroll.grid(row=1, column=1, sticky='ns')
            self.detail_trees[case_key] = tree

    def _parse_percentage(self, raw_value: str) -> float:
        return float(raw_value.replace(',', '.')) / 100.0

    def _parse_inputs(self) -> tuple[SimulationAssumptions, TaxEnvironment, float]:
        initial_capital = float(self.initial_capital_var.get().replace(',', '.'))
        years = int(float(self.years_var.get().replace(',', '.')))
        price_return = self._parse_percentage(self.price_return_var.get())
        dividend_yield = self._parse_percentage(self.dividend_yield_var.get())
        turnover_ratio = self._parse_percentage(self.turnover_ratio_var.get())
        hebesatz = float(self.hebesatz_var.get().replace(',', '.'))
        holding_fraction = self._parse_percentage(self.holding_fraction_var.get())

        church_tax_rate = 0.08 * 0.25 if self.church_tax_var.get() else 0.0
        env = TaxEnvironment(
            church_tax_rate=church_tax_rate,
            trade_tax_multiplier=hebesatz / 100.0,
        )
        assumptions = SimulationAssumptions(
            initial_capital=initial_capital,
            years=years,
            annual_price_return=price_return,
            annual_dividend_yield=dividend_yield,
            annual_turnover_ratio=turnover_ratio,
        )
        return assumptions, env, holding_fraction

    def _make_buy_and_hold_assumptions(self, assumptions: SimulationAssumptions) -> SimulationAssumptions:
        return SimulationAssumptions(
            initial_capital=assumptions.initial_capital,
            years=assumptions.years,
            annual_price_return=assumptions.annual_price_return,
            annual_dividend_yield=assumptions.annual_dividend_yield,
            annual_turnover_ratio=0.0,
        )

    def _section_title(self, case_key: str, selected_turnover: float) -> str:
        if case_key == 'buy_and_hold':
            return 'Buy and hold (0,00% Portfolio-Umschlag p.a.)'
        return f'Gewaehlter Portfolio-Umschlag ({pct(selected_turnover)} p.a.)'

    def _update_section_titles(self, selected_turnover: float) -> None:
        for case_key in CASE_ORDER:
            title = self._section_title(case_key, selected_turnover)
            self.summary_sections[case_key].configure(text=title)
            self.chart_sections[case_key].configure(text=title)
            self.detail_sections[case_key].configure(text=title)

    def _summary_metrics(self, case_key: str, result: SimulationResult) -> dict[str, float]:
        no_tax_result = self.results_by_case[case_key].get('Vergleich: keine Steuern')
        tax_drag = 0.0 if no_tax_result is None else no_tax_result.final_value_for_investor - result.final_value_for_investor
        running_tax = result.cumulative_dividend_tax + result.cumulative_realized_gain_tax
        closing_tax = result.terminal_gain_tax + result.exit_distribution_tax
        return {
            'drag': tax_drag,
            'running_tax': running_tax,
            'closing_tax': closing_tax,
            'total_tax': result.cumulative_total_tax,
        }

    def _private_etf_result(self, assumptions: SimulationAssumptions) -> SimulationResult | None:
        if self.current_env is None:
            return None
        bundles = build_results(
            assumptions,
            self.current_env,
            stock_dividend_holding_fraction=self.current_holding_fraction,
        )
        for bundle in bundles:
            if bundle.label == 'Privat: Aktien-ETF':
                return bundle.result
        return None

    def _break_even_private_etf_note(self) -> str:
        if self.current_assumptions is None:
            return ''

        turnover_ratio = self.current_assumptions.annual_turnover_ratio
        if turnover_ratio <= 0.0:
            return 'Breakeven Privat ETF ggü. Buy and hold: kein Mehrrenditebedarf bei 0% Portfolio-Umschlag.'

        buy_hold_result = self.results_by_case['buy_and_hold'].get('Privat: Aktien-ETF')
        if buy_hold_result is None:
            return ''

        target_end_value = buy_hold_result.final_value_for_investor
        base_price_return = self.current_assumptions.annual_price_return
        low = base_price_return
        high = max(base_price_return + 0.05, 0.20)

        high_result = None
        for _ in range(20):
            test_assumptions = SimulationAssumptions(
                initial_capital=self.current_assumptions.initial_capital,
                years=self.current_assumptions.years,
                annual_price_return=high,
                annual_dividend_yield=self.current_assumptions.annual_dividend_yield,
                annual_turnover_ratio=turnover_ratio,
            )
            high_result = self._private_etf_result(test_assumptions)
            if high_result is not None and high_result.final_value_for_investor >= target_end_value:
                break
            high *= 1.5
        else:
            return 'Breakeven Privat ETF ggü. Buy and hold: innerhalb der Suchgrenze nicht gefunden.'

        for _ in range(80):
            mid = (low + high) / 2.0
            test_assumptions = SimulationAssumptions(
                initial_capital=self.current_assumptions.initial_capital,
                years=self.current_assumptions.years,
                annual_price_return=mid,
                annual_dividend_yield=self.current_assumptions.annual_dividend_yield,
                annual_turnover_ratio=turnover_ratio,
            )
            mid_result = self._private_etf_result(test_assumptions)
            if mid_result is None:
                return ''
            if mid_result.final_value_for_investor < target_end_value:
                low = mid
            else:
                high = mid

        required_price_return = (low + high) / 2.0
        extra_return = required_price_return - base_price_return
        extra_points = pct(extra_return).replace('%', '')
        required_return = pct(required_price_return)
        base_return = pct(base_price_return)
        return (
            'Breakeven Privat ETF ggü. Buy and hold: '
            f'+{extra_points} Prozentpunkte Kursrendite p.a. noetig '
            f'({required_return} statt {base_return}; ohne Transaktionskosten/Vorabpauschale).'
        )

    def _update_summary_notes(self) -> None:
        for case_key, label in self.summary_note_labels.items():
            if case_key == 'buy_and_hold':
                label.configure(text='Referenzfall fuer die Breakeven-Mehrertragsrechnung im unteren Block.')
            else:
                label.configure(text=self._break_even_private_etf_note())

    def _summary_sort_value(self, case_key: str, scenario_name: str, column: str) -> float | str:
        result = self.results_by_case[case_key][scenario_name]
        metrics = self._summary_metrics(case_key, result)
        if column == 'scenario':
            return scenario_name.lower()
        if column == 'endwert':
            return result.final_value_for_investor
        if column == 'cagr':
            return result.effective_cagr
        return metrics[column]

    def _refresh_summary_headings(self, case_key: str) -> None:
        tree = self.summary_trees[case_key]
        state = self.summary_sort_state[case_key]
        for column in SUMMARY_COLUMNS:
            suffix = ''
            if state is not None and state[0] == column:
                suffix = ' ▼' if state[1] else ' ▲'
            tree.heading(column, text=SUMMARY_HEADINGS[column] + suffix, command=lambda c=column, key=case_key: self._sort_summary_tree(key, c))

    def _sort_summary_tree(self, case_key: str, column: str, *, toggle: bool = True, reverse: bool | None = None) -> None:
        tree = self.summary_trees[case_key]
        state = self.summary_sort_state[case_key]
        if reverse is None:
            if toggle and state is not None and state[0] == column:
                reverse = not state[1]
            else:
                reverse = SUMMARY_DEFAULT_REVERSE[column]

        items = list(tree.get_children())
        items.sort(key=lambda iid: self._summary_sort_value(case_key, iid, column), reverse=reverse)
        for index, iid in enumerate(items):
            tree.move(iid, '', index)

        self.summary_sort_state[case_key] = (column, reverse)
        self._refresh_summary_headings(case_key)

    def calculate(self) -> None:
        try:
            assumptions, env, holding_fraction = self._parse_inputs()
        except ValueError:
            messagebox.showerror('Ungueltige Eingabe', 'Bitte alle Felder als Zahlen eingeben.')
            return

        self.current_export_items = []
        self.current_assumptions = assumptions
        self.current_env = env
        self.current_holding_fraction = holding_fraction
        case_assumptions = {
            'buy_and_hold': self._make_buy_and_hold_assumptions(assumptions),
            'selected_turnover': assumptions,
        }

        for case_key, case_specific_assumptions in case_assumptions.items():
            bundles = build_results(
                case_specific_assumptions,
                env,
                stock_dividend_holding_fraction=holding_fraction,
            )
            self.results_by_case[case_key] = {bundle.label: bundle.result for bundle in bundles}
            self.summary_results_by_case[case_key] = [bundle.result for bundle in bundles]
            self.current_export_items.extend((case_key, bundle.result) for bundle in bundles)
            self._populate_summary_tree(case_key, bundles)
            self._update_metric_cards(case_key)
            self._set_detail_selection(case_key, bundles)
            self._draw_chart(case_key)

        self._update_section_titles(assumptions.annual_turnover_ratio)
        self._update_summary_notes()
        self.status_var.set(
            'Berechnet: Buy and hold oben, Portfolio-Umschlag unten | Hebesatz '
            + f"{env.trade_tax_multiplier_percent():.0f}% | GmbH Gesamtsteuer {pct(env.corporate_total_tax_rate())}"
        )

    def _populate_summary_tree(self, case_key: str, bundles: list[object]) -> None:
        tree = self.summary_trees[case_key]
        for item in tree.get_children():
            tree.delete(item)
        for bundle in bundles:
            result = bundle.result
            metrics = self._summary_metrics(case_key, result)
            tree.insert(
                '',
                tk.END,
                iid=bundle.label,
                values=(
                    bundle.label,
                    euro(result.final_value_for_investor),
                    pct(result.effective_cagr),
                    euro(metrics['drag']),
                    euro(metrics['running_tax']),
                    euro(metrics['closing_tax']),
                    euro(metrics['total_tax']),
                ),
            )

        state = self.summary_sort_state[case_key]
        if state is None:
            self._refresh_summary_headings(case_key)
        else:
            self._sort_summary_tree(case_key, state[0], toggle=False, reverse=state[1])

    def _update_metric_cards(self, case_key: str) -> None:
        results = self.results_by_case[case_key]
        for card_title, scenario_name in METRIC_SCENARIOS.items():
            result = results.get(scenario_name)
            if result is None:
                self.metric_labels[case_key][card_title].configure(text='-')
                continue
            metrics = self._summary_metrics(case_key, result)
            self.metric_labels[case_key][card_title].configure(
                text=(
                    f'Endwert: {euro(result.final_value_for_investor)}\n'
                    f'CAGR: {pct(result.effective_cagr)}\n'
                    f'Drag: {euro(metrics["drag"])}\n'
                    f'Gesamtsteuer: {euro(metrics["total_tax"])}'
                )
            )

    def _set_detail_selection(self, case_key: str, bundles: list[object]) -> None:
        scenario_names = [bundle.label for bundle in bundles]
        combo = self.detail_combos[case_key]
        combo['values'] = scenario_names
        if not scenario_names:
            return

        current = self.selected_scenario_vars[case_key].get()
        selected_name = current if current in scenario_names else scenario_names[0]
        self.selected_scenario_vars[case_key].set(selected_name)
        self.summary_trees[case_key].selection_set(selected_name)
        self.summary_trees[case_key].focus(selected_name)
        self._populate_detail_tree(case_key, selected_name)

    def _populate_detail_tree(self, case_key: str, scenario_name: str) -> None:
        result = self.results_by_case[case_key].get(scenario_name)
        if result is None:
            return

        tree = self.detail_trees[case_key]
        for item in tree.get_children():
            tree.delete(item)

        for row in result.yearly_rows:
            tree.insert(
                '',
                tk.END,
                values=(
                    row.year,
                    euro(row.opening_value),
                    euro(row.gross_dividends),
                    euro(row.dividend_tax),
                    euro(row.gross_price_gain),
                    euro(row.turnover_value),
                    euro(row.realized_price_gain),
                    euro(row.tax_on_realized_gains),
                    euro(row.closing_value_before_terminal_sale),
                    euro(row.tax_basis_end),
                ),
            )

    def _draw_chart(self, case_key: str) -> None:
        canvas = self.chart_canvases[case_key]
        canvas.delete('all')
        width = max(canvas.winfo_width(), 700)
        height = max(canvas.winfo_height(), 320)
        margin_left = 72
        margin_right = 24
        margin_top = 24
        margin_bottom = 52
        plot_width = width - margin_left - margin_right
        plot_height = height - margin_top - margin_bottom

        results = self.results_by_case[case_key]
        if not results:
            canvas.create_text(width / 2, height / 2, text='Noch keine Ergebnisse vorhanden.', fill='#666666', font=('Segoe UI', 12))
            return

        all_points = []
        max_year = 1
        for result in results.values():
            for row in result.yearly_rows:
                all_points.append(row.closing_value_before_terminal_sale)
                max_year = max(max_year, row.year)
        max_value = max(all_points) if all_points else 1.0
        if max_value <= 0.0:
            max_value = 1.0

        def x_pos(year: float) -> float:
            if max_year == 1:
                return margin_left
            return margin_left + ((year - 1) / (max_year - 1)) * plot_width

        def y_pos(value: float) -> float:
            return margin_top + plot_height - (value / max_value) * plot_height

        canvas.create_rectangle(margin_left, margin_top, width - margin_right, height - margin_bottom, outline='#d7d7d7', width=1)

        for step in range(6):
            value = max_value * step / 5
            y = y_pos(value)
            canvas.create_line(margin_left, y, width - margin_right, y, fill='#efefef')
            canvas.create_text(margin_left - 8, y, text=euro(value).replace(' EUR', ''), anchor='e', fill='#555555', font=('Segoe UI', 9))

        for year in range(1, max_year + 1):
            x = x_pos(year)
            canvas.create_line(x, margin_top, x, height - margin_bottom, fill='#f6f6f6')
            if max_year <= 12 or year in {1, max_year} or year % 5 == 0:
                canvas.create_text(x, height - margin_bottom + 18, text=str(year), anchor='n', fill='#555555', font=('Segoe UI', 9))

        selected_name = self.selected_scenario_vars[case_key].get()
        for scenario_name, result in results.items():
            points = []
            for row in result.yearly_rows:
                points.extend((x_pos(row.year), y_pos(row.closing_value_before_terminal_sale)))
            color = CHART_COLORS.get(scenario_name, '#444444')
            line_width = 3 if scenario_name == selected_name else 2
            canvas.create_line(*points, fill=color, width=line_width, smooth=True)
            if points:
                canvas.create_oval(points[-2] - 4, points[-1] - 4, points[-2] + 4, points[-1] + 4, fill=color, outline=color)

        legend_x = margin_left
        legend_y = 8
        for scenario_name in results:
            color = CHART_COLORS.get(scenario_name, '#444444')
            canvas.create_line(legend_x, legend_y + 8, legend_x + 18, legend_y + 8, fill=color, width=3)
            canvas.create_text(legend_x + 24, legend_y + 8, text=scenario_name, anchor='w', fill='#333333', font=('Segoe UI', 9))
            legend_y += 18
            if legend_y > margin_top + 84:
                legend_y = 8
                legend_x += 300

        canvas.create_text(width / 2, height - 16, text='Jahr', fill='#444444', font=('Segoe UI', 10, 'bold'))
        canvas.create_text(18, height / 2, text='Portfoliowert', angle=90, fill='#444444', font=('Segoe UI', 10, 'bold'))

    def _on_summary_select(self, case_key: str) -> None:
        tree = self.summary_trees[case_key]
        selected = tree.selection()
        if not selected:
            return
        scenario_name = selected[0]
        self.selected_scenario_vars[case_key].set(scenario_name)
        self._populate_detail_tree(case_key, scenario_name)
        self._draw_chart(case_key)

    def _on_combo_select(self, case_key: str) -> None:
        scenario_name = self.selected_scenario_vars[case_key].get()
        if not scenario_name:
            return
        tree = self.summary_trees[case_key]
        tree.selection_set(scenario_name)
        tree.focus(scenario_name)
        self._populate_detail_tree(case_key, scenario_name)
        self._draw_chart(case_key)

    def export_results(self) -> None:
        if not self.current_export_items:
            messagebox.showinfo('Noch nichts berechnet', 'Bitte zuerst auf Berechnen klicken.')
            return

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        write_summary_csv([result for _, result in self.current_export_items], OUTPUT_DIR / 'gui_summary_raw.csv')

        display_rows = []
        for case_key, result in self.current_export_items:
            metrics = self._summary_metrics(case_key, result)
            display_rows.append(
                {
                    'case_key': case_key,
                    'case_label': CASE_LABELS[case_key],
                    'scenario_name': result.scenario_name,
                    'annual_turnover_ratio': result.assumptions.annual_turnover_ratio,
                    'final_value_for_investor': result.final_value_for_investor,
                    'effective_cagr': result.effective_cagr,
                    'tax_drag_vs_no_tax': metrics['drag'],
                    'running_tax': metrics['running_tax'],
                    'closing_tax': metrics['closing_tax'],
                    'cumulative_total_tax': metrics['total_tax'],
                    'dividend_tax_rate': result.tax_profile.dividend_tax_rate,
                    'terminal_gain_tax_rate': result.tax_profile.terminal_gain_tax_rate,
                    'exit_distribution_tax_rate': result.tax_profile.exit_distribution_tax_rate,
                }
            )

        with (OUTPUT_DIR / 'gui_summary.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(display_rows[0].keys()))
            writer.writeheader()
            writer.writerows(display_rows)

        for case_key in CASE_ORDER:
            write_summary_csv(self.summary_results_by_case[case_key], OUTPUT_DIR / f'gui_{case_key}_summary_raw.csv')
        for case_key, result in self.current_export_items:
            file_name = (
                f'gui_{case_key}_'
                + result.scenario_name.lower()
                .replace(':', '')
                .replace(' ', '_')
                .replace('.', '')
                .replace('-', '_')
            )
            write_yearly_csv(result, OUTPUT_DIR / f'{file_name}.csv')

        self.status_var.set(f'CSV exportiert nach {OUTPUT_DIR}')
        messagebox.showinfo('Export fertig', f'CSV-Dateien wurden nach\n{OUTPUT_DIR}\ngeschrieben.')


def main() -> None:
    root = tk.Tk()
    style = ttk.Style(root)
    if 'vista' in style.theme_names():
        style.theme_use('vista')
    app = SimulationApp(root)
    app.calculate()
    root.mainloop()


if __name__ == '__main__':
    main()





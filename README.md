# GmbH vs. Privat: Steuersimulation fuer Aktien und Aktien-ETFs

Dieses kleine Python-Projekt vergleicht die steuerliche Entwicklung eines Wertpapierportfolios in zwei Welten:

- Privatvermoegen
- Vermoegen innerhalb einer GmbH

Zusaetzlich wird ein Exit-Szenario simuliert, bei dem das nach Steuern in der GmbH verbliebene Geld am Ende an eine privat haltende natuerliche Person ausgeschuettet wird.

## Was wird modelliert

- Vergleichsfall ohne Steuern
- Direktaktien privat
- Aktien-ETF privat
- Direktaktien in der GmbH
- Aktien-ETF in der GmbH
- optionaler Exit aus der GmbH per Endausschuettung
- Buy-and-hold
- aktiver Handel mit Portfolio-Umschlag

## Wichtige Annahmen

- Deutschland
- Standard-Abgeltungsteuer ohne Kirchensteuer
- kein Sparer-Pauschbetrag
- Gewerbesteuer wird aus `3,5% Messzahl * Hebesatz` berechnet
- Default im Beispiel: Essen mit `479%` Hebesatz, also effektiv `16,765%` Gewerbesteuer
- GmbH-Dividenden aus Direktaktien standardmaessig als Streubesitz unter 10% Beteiligung modelliert
- Aktien-ETF als Aktienfonds mit Teilfreistellung modelliert
- die Vorabpauschale fuer Fonds wird aus Vereinfachungsgruenden **nicht** separat modelliert
- das Ausschuettungs-Szenario unterstellt, dass die Privat-Ausschuettung nur ganz am Ende der Zeitperiode erfolgt und dann Standard-Abgeltungsteuer anfaellt
- Portfolio-Umschlag bedeutet im Modell: ein Anteil des gesamten Depotwerts wird verkauft, der darin enthaltene Gewinnanteil wird versteuert und das Geld wieder angelegt

## Steuerlogik im Modell

### Privat

- Direktaktien:
  - Dividenden: `25% Kapitalertragsteuer + 5,5% Soli auf die Kapitalertragsteuer = 26,375%`
  - Veraeusserungsgewinne: ebenfalls `26,375%`
- Aktien-ETF (Aktienfonds):
  - `30% Teilfreistellung`
  - effektiver Satz auf Ausschuettungen und Gewinne im Modell: `26,375% * 70% = 18,4625%`

### GmbH bei Hebesatz 479%

- Direktaktien:
  - Veraeusserungsgewinne: `95% steuerfrei`, `5%` gelten pauschal als nicht abziehbare Betriebsausgaben
  - bei den Beispielsteuersaetzen ergibt das effektiv rund `1,63%`
  - Dividenden:
    - unter `10%` Beteiligung zu Jahresbeginn: voll steuerpflichtig
    - ab `10%`: Koerperschaftsteuerfreistellung greift
    - ab `15%`: zusaetzlich gewerbesteuerliche Kuerzung
  - das Default-Szenario im Code geht bei Direktaktien von `<10%` aus
- Aktien-ETF:
  - fuer Koerperschaften `80% Teilfreistellung` bei Aktienfonds fuer `KSt/Soli`
  - bei der Gewerbesteuer ist die Teilfreistellung nur zur Haelfte zu beruecksichtigen, also effektiv nur `40%` Freistellung
  - bei `479%` Hebesatz ergibt das effektiv rund `13,22%`
- Endausschuettung aus der GmbH:
  - im Exit-Szenario wird erst am Ende der Haltedauer auf die Ausschuettung an die Privatperson nochmals Standard-Abgeltungsteuer angesetzt

## Starten

```powershell
cd 'C:\Users\Henning\Documents\Playground\gmbh_tax_sim'
py -3 run_examples.py --hebesatz 479
```

Die Skripte schreiben Ergebnisse nach `output/`.

## GUI starten

```powershell
cd 'C:\Users\Henning\Documents\Playground\gmbh_tax_sim'
py -3 gui.py
```

In der GUI kannst du Parameter anpassen, auf `Berechnen` klicken und oben immer Buy and hold sowie unten parallel den gewaehlten Portfolio-Umschlag ansehen. Die Uebersicht zeigt jetzt auch Steuerdrag, laufende Steuer und Schlusssteuer; alle Spalten sind per Klick sortierbar.

## Streamlit-App starten

```powershell
cd 'C:\Users\Henning\Documents\Playground\gmbh_tax_sim'
py -3 -m streamlit run streamlit_app.py
```

Die Streamlit-Version behaelt die Desktop-GUI bei und setzt zusaetzlich eine Web-App auf dieselbe Rechenlogik. Sie bietet:

- denselben oberen `Buy and hold`-Block plus unteren `Portfolio-Umschlag`-Block
- Uebersicht, Chart und Jahresdetails in getrennten Tabs
- sortierbare Tabellen im Browser
- Breakeven-Hinweis fuer `Privat: Aktien-ETF` im unteren Block
- CSV-Export als ZIP direkt aus der Seitenleiste

## Streamlit veroeffentlichen

Typischer Ablauf:

1. Repository mit diesem Ordner nach GitHub pushen.
2. In Streamlit die App auf das Repository zeigen lassen.
3. Als Startdatei `streamlit_app.py` waehlen.
4. Die Abhaengigkeiten aus `requirements.txt` werden beim Deploy installiert.

## Dateien

- `tax_rules.py`: steuerliche Parameter und effektive Saetze
- `simulation.py`: Simulationslogik und CSV-Export
- `run_examples.py`: Beispielrechnungen ueber 20 Jahre
- `gui.py`: einfache lokale GUI fuer interaktive Szenariorechnungen
- `streamlit_app.py`: Web-App fuer Streamlit mit derselben Rechenlogik
- `scenario_runner.py`: gemeinsame Szenarioerzeugung fuer CLI, GUI und Streamlit

## Primaerquellen

- Abgeltungsteuer und Kapitalertragsteuer: https://www.gesetze-im-internet.de/estg/__43a.html
- Solidaritaetszuschlag: https://www.gesetze-im-internet.de/solzg_1995/__4.html
- Koerperschaftsteuersatz: https://www.gesetze-im-internet.de/kstg_1977/__23.html
- Aktiengewinne und Dividenden auf Ebene der Koerperschaft: https://www.gesetze-im-internet.de/kstg_1977/__8b.html
- Gewerbesteuer-Messzahl: https://www.gesetze-im-internet.de/gewstg/__11.html
- Gewerbesteuerliche Kuerzung fuer Dividenden: https://www.gesetze-im-internet.de/gewstg/__9.html
- Teilfreistellung fuer Investmentfonds: https://www.gesetze-im-internet.de/invstg_2018/__20.html

## Hinweis

Das Projekt ist eine strukturierte Steuersimulation, keine individuelle Steuerberatung. Fuer konkrete Entscheidungen zaehlen insbesondere:

- dein tatsaechlicher Gewerbesteuer-Hebesatz
- Kirchensteuer ja/nein
- Sparer-Pauschbetrag
- ob bei GmbH-Dividenden Beteiligungsschwellen von `10%` oder `15%` erreicht werden
- ob fuer GmbH-Anteile statt Abgeltungsteuer ggf. das Teileinkuenfteverfahren relevant ist
- die praktische ETF-Besteuerung inklusive Vorabpauschale

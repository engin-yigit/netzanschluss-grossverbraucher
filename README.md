# Netzanschluss eines Großverbrauchers

*Modellstudie mit Python und pandapower im 22-kV-CINELDI-Referenznetz*

![Python 3.11](https://img.shields.io/badge/Python-3.11-blue) ![pandapower 3.2.1](https://img.shields.io/badge/pandapower-3.2.1-orange) ![Lizenz MIT](https://img.shields.io/badge/Lizenz-MIT-green)

## Auf einen Blick

**Frage.** Unter welchen Netzbedingungen kann ein Industrieverbraucher bis zu 2,5 MW Wirkleistung beziehen?

**Ergebnis im Modell.** Bei 8 MVA verfügbarer Einspeiseleistung und 1,000 pu Quellspannung liegt die gemeinsame Profilspitze bei 0,911 MW. Mit Betreiberkommando sind im Normalbetrieb 1,573 MW möglich. Die Begrenzung greift im ausgewählten Ersatzfall. Für 2,5 MW in beiden Zuständen braucht die geprüfte Variante **1,014 km Parallelleitungen** und **mehr als 8 MVA** am jeweils aktiven Einspeisepunkt. Die Bedingungen im Modell sind **1,020 pu und 8,37 MVA im Normalbetrieb** sowie **1,000 pu und 8,16 MVA im Ersatzfall**.

| Kennzahl bei 8 MVA und 1,000 pu | Wert | Bedeutung |
| --- | --- | --- |
| Normalbetrieb | **1,573 MW** | Profilspitze ohne Begrenzung |
| Normalbetrieb und ausgewählter Ersatzfall | **0,911 MW** | Gemeinsame Profilspitze ohne Begrenzung |
| Betreiberkommando | **0,662 MW** | Maximale Leistungsreduzierung im Ersatzfall gegenüber dem Normalprofil |

![Am kritischen Tag begrenzt das Betreiberkommando den Leistungsbezug im Ersatzversorgungsfall](results/figures/kritischer_tag.png)

*Abbildung: Modellierter Bezug am kritischen Tag und Begrenzung im ausgewählten Ersatzversorgungsfall.*

**Grenzen.** Norwegisches Referenznetz; 6 und 8 MVA sowie Betriebsprofil sind Annahmen. Untersucht wird ausschließlich der Verlust der Leitung 1–2 mit Ersatzversorgung über Knoten 62, keine vollständige Ausfallanalyse. Für eine reale Anschlussentscheidung fehlen unter anderem bestätigte Betreiberangaben zur Leistung und Umschaltzeit.

[Bericht (PDF)](results/reports/Netzanschluss_Grossverbraucher_Bericht_DE.pdf) · [Kurzfassung (PDF)](results/reports/Netzanschluss_Grossverbraucher_Kurzfassung_DE.pdf) · [Methodik](METHODIK.md)

<details>
<summary>English summary</summary>

This model study assesses a 2.5 MW industrial connection in the 22 kV CINELDI reference grid. With an assumed 6 MVA supply capacity, the unrestricted normal-operation profile peak is 0.409 MW. With 8 MVA, it is 1.573 MW in normal operation and 0.911 MW in the selected restoration case. An operator command can reduce the 1.573 MW profile by up to 0.662 MW during that case. These are scenario-dependent model results, not a connection commitment or a complete contingency study.
</details>

## Fragestellung und Vorgehen

Für den Standort am Knoten 46 werden feste und flexible Bezugsprofile, eine Begrenzung durch den Netzbetreiber im ausgewählten Ersatzversorgungsfall und eine Verstärkungsvariante verglichen. Das Referenznetz und die stündlichen Lastdaten stammen aus CINELDI; das Lastprofil des neuen Verbrauchers und die Randbedingungen sind Annahmen in [config/study.json](config/study.json). Bewertet werden unter anderem Leitungsauslastung, verfügbare Einspeiseleistung und ein angenommenes Spannungsband von 0,95 bis 1,05 pu. Der Ablauf ist in der [Methodik](METHODIK.md) beschrieben.

## Ergebnisse

### Anschluss ohne Bezugsbegrenzung

Bei angenommenen 6 MVA ergeben sich 0,409 MW im Normalbetrieb und 0,475 MW im ausgewählten Ersatzversorgungsfall. Bei 8 MVA sind es 1,573 MW beziehungsweise 0,911 MW. [Daten](results/tables/review_source_curve.csv)

Die hier verwendeten Profilspitzen stammen aus der direkten Jahresrechnung in `review_source_curve.csv`. Die stündliche Bisektionssuche in [connection_summary.csv](results/tables/connection_summary.csv) gibt in drei Fällen eine konservative Untergrenze an, die um 0,001 MW niedriger liegt. Die Werte der direkten Jahresrechnung liegen jeweils im protokollierten Suchintervall.

### Flexible und betreiberseitige Begrenzung

Für das 2,5-MW-Bedarfsprofil ergeben sich bei 8 MVA und stündlicher Begrenzung 556,32 MWh nicht gedeckte Energie, wenn die ausgewählte Ersatzversorgung für jede Stunde des Referenzjahres unterstellt wird. Das ist eine Szenariogröße. Die höchste Leistungsreduzierung beträgt 1,589 MW, die längste zusammenhängende Reduzierung dauert 16 Stunden und der größte Energiefehlbetrag je Ereignis beträgt 22,04 MWh. [Daten](results/tables/review_calendar_summary.csv)

Das Betreiberkommando verwendet das Normalprofil mit 1,573 MW Spitze und begrenzt dieses im Ersatzfall um höchstens 0,662 MW. Die Leistungsreduzierung dieses Profils und die Energiesumme des 2,5-MW-Bedarfsprofils haben unterschiedliche Bezugsgrößen. [Daten](results/tables/delivery_transfer_option.csv)

### Verstärkung

Die Verstärkungsvariante betrifft die Leitungen 52–53, 58–59 und 59–60 mit zusammen 1,014 km. Bei 1,000 pu im Normalbetrieb bleiben mit den Parallelleitungen 173 Stunden mit Unterspannung. Die modellierte Spannungsschwelle für dieses Paket liegt bei rund 1,0066 pu. Für die ausgewiesenen 2,5 MW wurden 1,020 pu im Normalbetrieb und 1,000 pu im ausgewählten Ersatzversorgungsfall angesetzt. Die dafür benötigte Einspeiseleistung beträgt 8,37 MVA beziehungsweise 8,16 MVA. [Leitungslängen](results/tables/delivery_line_lengths.csv) · [Spannungs- und Leistungsnachweis](results/tables/review_reinforcement.csv)

## Validierung

Die veröffentlichte Referenzlastflusslösung dient als externer Vergleich für das aufgebaute Netz. Die Wirkleistungsbilanz ist eine arithmetische Plausibilitätskontrolle der Tabellenwerte. Gerundet ergeben sich aus 6,605693 MW Einspeisung und 6,407177 MW Last 0,198516 MW Verluste. [Daten](results/tables/published_comparison.csv)

Die stündliche Anschlussrechnung verwendet pandapower mit Newton–Raphson. Die direkte Jahresrechnung für Sensitivitäten und Maßnahmen verwendet eine Fixpunktiteration. Die drei Prüftabellen dokumentieren 86 Nachrechnungen mit neu aufgebauten Newton–Raphson-Modellen, darunter Wiederholungen desselben Betriebspunkts. [Validierungsdaten](results/data/validation.json) · [Prüfumfang](METHODIK.md)

## Grenzen und offene Punkte

- Die Werte hängen unter anderem von Quellkapazität, Sammelschienenspannung, Leistungsfaktor und angenommenem Verbrauchsprofil ab; das Referenznetz ist kein realer deutscher Netzanschluss.
- Grundlastbedingte Grenzwertverletzungen werden von der Begrenzung des neuen Verbrauchers getrennt. Die ausgewählte Ersatzversorgung ist keine vollständige Betrachtung aller Ausfälle.
- Für eine reale Entscheidung fehlen insbesondere Netzbetreiberdaten zur verfügbaren Leistung, Spannungsregelung, Umschaltzeit und erforderlichen Mindestleistung des Prozesses.

## Reproduktion

Voraussetzung: Python 3.11 und Internetzugang für die Installation sowie den erstmaligen Datenabruf. Das Downloadskript legt das CINELDI-Archiv unter `data/raw/` ab und prüft den SHA-256-Wert aus dem [Manifest](data/cineldi_manifest.json); ein bereits geprüftes Archiv wird wiederverwendet.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -r requirements-docs.txt
.venv/bin/python scripts/download_data.py
.venv/bin/python scripts/reproduce.py
.venv/bin/python scripts/plot_results.py
.venv/bin/python scripts/write_summary.py
.venv/bin/python scripts/write_report.py
.venv/bin/python scripts/verify_delivery.py
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

Die vollständige Rechnung dauerte in einer frischen lokalen Python-3.11-Umgebung rund 11 Minuten. `reproduce.py` erzeugt die 22 Tabellen zunächst in einem temporären Verzeichnis und ruft anschließend automatisch `write_delivery_data.py` auf. Mit `--output-dir` lässt sich das Zielverzeichnis der Tabellen ändern.

Wer nur [decision_table.csv](results/tables/decision_table.csv) und [validation.json](results/data/validation.json) aus vorhandenen Tabellen neu erzeugen möchte, kann `.venv/bin/python scripts/write_delivery_data.py` separat ausführen. Eine erneute Lastflussrechnung ist dafür nicht nötig.

Die schnelle Prüfung dauerte rund 9 Sekunden und bestätigt unter anderem 0,409 / 0,475 / 0,911 / 1,573 MW sowie 0,662 MW. Die Grafiken wurden im Python-3.11-pip-Umfeld erzeugt. Andere Matplotlib-/FreeType-Builds können bei unveränderten Zahlen zu Pixelabweichungen führen.

## Projektstruktur

- [config/](config/) – Annahmen und Solverparameter.
- [data/](data/) – Manifest; `data/raw/` entsteht beim Datenabruf und wird nicht mitveröffentlicht.
- [src/grossverbraucher/](src/grossverbraucher/) und [scripts/](scripts/) – Modell und Ausführung.
- [results/tables/](results/tables/) – Ergebnistabellen; [results/figures/](results/figures/) – Grafiken; [results/reports/](results/reports/) – PDF-Berichte.
- [tests/](tests/) – automatisierte Prüfungen.

## Quellen und Lizenz

Der [CINELDI-Datensatz von Sperstad et al.](https://zenodo.org/records/7703070) ist die Grundlage für das Szenariomodell und die daraus abgeleiteten Tabellen und Abbildungen. Quellen, Modelländerungen und der Geltungsbereich der [MIT-Lizenz für den Projektcode](LICENSE) stehen in [THIRD_PARTY.md](THIRD_PARTY.md).

# Netzanschluss eines Großverbrauchers

*Modellstudie mit Python und pandapower | 22-kV-CINELDI-Referenznetz | Stand 23. Dezember 2026*

![Python 3.11](https://img.shields.io/badge/Python-3.11-blue) ![pandapower 3.2.1](https://img.shields.io/badge/pandapower-3.2.1-orange) ![Code unter MIT](https://img.shields.io/badge/Code-MIT-green)

## Auf einen Blick

**Wie lässt sich ein Industriebetrieb anschließen, der auch bei Ersatzversorgung bis zu 2,5 MW benötigt?**

Für **2,5 MW** braucht der Betrieb in der untersuchten Variante rund **1 km Parallelleitungen** und etwas mehr als **8 MVA** am jeweils aktiven Einspeisepunkt. Im bestehenden Netz sind bei 8 MVA und 1,000 pu in beiden Schaltzuständen rund **0,91 MW** möglich, im Normalbetrieb allein **1,57 MW**.

| Variante | Normalbetrieb | Ersatzversorgung |
| --- | --- | --- |
| Bestehendes Netz bei 8 MVA und 1,000 pu | Bis 1,57 MW | Bis rund 0,91 MW |
| Verstärktes Netz für 2,5 MW Bezug | 8,37 MVA bei 1,020 pu | 8,16 MVA bei 1,000 pu |

Die höhere Lastspitze im Normalbetrieb lässt sich auch ohne Netzausbau nutzen, wenn der Betrieb seinen Bezug auf Anweisung des Netzbetreibers vor der Wiederzuschaltung um bis zu 0,662 MW senken kann.

![Netzausschnitt mit Normaleinspeisung an Knoten 1, Industriebetrieb an Knoten 46 und Ersatzversorgung an Knoten 62](results/figures/netzschema.png)

*Der Industriebetrieb liegt an Knoten 46. Grün markiert sind die Abschnitte, für die eine Parallelleitung untersucht wurde.*

Betrachtet wird nur der Ausfall der Leitung 1–2. Einspeiseleistung, Spannungsband und Lastprofil des Betriebs sind Annahmen.

[Kurzfassung (PDF)](results/reports/Netzanschluss_Grossverbraucher_Kurzfassung_DE.pdf) | [Bericht (PDF)](results/reports/Netzanschluss_Grossverbraucher_Bericht_DE.pdf) | [Methodik](METHODIK.md) | [Quellen](THIRD_PARTY.md)

<details>
<summary>English summary</summary>

In the 22 kV CINELDI reference grid, supplying a 2.5 MW industrial load under both operating conditions requires about 1 km of parallel lines. The reinforcement option requires 8.37 MVA at 1.020 pu in normal operation and 8.16 MVA at 1.000 pu under backup supply.

With the existing lines and 6 MVA available at 1.000 pu, the maximum demand is 0.409 MW in normal operation and 0.475 MW under backup supply. At 8 MVA and the same voltage, the respective limits rise to 1.57 MW and about 0.91 MW. To use the higher peak, the plant must be able to reduce demand by up to 0.662 MW before reconnection. The study covers a single outage with backup supply from bus 62.

</details>

## Fragestellung und Vorgehen

Der geplante Anschluss liegt an Knoten 46 des norwegischen CINELDI-Referenznetzes, das im Normalbetrieb über Knoten 1 versorgt wird. Fällt die Leitung 1–2 aus, übernimmt Knoten 62 nach der Umschaltung die Versorgung.

Für beide Schaltungen berücksichtigt die Studie dieselben 8.760 Stunden des Referenzjahres. CINELDI liefert die 54 Lastprofile des Bestands, während das Profil des neuen Betriebs auf [Annahmen zum Schichtbetrieb](config/study.json) beruht. Für jede Stunde prüft die Rechnung den Leitungsstrom, die verfügbare Scheinleistung und die Knotenspannungen im Band von 0,950 bis 1,050 pu.

## Ergebnisse

### Anschluss ohne Bezugsbegrenzung

Wie hoch die Lastspitze des Betriebs sein darf, hängt vom jeweiligen Schaltzustand ab.

| Verfügbare Einspeiseleistung bei 1,000 pu | Normalbetrieb | Ersatzversorgung | In beiden Zuständen möglich |
| --- | ---: | ---: | ---: |
| 6 MVA | 0,409 MW | 0,475 MW | 0,409 MW |
| 8 MVA | 1,57 MW | 0,91 MW | 0,91 MW |

Bei 6 MVA begrenzt die verfügbare Einspeiseleistung den Bezug in beiden Fällen. Bei 8 MVA ist im Normalbetrieb die Spannung an Knoten 96 maßgebend, während bei Ersatzversorgung die Leitung 59–60 ihre Stromgrenze erreicht. [Daten](results/tables/peak_supply_curve.csv)

### Flexibler Bezug und Begrenzung durch den Netzbetreiber

Würde der Betrieb sein Normalprofil mit 1,57 MW Spitze nach dem Umschalten unverändert beibehalten, käme es in 110 Stunden des Referenzjahres zu Grenzverletzungen. Eine feste Bezugsgrenze von rund 0,91 MW verhindert diese Überschreitungen. [Daten](results/tables/transfer_option.csv)

![Bezugsleistung und höchste Leitungsauslastung am kritischen Tag vor und nach der Anweisung des Netzbetreibers](results/figures/kritischer_tag.png)

*Die obere Grafik vergleicht den angefragten Bedarf mit dem Normalprofil. Die untere zeigt, wie die Begrenzung des Normalprofils die Leitungen entlastet.*

Beim angefragten Profil mit **2,5 MW** Spitze bleiben trotz stündlicher Anpassung des Bezugs rund **556 MWh** ungedeckt, wenn die Ersatzversorgung bei 8 MVA das ganze Jahr über besteht. Die Leistung muss um bis zu 1,59 MW sinken, die längste zusammenhängende Begrenzung dauert 16 Stunden. Pro Ereignis fehlen höchstens 22,0 MWh. [Daten](results/tables/calendar_summary.csv)

### Verstärkung

Die [drei Parallelleitungen](results/tables/parallel_line_lengths.csv) entlasten die Abschnitte 52–53, 58–59 und 59–60. Bei 1,000 pu am Einspeisepunkt tritt im Normalbetrieb trotzdem in 173 Stunden Unterspannung auf. Erst ab rund 1,0066 pu tritt sie nicht mehr auf.

Bei den oben angegebenen Sollwerten von 1,020 und 1,000 pu halten beide Schaltungen die Spannungs- und Stromgrenzen ein. Die benötigten 8,37 und 8,16 MVA umfassen jeweils auch die Bestandslasten. [Ergebnisse der Verstärkung](results/tables/reinforcement_cases.csv)

## Validierung

Das nachgebildete Netz stimmt bei Spannungen, Winkeln und Leistungsflüssen mit der [veröffentlichten Referenzlösung](results/tables/published_comparison.csv) überein. Bei 6,606 MW Einspeisung und 6,407 MW Last ergeben sich 0,199 MW Netzverluste. Für ausgewählte Betriebspunkte bestätigten [86 Nachrechnungen](results/data/validation.json) mit dem Newton-Raphson-Verfahren die Ergebnisse der Fixpunktiteration.

## Grenzen und offene Punkte

Das norwegische CINELDI-Referenznetz bildet keinen realen Netzanschluss in Deutschland ab. Die verfügbaren Einspeiseleistungen von 6 und 8 MVA, das Spannungsband und das Lastprofil des Betriebs sind Modellannahmen.

Die Studie betrachtet nur den Ausfall der Leitung 1–2 und den stationären Zustand nach dem Umschalten. Wie viel Energie bei tatsächlichen Störungen fehlt, hängt von deren Häufigkeit, Zeitpunkt und Dauer ab.

Für eine Anschlussentscheidung müssen Netzbetreiber und Betrieb die verfügbare Leistung, die Spannungsregelung, die Umschaltzeit und die Mindestleistung des Prozesses klären. Der Leistungsfaktor und das Lastprofil beeinflussen ebenfalls, wie viel Leistung der Betrieb beziehen kann.

## Reproduktion

Unter Linux mit Python 3.11 im Projektverzeichnis:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -r requirements-docs.txt
.venv/bin/python scripts/download_data.py
.venv/bin/python scripts/verify_delivery.py
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

`download_data.py` lädt das CINELDI-Archiv beim ersten Aufruf herunter und prüft es anhand des [Manifests](data/cineldi_manifest.json). `verify_delivery.py` rechnet die wichtigsten Ergebnisse in rund 9 Sekunden nach.

Die vollständige Rechnung dauerte lokal rund 11 Minuten:

```bash
.venv/bin/python scripts/reproduce.py
.venv/bin/python scripts/plot_results.py
.venv/bin/python scripts/write_summary.py
.venv/bin/python scripts/write_report.py
```

`reproduce.py` erstellt zunächst 22 Tabellen und leitet daraus die [Entscheidungstabelle](results/tables/decision_table.csv) und die [Validierungsdaten](results/data/validation.json) ab. Mit `--output-dir` lässt sich das Zielverzeichnis der Tabellen ändern. Wer nur die beiden abgeleiteten Dateien benötigt, kann mit `.venv/bin/python scripts/write_delivery_data.py` die vorhandenen Tabellen auswerten.

## Projektstruktur

```text
config/                Parameter der Studie
data/                  Manifest des CINELDI-Archivs (Rohdaten unter data/raw/)
src/grossverbraucher/  Netzmodell, Bezugsgrenzen und Auswertung
scripts/               Berechnung, Grafiken, Berichte, Prüfung
tests/                 Automatisierte Tests
results/
  tables/              Ergebnistabellen
  data/                Validierungsdaten
  figures/             Grafiken
  reports/             Kurzfassung und Bericht
```

## Quellen und Lizenz

Der [CINELDI-Datensatz von Sperstad et al.](https://zenodo.org/records/7703070) ist die Grundlage für das Szenariomodell und die daraus abgeleiteten Tabellen und Abbildungen. Quellen, Modelländerungen und der Geltungsbereich der [MIT-Lizenz für den Projektcode](LICENSE) stehen in [THIRD_PARTY.md](THIRD_PARTY.md).

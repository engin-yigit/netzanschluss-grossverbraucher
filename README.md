# Netzanschluss eines Großverbrauchers

*Modellstudie mit Python und pandapower im 22-kV-CINELDI-Referenznetz*

![Python 3.11](https://img.shields.io/badge/Python-3.11-blue) ![pandapower 3.2.1](https://img.shields.io/badge/pandapower-3.2.1-blue) ![Lizenz MIT](https://img.shields.io/badge/Code-MIT-green)

## Auf einen Blick

**Frage.** Wie lässt sich ein Industrieverbraucher mit 2,5 MW angefragter Anschlussleistung unter den untersuchten Netzannahmen anschließen?

**Ergebnis im Modell.** Die angefragte Profilspitze von 2,5 MW ist ohne Netzverstärkung und ohne Bezugsbegrenzung unter den untersuchten Bedingungen nicht möglich. Bei angenommenen 8 MVA sind gemeinsam für Normalbetrieb und ausgewählten Ersatzversorgungsfall 0,911 MW ohne Bezugsbegrenzung möglich. Das Betreiberkommando erlaubt im Normalbetrieb 1,573 MW und reduziert im Ersatzfall um höchstens 0,662 MW. Die Verstärkung von 1,014 km ermöglicht im Modell 2,5 MW bei verfügbarer Einspeiseleistung von 8,37 MVA im Normalbetrieb und 8,16 MVA im Ersatzfall unter den jeweils untersuchten Spannungseinstellungen.

| Kennzahl | Wert | Bedeutung |
| --- | --- | --- |
| Normalbetrieb, 6 MVA | **0,409 MW** | Profilspitze ohne Bezugsbegrenzung |
| Ausgewählter Ersatzversorgungsfall, 8 MVA | **0,911 MW** | Profilspitze ohne Bezugsbegrenzung |
| Betreiberkommando, 8 MVA | **0,662 MW** | maximale Reduzierung des auf 1,573 MW ausgelegten Profils |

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

### Flexible und betreiberseitige Begrenzung

Für das untersuchte 2,5-MW-Profil ergeben sich bei 8 MVA im ausgewählten Ersatzversorgungsfall und der stundengenauen technischen Referenz 556,32 MWh nicht gedeckte Energie, wenn diese Ersatzversorgung für jede Stunde des Referenzjahres angenommen würde; es ist kein tatsächlicher jährlicher Ausfallwert. [Daten](results/tables/review_calendar_summary.csv) Das Betreiberkommando bezieht sich auf ein Profil mit 1,573 MW Spitze und begrenzt dieses um höchstens 0,662 MW. [Daten](results/tables/delivery_transfer_option.csv)

### Verstärkung

Die Verstärkungsvariante betrifft die Leitungen 52–53, 58–59 und 59–60 mit zusammen 1,014 km. [Daten](results/tables/delivery_line_lengths.csv) Weitere Bedingungen stehen im [Bericht](results/reports/Netzanschluss_Grossverbraucher_Bericht_DE.pdf).

## Validierung

Die Referenzlastflusslösung wird mit der veröffentlichten Lösung verglichen. Handrechnung der Wirkleistungsbilanz: 6,605693 MW Einspeisung − 6,407177 MW Last = 0,198516 MW Verluste; dies stimmt gerundet mit dem gespeicherten Verlust überein. [Daten](results/tables/published_comparison.csv) Die zeitabhängigen Berechnungen verwenden eine Fixpunktiteration; 86 kritische Fälle wurden mit pandapower und Newton–Raphson erneut gelöst. `verify_delivery.py` prüft Ergebnisse, erneut gelöste Fälle und interne Dokumentationslinks; die Testsuite enthält 17 Tests.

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
.venv/bin/python scripts/write_delivery_data.py
.venv/bin/python scripts/plot_results.py
.venv/bin/python scripts/write_summary.py
.venv/bin/python scripts/write_report.py
.venv/bin/python scripts/verify_delivery.py
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

Die vollständige Rechnung dauerte in einem sauberen lokalen Python-3.11-Umfeld rund 11 Minuten; `reproduce.py` erzeugt die 22 Tabellen zunächst isoliert und ergänzt danach die abgeleiteten Dateien mit `write_delivery_data.py`. Das Skript kann auch ohne erneute Lastflussrechnung aus bestehenden Tabellen [decision_table.csv](results/tables/decision_table.csv) und [validation.json](results/data/validation.json) erzeugen. Mit `--output-dir` kann ein anderes Tabellenziel gewählt werden. Die schnelle Prüfung dauerte dort rund 9 Sekunden und bestätigt unter anderem 0,409 / 0,475 / 0,911 / 1,573 MW sowie 0,662 MW. Die Grafiken wurden im Python-3.11-pip-Umfeld erzeugt; andere Matplotlib-/FreeType-Builds können bei unveränderten Zahlen zu Pixelabweichungen führen.

## Projektstruktur

- [config/](config/) – Annahmen und Solverparameter.
- [data/](data/) – Manifest; `data/raw/` entsteht beim Datenabruf und wird nicht mitveröffentlicht.
- [src/grossverbraucher/](src/grossverbraucher/) und [scripts/](scripts/) – Modell und Ausführung.
- [results/tables/](results/tables/) – Ergebnistabellen; [results/figures/](results/figures/) – Grafiken; [results/reports/](results/reports/) – PDF-Berichte.
- [tests/](tests/) – automatisierte Prüfungen.

## Quellen und Lizenz

Die Datengrundlage ist der [CINELDI-Datensatz auf Zenodo](https://zenodo.org/records/7703070); ergänzende Veröffentlichungen und Nutzungsbedingungen stehen in [THIRD_PARTY.md](THIRD_PARTY.md). Die [MIT-Lizenz](LICENSE) gilt ausschließlich für den Projektcode; Fremddaten und externe Veröffentlichungen behalten ihre eigenen Rechte.

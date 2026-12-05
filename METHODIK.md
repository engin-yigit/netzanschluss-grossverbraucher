# Methodik

Stand: 01.12.2026

Die Modellstudie untersucht einen Verbraucher in einem 22-kV-Referenznetz für den Normalbetrieb und einen ausgewählten Ersatzversorgungsfall. Parameter und Annahmen stehen in [config/study.json](config/study.json); die Referenzdaten sind über das [Manifest](data/cineldi_manifest.json) dokumentiert.

| Eingabe | Verarbeitung | Ausgabe |
| --- | --- | --- |
| Manifest, Zenodo | `scripts/download_data.py`: Archiv herunterladen und SHA-256 prüfen | `data/raw/` mit dem unveränderten CINELDI-Archiv |
| Archiv, Konfiguration | `grossverbraucher.baseline`: Referenzmodell und veröffentlichte Lastflusslösung vergleichen | `hourly_baseline.csv`, `published_comparison.csv` und `source_sensitivity.csv` |
| Referenznetz, Konfiguration, Basisfall | `grossverbraucher.connection_options`: Anschlussoptionen und Zeitreihen | `connection_*.csv` und `connection_hourly.csv.gz` |
| Referenznetz, Konfiguration, Anschlussoptionen | `grossverbraucher.engineering_review`: Sensitivitäten, Nachrechnung und Verstärkung | `review_sensitivity.csv`, `review_source_curve.csv`, `review_fresh_solutions.csv`, `review_reinforcement*.csv` |
| Daten, Konfiguration, Anschlussoptionen | `grossverbraucher.operating_plan`: kalenderbasierter Plan und Monatsprüfung | `review_calendar_*.csv` und `review_calendar_hourly.csv.gz` |
| Daten, Konfiguration, Optionen | `grossverbraucher.transfer_option`: Betreiberkommando und Leitungslängen | `delivery_*.csv` und `delivery_transfer_hourly.csv.gz` |
| Ergebnistabellen, Konfiguration und Testsuite | [scripts/write_delivery_data.py](scripts/write_delivery_data.py): vorhandene Ergebnisse zusammenstellen | [decision_table.csv](results/tables/decision_table.csv), [validation.json](results/data/validation.json) |
| Tabellen, Konfiguration; Archiv für Topologieprüfung | [scripts/plot_results.py](scripts/plot_results.py) | [results/figures/](results/figures/) |
| Tabellen, Konfiguration und Grafiken | [scripts/write_summary.py](scripts/write_summary.py), [scripts/write_report.py](scripts/write_report.py) | [results/reports/](results/reports/) |

[scripts/reproduce.py](scripts/reproduce.py) führt die fünf Rechenmodule in dieser Reihenfolge in einem leeren temporären Ergebnisverzeichnis aus und schreibt die 22 Tabellen nach erfolgreichem Abschluss nach [results/tables/](results/tables/); danach erzeugt es die beiden abgeleiteten Dateien. Diagramme und Berichte werden anschließend gesondert erstellt; die Grafikberechnung startet keine Lastflussrechnung. Für bytegleiche PDF-Ausgaben am selben Tag verwendet die Standardausführung einen PDF-Erstellungszeitstempel auf Tagesbeginn UTC; der Fuß nennt das tatsächliche Erstellungsdatum.

Die Zeitreihenrechnung nutzt eine Fixpunktiteration. Kritische Betriebspunkte werden unabhängig mit pandapower und dem Newton–Raphson-Verfahren nachgerechnet. [scripts/verify_delivery.py](scripts/verify_delivery.py) prüft Dateien, Modellresultate und interne Links; [tests/](tests/) ergänzt die Prüfung. Der kalenderbasierte Plan wird auf demselben Referenzjahr geprüft. Im Test mit ausgelassenem Monat treten unter anderem bei 8 MVA im ausgewählten Ersatzversorgungsfall drei Stunden mit Grenzwertverletzung auf; ein unabhängiges weiteres Jahr liegt nicht vor.

Die Quellkapazitäten, Spannungsband und Industrieverbrauchsprofil sind Szenarioannahmen und keine Betreiberangaben. Die Energie des Ersatzversorgungsfalls ist bei angenommener ganzjähriger Anwendung berechnet und beschreibt keinen tatsächlichen jährlichen Ausfall. Das Netz ist ein norwegisches Referenznetz; die Übertragbarkeit auf einen konkreten deutschen Anschluss muss gesondert geklärt werden.

Ein Notebook wird nicht benötigt: Die Schritte sind als ausführbare Skripte dokumentiert. Numba und llvmlite sind für die Ausführung wie in der Referenzumgebung festgelegt. Eine separate Constraints-Datei wird nicht verwendet; direkte Abhängigkeiten sind in [requirements.txt](requirements.txt) und [requirements-docs.txt](requirements-docs.txt) festgelegt, transitive Abhängigkeiten sind dadurch nicht vollständig eingefroren. Die Grafiken wurden im Python-3.11-pip-Umfeld erzeugt; andere Matplotlib-/FreeType-Builds können bei unveränderten Zahlen zu Pixelabweichungen führen.

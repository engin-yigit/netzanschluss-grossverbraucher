# Methodik

Stand: 10.12.2026

Die Studie vergleicht den Bezug eines Industriebetriebs an Knoten 46 im Normalbetrieb und bei Ersatzversorgung über Knoten 62. Damit sich der Einfluss der Schaltung getrennt beurteilen lässt, liegen beiden Fällen dieselben stündlichen Lastprofile zugrunde. Die [Modellparameter](config/study.json) beschreiben den Industriebetrieb und die Netzgrenzen, das [Manifest](data/cineldi_manifest.json) dokumentiert die Referenzdaten.

## Berechnung der Bezugsgrenzen

Zunächst wird geprüft, ob das Netz die vorhandenen Lasten ohne den neuen Betrieb versorgen kann. Verletzt bereits der Bestand eine Grenze, wird dieser Fall getrennt von einer Einschränkung des neuen Verbrauchers ausgewiesen.

Für einen festen Anschluss wird das Zweischichtprofil so weit skaliert, dass in jeder Stunde die Spannungs-, Strom- und Einspeisegrenzen eingehalten werden. Der kleinere der beiden Spitzenwerte bestimmt, welches Profil in beiden Schaltungen ohne Eingriff möglich ist. Bei 8 MVA und 1,000 pu sind das rund 0,91 MW, während im Normalbetrieb allein 1,57 MW möglich sind.

Beim flexiblen Bezug bestimmt eine Intervallsuche für jede Stunde, welchen Anteil des Bedarfsprofils mit 2,5 MW Spitze das Netz decken kann. Ein zweiter Ansatz fasst die Stunden nach Jahreszeit und Tageszeit zu festen Zeitfenstern zusammen. Bei der Begrenzung durch den Netzbetreiber (in den Tabellen „Betreiberkommando“) nutzt der Betrieb das zulässige Normalprofil und senkt seinen Bezug erst vor der Wiederzuschaltung auf einen festen Höchstwert.

Die stündliche Anschlussrechnung verwendet das Newton-Raphson-Verfahren in pandapower. Für den Vergleich von Einspeiseleistung, Spannung, Blindleistungsbedarf und Netzverstärkung löst eine Fixpunktiteration den Lastfluss über das Referenzjahr.

## Eingaben und Ergebnisse

| Eingabe | Verarbeitung | Ausgabe |
| --- | --- | --- |
| [Manifest](data/cineldi_manifest.json) und Zenodo | [Referenzdaten abrufen](scripts/download_data.py) | Unverändertes CINELDI-Archiv unter `data/raw/` |
| Archiv und Modellparameter | `grossverbraucher.baseline` vergleicht das Netz mit der veröffentlichten Lösung. | [Basislast](results/tables/hourly_baseline.csv), [Referenzvergleich](results/tables/published_comparison.csv), [Einspeisung](results/tables/source_sensitivity.csv) |
| Referenznetz, Modellparameter und Basisfall | `grossverbraucher.connection_options` bestimmt die stündlichen Bezugsgrenzen. | [Anschlussoptionen](results/tables/connection_summary.csv), [Zeitreihen](results/tables/connection_hourly.csv.gz) |
| Referenznetz, Modellparameter und Anschlussoptionen | `grossverbraucher.scenario_analysis` untersucht die Sensitivitäten und die Netzverstärkung. | [Sensitivitäten](results/tables/peak_sensitivity.csv), [Profilspitzen](results/tables/peak_supply_curve.csv), [Nachrechnung](results/tables/nr_check_scenarios.csv), [Verstärkung](results/tables/reinforcement_cases.csv), [Leitungsströme](results/tables/reinforcement_lines.csv) |
| Stundenwerte und Anschlussoptionen | `grossverbraucher.operating_plan` leitet den Kalenderplan ab und prüft ihn monatsweise. | [Kalendervergleich](results/tables/calendar_summary.csv), [Stundenwerte](results/tables/calendar_hourly.csv.gz) |
| Betriebszustände und Bezugsgrenzen | `grossverbraucher.transfer_option` ermittelt den Eingriff bei Ersatzversorgung und die Länge der Parallelleitungen. | [Begrenzung durch den Netzbetreiber](results/tables/transfer_option.csv), [Stundenwerte](results/tables/transfer_hourly.csv.gz), [Leitungslängen](results/tables/parallel_line_lengths.csv) |
| Tabellen, Konfiguration und Tests | [Ergebnisse zusammenstellen](scripts/write_delivery_data.py) | [Entscheidungstabelle](results/tables/decision_table.csv), [Validierungsdaten](results/data/validation.json) |
| Tabellen, Konfiguration und Netzarchiv | [Netztopologie prüfen und Grafiken erstellen](scripts/plot_results.py) | [Grafiken](results/figures/) |
| Tabellen, Konfiguration und Grafiken | [Kurzfassung](scripts/write_summary.py) und [Bericht](scripts/write_report.py) erstellen | [PDF-Berichte](results/reports/) |

## Reproduktion

[Das Hauptskript](scripts/reproduce.py) führt die fünf Rechenmodule in der angegebenen Reihenfolge aus. Es übernimmt die 22 Tabellen aus einem temporären Verzeichnis in den [Ergebnisordner](results/tables/) und erzeugt daraus die Entscheidungstabelle und die Validierungsdaten. Die Skripte für Grafiken und Berichte verwenden die gespeicherten Ergebnisse, ohne die Lastflüsse erneut zu berechnen.

Für die [Berechnung](requirements.txt) und die [Berichtserstellung](requirements-docs.txt) sind die Versionen der direkt benötigten Pakete festgelegt, während indirekte Abhängigkeiten variieren können. Die [Anleitung](README.md#reproduktion) enthält alle Befehle für die Installation und die Auswertung.

## Validierung

Die berechneten Knotenspannungen, Winkel und Leistungsflüsse stimmen mit der veröffentlichten CINELDI-Lösung überein. Für ausgewählte Betriebspunkte bestätigen 86 Nachrechnungen mit neu aufgebauten pandapower-Netzen und Newton-Raphson die Ergebnisse der Fixpunktiteration. Zwei Handrechnungen bestätigen die Auslastung der Leitung 59–60 und die Wirkleistungsbilanz. Die [Kurzprüfung](scripts/verify_delivery.py) und die [Tests](tests/) prüfen außerdem die kritischen Stunden der festen Profile, die Begrenzung durch den Netzbetreiber bei 8 MVA, die Netzverstärkung und die Verweise auf die Ergebnisse.

## Grenzen

Die verfügbare Scheinleistung, das Spannungsband und das Lastprofil des Industriebetriebs sind Annahmen für das norwegische Referenznetz. Ob sie auf einen konkreten Anschluss in Deutschland zutreffen, muss der Netzbetreiber anhand der örtlichen Daten beurteilen.

Der Kalenderplan beruht auf einem einzigen Referenzjahr. Zur Prüfung wird für jeden Monat ein eigener Plan aus den übrigen elf Monaten abgeleitet. Bei Anwendung auf die jeweils ausgelassenen Monate überschreitet der Leitungsstrom bei 8 MVA im Ersatzfall in insgesamt drei Stunden den Grenzwert. Die Energiesumme bei ganzjährig angenommener Ersatzversorgung zeigt, wie stark sich der Bezug einschränken würde. Sie erlaubt keine Prognose der jährlichen Ausfallenergie.

# Drittquellen und Nutzungsbedingungen

Stand: 10.12.2026

| Quelle | Version/Abruf | Lizenz | Verwendung im Projekt | Nachweis |
| --- | --- | --- | --- | --- |
| Sperstad et al., „Reference data set for a Norwegian medium voltage power distribution system“, Data in Brief 47, 109025 (2023) | Veröffentlicht 2023; Abruf 06.12.2026 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), wie im veröffentlichten Artikel angegeben; Quelle verlinkt und sinngemäß ausgewertet. | Beschreibung des Referenznetzes und der Datenbasis. | [DOI](https://doi.org/10.1016/j.dib.2023.109025) |
| Sperstad et al., [CINELDI MV reference system](https://zenodo.org/records/7703070) (Zenodo) | Version 2023-03-06 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): Namensnennung, Lizenzverweis und Kennzeichnung von Änderungen erforderlich. Das Archiv wird separat geladen. | Netz- und Lastdaten sowie veröffentlichte Lastflusslösung. | [Manifest](data/cineldi_manifest.json) mit Version und SHA-256 |
| SINTEF, [CINELDI report 05:2024](https://www.sintef.no/globalassets/project/cineldi/cineldi-report_5-2024-wp6_case-study.pdf) | Report 05:2024; Abruf 06.12.2026 | Keine freie Lizenz für die Weiterverbreitung überprüft; nur verlinkt und sinngemäß ausgewertet. | Fachlicher Kontext zur Fallstudie. | Nur verlinkt; keine Kopie im Repository |
| Netze BW, [Flexible Netzanschlussvereinbarung](https://www.netze-bw.de/netzanschluss/flexible-netzanschlussvereinbarung) | Webseite; Abruf 06.12.2026 | Keine freie Lizenz für eine Weiterverbreitung angegeben; nur verlinkt und sinngemäß ausgewertet. | Praxisbezug flexibler Netzanschlüsse; keine Anwendung fremder Vertragsbedingungen als Modellannahme. | Nur verlinkt; keine Kopie im Repository |

Für die Modellstudie wurden die CINELDI-Netzdaten in ein pandapower-Modell übertragen und die vorhandenen Lastprofile den Netzknoten zugeordnet. Ergänzt wurden ein synthetischer Industrieverbraucher, eine ausgewählte Ersatzschaltung und Szenarien mit alternativen Einspeisegrenzen, Spannungen und Parallelleitungen. Die Tabellen und Grafiken stellen die daraus berechneten Szenarioergebnisse dar. Das separat bezogene Quellarchiv bleibt unverändert. [CINELDI-Quelle](https://zenodo.org/records/7703070) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Die [MIT-Lizenz](LICENSE) gilt für den eigenen Projektcode. Für eigene Berichte, Abbildungen, Ergebnistabellen und Begleittexte wird hier keine gesonderte Lizenz erteilt. Rechte aus den jeweiligen Quelllizenzen, insbesondere CC BY 4.0 für CINELDI-Material, bleiben unberührt.

"""Create German study reports from the verified result tables."""
import csv
import json
import os
from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_CEILING
from importlib.util import find_spec
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "results" / "tables"
FIGURES = ROOT / "results" / "figures"
WIDTH = 174 * mm
TEXT = colors.HexColor("#183545")
HEAD = colors.HexColor("#1F4E79")
REFERENCE = colors.HexColor("#526773")
TEAL = colors.HexColor("#17687b")
GRID = colors.HexColor("#e1e8eb")
GREEN = colors.HexColor("#16704a")
LIGHT = colors.HexColor("#f2f6f7")
REPORT_TITLE = "Netzanschluss eines Großverbrauchers"


def read(name):
    with (TABLES / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def one(rows, **filters):
    matches = [r for r in rows if all(r[k] == str(v) for k, v in filters.items())]
    if len(matches) != 1:
        raise ValueError(f"Expected one row for {filters}, found {len(matches)}")
    return matches[0]


def german(number, decimals=0):
    return f"{Decimal(str(number)):,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def ceil_mva(number):
    return german(Decimal(number).quantize(Decimal(".01"), rounding=ROUND_CEILING), 2)


def scientific(number):
    mantissa, exponent = f"{float(number):.2e}".split("e")
    return f"{mantissa.replace('.', ',')} · 10<super>{int(exponent)}</super>"


class Study:
    def __init__(self):
        self.config = json.loads((ROOT / "config" / "study.json").read_text())
        self.network = self.config["network"]
        self.demand = self.config["demand"]
        self.sources = self.config["sources"]
        self.normal = "normal"
        self.backup = f"backup_{self.network['selected_backup']}"
        self.cap_low, self.cap_high = map(str, self.sources["capacity_cases_mva"])
        # CSV serializes integral source capacities and voltages without trailing decimals.
        self.cap_low = str(Decimal(self.cap_low).normalize())
        self.cap_high = str(Decimal(self.cap_high).normalize())
        self.curves = read("review_source_curve.csv")
        self.sens = read("review_sensitivity.csv")
        self.transfer = read("delivery_transfer_option.csv")
        self.reinforcement = read("review_reinforcement.csv")
        self.lines = read("review_reinforcement_lines.csv")
        self.lengths = read("delivery_line_lengths.csv")
        self.calendar = read("review_calendar_summary.csv")
        self.published = read("published_comparison.csv")[0]
        self.fresh = sum(len(read(n)) for n in ("review_fresh_solutions.csv", "review_calendar_audit.csv",
                                                "delivery_transfer_audit.csv"))
        self.baseline = read("hourly_baseline.csv")
        self.year_hours = sum(1 for r in self.baseline if r["case"] == self.normal)
        self.cap = {c: {state: one(self.curves, case=state, source_cap_mva=c)
                        for state in (self.normal, self.backup)} for c in (self.cap_low, self.cap_high)}
        self.command = one(self.transfer, source_cap_mva=self.cap_high)
        self.command_low = one(self.transfer, source_cap_mva=self.cap_low)
        self.joint = one(self.calendar, case=self.backup, source_cap_mva=self.cap_high, plan="joint_hourly_reference")
        self.fitted = one(self.calendar, case=self.backup, source_cap_mva=self.cap_high, plan="calendar_fitted")
        self.holdout = one(self.calendar, case=self.backup, source_cap_mva=self.cap_high, plan="calendar_month_held_out")
        self.package = "|".join(r["line"] for r in self.lengths)
        self.package_n = one(self.reinforcement, case=self.normal, source_vm_pu=str(self.sources["voltage_cases_pu"][-1]),
                             parallel_lines=self.package)
        self.package_b = one(self.reinforcement, case=self.backup, source_vm_pu="1", parallel_lines=self.package)
        self.max_reduction = self.command["max_reduction_mw"]
        self.total_length = sum(Decimal(r["length_km"]) for r in self.lengths)
        self.line = one(self.lines, parallel_lines="none", line=self.cap[self.cap_high][self.backup]["internal_limit"].split(":", 1)[1])
        self.low_voltage = one(self.sens, case=self.normal, source_cap_mva=self.cap_high, variant="voltage_low")
        self.under5_n = one(self.curves, case=self.normal, source_cap_mva=str(Decimal(str(self.sources["stress_capacity_mva"])).normalize()))
        self.under5_b = one(self.curves, case=self.backup, source_cap_mva=str(Decimal(str(self.sources["stress_capacity_mva"])).normalize()))

    def firm(self, cap, state):
        return german(self.cap[cap][state]["firm_mw"], 3)

    def sensitivity(self, variant, state):
        return one(self.sens, case=state, source_cap_mva=self.cap_high, variant=variant)


def fonts(font_dir=None):
    if font_dir is None:
        spec = find_spec("matplotlib")
        if spec is None:
            raise ValueError("Install matplotlib or provide --font-dir")
        font_dir = Path(spec.origin).parent / "mpl-data" / "fonts" / "ttf"
    font_dir = Path(font_dir)
    pdfmetrics.registerFont(TTFont("DejaVu", str(font_dir / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(font_dir / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold")


class PageCounter(Canvas):
    def __init__(self, *args, report_type, **kwargs):
        # A stable timestamp for the report date makes repeated same-day builds identical.
        previous_epoch = os.environ.get("SOURCE_DATE_EPOCH")
        if previous_epoch is None:
            midnight = datetime.combine(date.today(), time.min, tzinfo=timezone.utc)
            os.environ["SOURCE_DATE_EPOCH"] = str(int(midnight.timestamp()))
        try:
            super().__init__(*args, **kwargs)
        finally:
            if previous_epoch is None:
                del os.environ["SOURCE_DATE_EPOCH"]
        self.saved_states = []
        self.report_type = report_type

    def showPage(self):
        self.saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self.saved_states)
        for state in self.saved_states:
            self.__dict__.update(state)
            self.setStrokeColor(GRID)
            self.line(18 * mm, 15.2 * mm, 192 * mm, 15.2 * mm)
            self.setFillColor(REFERENCE)
            self.setFont("DejaVu", 7.1)
            footer = f"{REPORT_TITLE} | {self.report_type} | Stand {date.today():%d.%m.%Y} | Seite {self._pageNumber}/{total}"
            self.drawString(18 * mm, 10.3 * mm, footer)
            Canvas.showPage(self)
        Canvas.save(self)


class Builder:
    def __init__(self):
        self.story = []
        self.table_no = 0
        self.figure_no = 0
        self.styles = {
            "title": ParagraphStyle("title", fontName="DejaVu-Bold", fontSize=20, leading=24, textColor=HEAD, spaceAfter=9),
            "chapter": ParagraphStyle("chapter", fontName="DejaVu-Bold", fontSize=17, leading=21, textColor=HEAD, spaceAfter=9),
            "heading": ParagraphStyle("heading", fontName="DejaVu-Bold", fontSize=11.5, leading=14, textColor=HEAD, spaceBefore=8, spaceAfter=5),
            "body": ParagraphStyle("body", fontName="DejaVu", fontSize=9.7, leading=13.4, textColor=TEXT, spaceAfter=7),
            "small": ParagraphStyle("small", fontName="DejaVu", fontSize=8.2, leading=11, textColor=REFERENCE, spaceAfter=5),
            "cell": ParagraphStyle("cell", fontName="DejaVu", fontSize=8.5, leading=11, textColor=TEXT),
            "cellhead": ParagraphStyle("cellhead", fontName="DejaVu-Bold", fontSize=8.3, leading=10.5, textColor=colors.white),
            "callout": ParagraphStyle("callout", fontName="DejaVu", fontSize=9.7, leading=14, textColor=TEXT),
        }

    def p(self, text, style="body"):
        self.story.append(Paragraph(text, self.styles[style]))

    def page(self):
        self.story.append(PageBreak())

    def table(self, caption, headers, rows, widths):
        self.table_no += 1
        self.p(f"Tabelle {self.table_no}: {caption}", "small")
        cells = [[Paragraph(str(s), self.styles["cellhead"]) for s in headers]]
        cells.extend([[Paragraph(str(s), self.styles["cell"]) for s in row] for row in rows])
        table = Table(cells, colWidths=[WIDTH * width for width in widths], repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), REFERENCE),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LIGHT, colors.white]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, -1), (-1, -1), .5, GRID),
        ]))
        self.story.extend([table, Spacer(1, 5)])

    def figure(self, path, height, caption):
        self.figure_no += 1
        self.story.append(Image(str(FIGURES / path), width=WIDTH, height=height * mm))
        self.p(f"Abbildung {self.figure_no}: {caption}", "small")

    def callout(self, text):
        cell = Paragraph(text, self.styles["callout"])
        box = Table([[cell]], colWidths=[WIDTH], hAlign="LEFT")
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                                 ("LINEBEFORE", (0, 0), (0, 0), 3, TEAL),
                                 ("TOPPADDING", (0, 0), (-1, -1), 9),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
        self.story.extend([box, Spacer(1, 6)])

    def build(self, output, report_type):
        doc = SimpleDocTemplate(str(output), pagesize=(210 * mm, 297 * mm), leftMargin=18 * mm,
                                rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=21 * mm,
                                author="Engin Yiğit", title=f"{REPORT_TITLE} - {report_type}",
                                subject="Modellstudie mit ausgewähltem Ersatzversorgungsfall",
                                creator="P3-Berichtsgenerator mit ReportLab")
        doc.build(self.story, canvasmaker=lambda *args, **kwargs: PageCounter(*args, report_type=report_type, **kwargs))


def source_link(name):
    return f'<link href="https://zenodo.org/records/7703070" color="#17687b">{name}</link>'


def data_sources(builder):
    builder.p("Ergebnisdateien unter results/tables", "heading")
    builder.p("review_source_curve.csv · delivery_transfer_option.csv · review_reinforcement.csv · "
              "delivery_line_lengths.csv · review_calendar_summary.csv · review_reinforcement_lines.csv · "
              "published_comparison.csv · review_sensitivity.csv · hourly_baseline.csv", "small")
    builder.p('CINELDI-Referenzdaten von Sperstad et al. (' + source_link("Zenodo, Version 2023-03-06") +
              ', <link href="https://creativecommons.org/licenses/by/4.0/" color="#17687b">CC BY 4.0</link>). '
              'Im Modell um Industrieverbrauch, Ersatzschaltung und Netzvarianten ergänzt. '
              'Weitere Quellen' +
              ' · <link href="https://doi.org/10.1016/j.dib.2023.109025" color="#17687b">Datenartikel</link> · '
              '<link href="https://www.sintef.no/globalassets/project/cineldi/cineldi-report_5-2024-wp6_case-study.pdf" color="#17687b">SINTEF 05:2024</link> · '
              '<link href="https://www.netze-bw.de/netzanschluss/flexible-netzanschlussvereinbarung" color="#17687b">Netze BW, flexibler Netzanschluss</link>.', "small")


def assumptions(study):
    n, d, s = study.network, study.demand, study.sources
    return [
        ("Referenznetz / Referenzdaten", f"CINELDI, {german(n['nominal_kv'], 0)} kV. Anonymisiertes Verteilnetz und zugeordnete Referenzlastprofile.", "data/cineldi_<br/>manifest.json"),
        ("Szenario", f"Industrieverbraucher an Knoten {n['site_bus']}, Zweischichtprofil mit {german(d['request_mw'], 1)} MW Spitze.", "config/study.json"),
        ("Szenario", f"Normalversorgung über Knoten {n['main_bus']}. Ausfall der Leitung {n['main_line'][0]}–{n['main_line'][1]} mit Ersatzversorgung über Knoten {n['selected_backup']}.", "config/study.json"),
        ("Annahme", f"Verfügbare Einspeiseleistung {german(s['capacity_cases_mva'][0], 0)} / {german(s['capacity_cases_mva'][1], 0)} MVA. Referenzspannung {german(s['reference_vm_pu'], 2)} pu.", "config/study.json"),
        ("Referenzdaten / Annahme", f"Spannungsband {german(n['voltage_min_pu'], 2)}–{german(n['voltage_max_pu'], 2)} pu. Anlagenleistung mit cos φ {german(d['site_pf'], 2)} induktiv.", "config/study.json"),
    ]


def firm_table(study):
    return [[f"{german(cap,0)} MVA", f"{study.firm(cap, study.normal)} MW", f"{study.firm(cap, study.backup)} MW",
             f"{german(min(Decimal(study.cap[cap][study.normal]['firm_mw']), Decimal(study.cap[cap][study.backup]['firm_mw'])), 3)} MW"]
            for cap in (study.cap_low, study.cap_high)]


def options(study):
    c = study.command
    supply = german(study.cap_high)
    normal_v = german(study.package_n["source_vm_pu"], 3)
    backup_v = german(study.package_b["source_vm_pu"], 3)
    return [
        ("Fester Anschluss",
         f"Gemeinsame Profilspitze bei {supply} MVA und Referenzspannung "
         f"{study.firm(study.cap_high,study.backup)} MW.", "review_source_curve.csv"),
        ("Betreiber-<br/>kommando",
         f"Bei {supply} MVA beträgt die Spitze des Normalprofils {german(c['normal_firm_peak_mw'],3)} MW. Ersatzgrenze "
         f"{german(c['transfer_allowable_ceiling_mw'],3)} MW. Maximale Leistungsreduzierung "
         f"gegenüber diesem Profil {german(c['max_reduction_mw'],3)} MW.", "delivery_transfer_<br/>option.csv"),
        ("Flexibler Bezug",
         f"Bei {supply} MVA bleiben {german(study.joint['unserved_mwh'],2)} MWh nicht gedeckt. Szenario mit "
         f"{german(study.demand['request_mw'],1)} MW Bedarfsspitze und stündlicher Begrenzung. "
         "Der ausgewählte Ersatzfall wird für das ganze Referenzjahr unterstellt.", "review_calendar_<br/>summary.csv"),
        ("Netzverstärkung",
         f"Für {german(study.demand['request_mw'],1)} MW im Modell. Parallelkreise "
         f"{', '.join(r['line'] for r in study.lengths)}, insgesamt {german(study.total_length,3)} km. "
         f"Normal {normal_v} pu und {ceil_mva(study.package_n['required_source_mva'])} MVA. "
         f"Ersatz {backup_v} pu und {ceil_mva(study.package_b['required_source_mva'])} MVA.",
         "review_reinforcement.csv<br/>delivery_line_lengths.csv"),
    ]


def make_summary(s, b):
    n,d=s.network,s.demand
    b.p(REPORT_TITLE, "title")
    b.p("Modellstudie im CINELDI-Referenznetz mit pandapower", "small")
    b.p("Kernbefund", "heading")
    b.callout(f"Im Modell ermöglicht die Annahme von {german(s.cap_high,0)} MVA verfügbarer Leistung bei Referenzspannung "
              f"ein Profil mit {s.firm(s.cap_high,s.backup)} MW Spitze in beiden untersuchten Zuständen ohne "
              f"Bezugsbegrenzung. Das im Normalbetrieb mögliche Profil mit "
              f"{german(s.command['normal_firm_peak_mw'],3)} MW wird im ausgewählten Ersatzversorgungsfall "
              f"auf {german(s.command['transfer_allowable_ceiling_mw'],3)} MW begrenzt.")
    b.p("Planungsfrage", "heading")
    b.p("Wie viel Leistung kann ein industrieller Großverbraucher beziehen und welche Betriebs- oder "
        "Netzmaßnahmen ermöglichen den Anschluss im Normalbetrieb und im ausgewählten Ersatzversorgungsfall?")
    b.p("Modell und Datenbasis", "heading")
    b.table("Datenbasis und Szenario", ["Einordnung", "Daten und Annahmen", "Nachweis"], assumptions(s), [.24,.51,.25])
    b.figure("netzschema.png", 50, "Referenznetz und ausgewählter Ersatzversorgungsfall. Grüne Linien markieren geprüfte Parallelkreise.")
    b.page()

    b.p("Entscheidung im Überblick", "chapter")
    b.p(f"Das Referenzjahr umfasst je Zustand {german(s.year_hours)} Stunden. Die Profilspitzen gelten "
        f"bei {german(s.sources['reference_vm_pu'],2)} pu und cos φ {german(d['site_pf'],2)}.")
    b.table("Profilspitze ohne Bezugsbegrenzung", ["Einspeisung", "Normal", "Ersatz", "Gemeinsam"],
            firm_table(s), [.24,.24,.24,.28])
    b.p("Handlungsoptionen", "heading")
    b.table("Optionen und Bedingungen im Modell", ["Option", "Ergebnis und Voraussetzungen", "Ergebnisdatei"],
            options(s), [.19,.55,.26])
    b.p(f"Bei {german(s.cap_low,0)} MVA liegt das Normalprofil unter der Ersatzgrenze. Bei "
        f"{german(s.cap_high,0)} MVA muss die Begrenzung vor Wiederzuschaltung wirksam sein. "
        f"Ohne Kommando würde das Normalprofil im Ersatzfall in {s.command['transfer_unsafe_hours_without_command']} "
        "Stunden einen Grenzwert überschreiten.")
    b.page()

    b.p("Grenzen", "chapter")
    b.p("Die Einspeiseleistungen und Spannungssollwerte sind Annahmen. Die verfügbare Leistung, "
        "Transformatorparameter, Umschaltzeiten und die Mindestprozessleistung der Anlage müssen "
        "mit Netzbetreiber und Anschlussnehmer geklärt werden.")
    b.p("Die stündliche flexible Begrenzung setzt Kenntnis der Lasten voraus. Der Kalender wurde aus "
        "demselben Referenzjahr abgeleitet. Der Test mit ausgelassenem Monat zeigt Grenzwertverletzungen "
        "und ersetzt keine Prüfung mit weiteren Jahren.")
    b.p(f"Die nicht gedeckte Energie von {german(s.joint['unserved_mwh'],2)} MWh bezieht sich auf das "
        f"{german(d['request_mw'],1)}-MW-Profil im ganzjährig angenommenen Ersatzfall. "
        f"Die maximale Leistungsreduzierung von {german(s.max_reduction,3)} MW auf Betreiberkommando "
        "bezieht sich auf das niedrigere Normalprofil. Für eine tatsächliche jährliche Ausfallenergie "
        "sind Häufigkeit, Dauer und Zeitpunkt der Störungen sowie die Umschaltunterbrechung erforderlich.")
    b.figure("kritischer_tag.png", 99.4, f"Kritischer Tag im ausgewählten Ersatzversorgungsfall bei "
             f"{german(s.cap_high,0)} MVA angenommener Einspeiseleistung. Die Nachfrageprofile besitzen unterschiedliche Spitzen.")
    b.p("Nachweis", "heading")
    b.p("Stündliche Anschlussrechnung mit Newton–Raphson. Direkte Jahresrechnung für Sensitivitäten und "
        f"Maßnahmen mit Fixpunktiteration. Die drei Prüftabellen dokumentieren {german(s.fresh)} "
        "Nachrechnungen mit neu aufgebauten pandapower-Netzen und Newton–Raphson, einschließlich "
        "wiederholter Betriebspunkte.", "small")
    data_sources(b)


def make_report(s, b):
    n, d = s.network, s.demand
    b.p(REPORT_TITLE, "title")
    b.p("Modellstudie im CINELDI-Referenznetz mit pandapower", "small")
    b.p("1  Fragestellung und Einordnung", "chapter")
    b.p(f"Untersucht wird der Anschluss eines zusätzlichen Industrieverbrauchers an Knoten {n['site_bus']} "
        f"im {german(n['nominal_kv'],0)}-kV-Referenznetz. Die beispielhafte Anlage besitzt ein "
        f"Zweischichtprofil mit {german(d['request_mw'],1)} MW angefragter Wirkleistung.")
    b.p(f"Im Normalbetrieb erfolgt die Einspeisung über Knoten {n['main_bus']}. Im ausgewählten "
        f"Ersatzversorgungsfall wird nach Ausfall der Leitung {n['main_line'][0]}–{n['main_line'][1]} "
        f"über Knoten {n['selected_backup']} eingespeist. Die Berechnung beschreibt die stationären "
        "Zustände nach dem Umschalten.")
    b.p("Für beide Zustände werden eine feste Profilspitze, ein flexibler Bezug und eine "
        "Bezugsbegrenzung auf Betreiberkommando verglichen. Als zusätzliche Handlungsoption wird "
        "eine Variante mit parallel verstärkten Leitungsabschnitten untersucht.")
    b.p("Bewertungsgrößen", "heading")
    b.p("Bewertet werden Spannungen, Leitungsauslastungen und Scheinleistung am Einspeisepunkt. "
        "Für die flexiblen Optionen werden Leistungsminderung, Dauer und Energie der nicht gedeckten "
        "Nachfrage anhand desselben Referenzjahres bestimmt.")
    b.p("Die Arbeit verwendet Referenzdaten und dokumentierte Szenarien. Die tatsächliche "
        "Anschlussfreigabe setzt standortspezifische Netz- und Betriebsdaten voraus.")
    b.page()

    b.p("2  Netz, Daten und Annahmen", "chapter")
    b.p("Das CINELDI-Modell basiert auf einem anonymisierten norwegischen Verteilnetz. "
        "Die vorhandenen Lastzeitreihen wurden aus Messungen abgeleitet und den Lastknoten des "
        "Referenznetzes zugeordnet. Der zusätzliche Industrieverbraucher ist ein Szenario.")
    b.table("Eingaben mit Herkunft", ["Einordnung", "Eingabe", "Quelle"],
            assumptions(s), [.24,.51,.25])
    b.figure("netzschema.png", 52, "Einlinienschema des Referenznetzausschnitts und der ausgewählten Ersatzversorgung.")
    b.p(f"Das Szenario für die neue Anlage nutzt werktags von {d['weekday_start_hour']:02d}:00 bis "
        f"{d['weekday_end_hour']:02d}:00 den Faktor {german(d['weekday_factor'],2)} und samstags von "
        f"{d['saturday_start_hour']:02d}:00 bis {d['saturday_end_hour']:02d}:00 den Faktor "
        f"{german(d['saturday_factor'],2)}. In den übrigen Stunden gilt {german(d['standby_factor'],2)}. "
        "Die Angaben beziehen sich auf die Ortszeit Oslo. Quelle: config/study.json.")
    b.page()

    b.p("3  Methodik", "chapter")
    b.p(f"Für jeden untersuchten Zustand wird dasselbe Referenzjahr mit {german(s.year_hours)} "
        "stündlichen Intervallen ausgewertet. Die Wirk- und Blindleistung der vorhandenen Lasten "
        "folgen den zugeordneten Profilen. Die Blindleistung der neuen Last wird über den "
        "angenommenen Leistungsfaktor bestimmt.")
    b.p("Anschluss ohne Bezugsbegrenzung", "heading")
    b.p("Die Form des neuen Lastprofils bleibt erhalten. Die Profilspitze wird so angepasst, dass "
        "Spannung, Leitungsstrom und angenommene Einspeiseleistung in allen Intervallen innerhalb "
        "der Grenzen bleiben. Die gemeinsame Spitze ist der kleinere Wert aus beiden Zuständen.")
    b.p("Flexible Bezugsleistung", "heading")
    b.p("Der Wunschbezug wird in einer Stunde reduziert, wenn eine Grenze verletzt würde. Die Suche "
        "grenzt den zulässigen Wert und den nächsthöheren unzulässigen Wert ein. Die stündliche "
        "Referenz setzt Kenntnis der Lasten im jeweiligen Intervall voraus.")
    b.p("Kalender und Betreiberkommando", "heading")
    b.p("Der Kalender verwendet gemeinsame Bezugsgrenzen für saisonale und tageszeitliche Fenster. "
        "Für den Test mit ausgelassenem Monat wird jeweils ein Monat zurückgehalten. "
        "Beim Betreiberkommando wird das im Normalbetrieb zulässige Profil vor Wiederzuschaltung "
        "im Ersatzfall auf eine feste Bezugsgrenze begrenzt.")
    b.p("Berechnungsweg", "heading")
    b.p("Die stündliche Anschlussrechnung verwendet pandapower mit Newton–Raphson. Die direkte "
        "Jahresrechnung für Sensitivitäten und Maßnahmen verwendet eine Fixpunktiteration. "
        "Ausgewählte Betriebspunkte werden mit neu aufgebauten pandapower-Netzen nachgerechnet. "
        "Die Grenzwerte des Bestands werden vor Anschluss der neuen Last geprüft.")
    b.page()

    b.p("4  Validierung", "chapter")
    pub=s.published
    b.p("Die veröffentlichte Lastflusslösung des Referenzdatensatzes wurde mit einem neu "
        "aufgebauten pandapower-Modell verglichen. Die Differenzen und die Energiebilanz sind "
        "in published_comparison.csv dokumentiert.")
    b.table("Vergleich mit der veröffentlichten Lösung", ["Größe", "Maximale absolute Abweichung", "Quelle"],
            [["Spannung", f"{scientific(pub['max_abs_voltage_error_pu'])} pu", "published_comparison.csv"],
             ["Winkel", f"{scientific(pub['max_abs_angle_error_deg'])} Grad", "published_comparison.csv"],
             ["Leistungsflüsse an Leitungsenden", f"{scientific(pub['max_abs_terminal_flow_error_mw_or_mvar'])} MW / MVAr", "published_comparison.csv"]],
            [.30,.32,.38])
    line=s.line
    calculated = Decimal(line["peak_amp"]) / Decimal(line["rating_amp"]) * 100
    b.p("Arithmetische Kontrolle der Leitungsauslastung", "heading")
    b.p(f"Für Leitung {line['line']} im ausgewählten Ersatzversorgungsfall bei voller angefragter "
        f"Profilspitze zeigt review_reinforcement_lines.csv einen maximalen Strom von "
        f"{german(line['peak_amp'],2)} A und einen Dauerstromgrenzwert von {german(line['rating_amp'],0)} A.")
    b.callout(f"{german(line['peak_amp'],2)} A / {german(line['rating_amp'],0)} A "
              f"× 100 = {german(calculated,2)} %. Der gespeicherte Lastflusswert beträgt "
              f"{german(line['peak_loading_pct'],2)} %. Die Rechnung verwendet die ungerundeten Tabellenwerte.")
    source_p = Decimal(pub["source_p_mw"])
    demand_p = Decimal(pub["demand_mw"])
    loss_p = Decimal(pub["loss_mw"])
    balance = source_p - demand_p
    b.p("Arithmetische Kontrolle der Wirkleistungsbilanz", "heading")
    b.p("Die Einspeisung, Last und Netzverluste des Referenzvergleichs stammen aus "
        "published_comparison.csv. Alle angezeigten Leistungen sind auf sechs Nachkommastellen gerundet.")
    b.callout(f"Einspeisung − Last = Verluste<br/>{german(source_p,6)} MW − {german(demand_p,6)} MW "
              f"= {german(balance,6)} MW. Der gespeicherte Verlust beträgt {german(loss_p,6)} MW.")
    b.p(f"{german(s.fresh)} Nachrechnungen mit neu aufgebauten Netzen und Newton–Raphson "
        "sind dokumentiert, einschließlich wiederholter Betriebspunkte. Die Einzelwerte stehen in "
        "review_fresh_solutions.csv, review_calendar_audit.csv und delivery_transfer_audit.csv.")
    b.p("Die Jahresrechnung kontrolliert zusätzlich versorgte Lasten, Leistungsbilanz, "
        "Konvergenz sowie die zulässigen Spannungs-, Strom- und Einspeisegrenzen.")
    b.page()

    b.p("5  Ergebnisse", "chapter")
    b.table("Profilspitze ohne Bezugsbegrenzung bei Referenzspannung", ["Einspeisung", "Normal", "Ersatz", "Gemeinsam"],
            firm_table(s), [.24,.24,.24,.28])
    b.p(f"Im Normalbetrieb begrenzt oberhalb von {german(s.cap[s.cap_high][s.normal]['source_plateau_mva'],3)} MVA "
        "die Spannung am schwächsten Knoten. Im Ersatzfall begrenzt oberhalb von "
        f"{german(s.cap[s.cap_high][s.backup]['source_plateau_mva'],3)} MVA der Leitungsstrom. "
        "Quelle: review_source_curve.csv.")
    b.figure("kritischer_tag.png", 99.4, "Kritischer Tag im ausgewählten Ersatzversorgungsfall. "
             "Die Kurven verwenden das angefragte Lastprofil und das gesonderte Normalprofil.")
    b.p(f"Im {german(s.cap_high,0)}-MVA-Szenario hätte das Normalprofil im Ersatzfall ohne "
        f"Betreiberkommando in {s.command['transfer_unsafe_hours_without_command']} Stunden einen Grenzwert "
        f"überschritten. Die größte Leistungsreduzierung beträgt {german(s.max_reduction,3)} MW. "
        "Quelle: delivery_transfer_option.csv.")
    b.page()

    b.p("6  Optionen und Entscheidung", "chapter")
    b.table("Vergleich der Handlungsoptionen", ["Option", "Ergebnis und Voraussetzungen", "Ergebnisdatei"],
            options(s), [.19,.55,.26])
    b.p("Bei 8 MVA und ganzjährig unterstellter Ersatzversorgung beträgt die maximale Leistungsreduzierung "
        f"mit stündlicher Begrenzung {german(s.joint['max_reduction_mw'],3)} MW. Die längste zusammenhängende "
        f"Reduzierung dauert {s.joint['longest_event_h']} Stunden. Der höchste Energiefehlbetrag je "
        f"Ereignis beträgt {german(s.joint['max_event_mwh'],2)} MWh. Quelle: review_calendar_summary.csv.")
    b.p("Der feste Kalenderplan wurde aus den gemeinsamen Stundenlimits des Referenzjahres abgeleitet "
        "und für beide Betriebszustände im selben Jahr geprüft. "
        f"Bei {german(s.cap_high,0)} MVA und {german(d['request_mw'],1)} MW Bedarfsspitze bleiben "
        f"mit diesem Plan im Normalbetrieb und im ausgewählten Ersatzfall jeweils "
        f"{german(s.fitted['unserved_mwh'],2)} MWh nicht gedeckt. "
        f"Im Test mit ausgelassenem Monat entstehen im Ersatzfall {s.holdout['unsafe_hours']} "
        "Stunden mit Grenzwertverletzung. Quelle: review_calendar_summary.csv.")
    reference_v = str(Decimal(str(s.sources["reference_vm_pu"])).normalize())
    reference_package = one(s.reinforcement, case=s.normal, source_vm_pu=reference_v, parallel_lines=s.package)
    b.p(f"Mit den drei Parallelkreisen bleiben bei {german(reference_v,3)} pu im Normalbetrieb "
        f"{reference_package['voltage_violation_hours']} Stunden mit Unterspannung. Die modellierte Schwelle "
        f"für das Paket liegt bei rund {german(s.package_n['normal_package_voltage_threshold_pu'],4)} pu. "
        "Die Tabelle nennt die geprüfte Einstellung. Beide Leistungsangaben umfassen die Bestandslasten. "
        "Quelle: review_reinforcement.csv.")
    b.p("Die Machbarkeit von Betriebsmaßnahmen hängt von der Mindestprozessleistung, den "
        "Reaktionszeiten und der Kommunikation zwischen Netzbetreiber und Anschlussnehmer ab.")
    b.page()

    b.p("7  Grenzen und fehlende Informationen", "chapter")
    b.p("Die untersuchte Ersatzversorgung umfasst die ausgewählte Schaltung nach Ausfall der "
        "betrachteten Leitung. Umschaltdauer, Schutzfunktion und weitere Ausfallsituationen wurden "
        "nicht als dynamische Vorgänge berechnet.")
    b.p("Die veröffentlichten Referenzdaten geben keine verfügbare Scheinleistung für die beiden "
        "Einspeisepunkte und keine Bemessungsleistung des Eingangstransformators vor. "
        "Daher wurden die Quellgrenzen als Szenarien untersucht.")
    b.p(f"Bereits ohne neue Last überschreitet die Bestandslast bei einer angenommenen Grenze von "
        f"{german(s.sources['stress_capacity_mva'],0)} MVA im Normalzustand in "
        f"{s.under5_n['base_violation_hours']} Stunden und im Ersatzfall in "
        f"{s.under5_b['base_violation_hours']} Stunden die Quellgrenze. "
        f"Bei {german(s.low_voltage['source_vm_pu'],2)} pu im Normalzustand treten bereits "
        f"{s.low_voltage['base_voltage_hours']} Stunden mit Unterspannung auf. "
        "Quelle: review_source_curve.csv und review_sensitivity.csv.")
    high_v = s.sensitivity("voltage_high", s.backup)
    low_pf = s.sensitivity("site_pf_low", s.backup)
    unity_pf = s.sensitivity("site_pf_unity", s.backup)
    low_q = s.sensitivity("existing_q_low", s.backup)
    high_q = s.sensitivity("existing_q_high", s.backup)
    def common_sensitivity(variant):
        return min(Decimal(s.sensitivity(variant, state)["firm_mw"]) for state in (s.normal, s.backup))
    b.table(f"Sensitivität der gemeinsamen Profilspitze bei {german(s.cap_high,0)} MVA",
            ["Annahme", "Ergebnis", "Quelle"],
            [[f"Spannung {german(high_v['source_vm_pu'],2)} pu",
              f"{german(common_sensitivity('voltage_high'),3)} MW", "review_sensitivity.csv"],
             [f"Neuer Verbraucher cos φ {german(low_pf['site_pf'],2)} bis {german(unity_pf['site_pf'],2)}",
              f"{german(common_sensitivity('site_pf_low'),3)}–{german(common_sensitivity('site_pf_unity'),3)} MW", "review_sensitivity.csv"],
             [f"Bestandslast Q/P × {german(low_q['existing_q_multiplier'],2)} bis × {german(high_q['existing_q_multiplier'],2)}",
              f"{german(common_sensitivity('existing_q_high'),3)}–{german(common_sensitivity('existing_q_low'),3)} MW", "review_sensitivity.csv"]],
            [.42,.22,.36])
    high_v_normal = s.sensitivity("voltage_high", s.normal)
    b.p(f"Bei {german(high_v_normal['source_vm_pu'],2)} pu steigt die Profilspitze im Normalbetrieb von "
        f"{s.firm(s.cap_high,s.normal)} MW auf {german(high_v_normal['firm_mw'],3)} MW. "
        "In diesem Fall begrenzt die verfügbare Einspeiseleistung. Quelle: review_sensitivity.csv.")
    b.p("Die Ergebnisse des Ersatzfalls beschreiben Lasten unter der Annahme, dass dieser Zustand "
        "im jeweiligen Intervall besteht. Für tatsächliche jährliche Energieausfälle sind "
        "Häufigkeit, Dauer und zeitliche Lage von Störungen sowie die Umschaltunterbrechung nötig.")
    b.p("Für eine reale Anschlussentscheidung benötigt der Netzbetreiber insbesondere verfügbare "
        "Dauer- und Ersatzleistung, Transformator- und Stufenschalterdaten, reale Spannungs- und "
        "Lastmessungen, thermische Leitungsdaten, Umschaltzeiten sowie Prozess- und Reaktionsgrenzen "
        "des Anschlussnehmers.")
    b.page()

    b.p("8  Quellen", "chapter")
    b.p('<b>Referenznetz und Daten.</b> Sperstad et al., „Reference data set for a Norwegian medium voltage '
        'power distribution system“, Data in Brief. '
        '<link href="https://doi.org/10.1016/j.dib.2023.109025" color="#17687b">Datenartikel</link>.')
    b.p('<b>Datenarchiv.</b> CINELDI MV reference system von Sperstad et al., Version 2023-03-06, '
        '<link href="https://creativecommons.org/licenses/by/4.0/" color="#17687b">CC BY 4.0</link>. '
        '<link href="https://zenodo.org/records/7703070" color="#17687b">Zenodo 7703070</link>. '
        "Das Szenariomodell ergänzt Industrieverbrauch, Ersatzschaltung und Varianten für Spannung, "
        "Einspeiseleistung und Parallelleitungen. "
        "Lokaler Herkunftsnachweis: data/cineldi_manifest.json.")
    b.p('<b>Referenzfall.</b> SINTEF, CINELDI-Bericht 05:2024, Netzfall und Spannungsband. '
        '<link href="https://www.sintef.no/globalassets/project/cineldi/cineldi-report_5-2024-wp6_case-study.pdf" '
        'color="#17687b">Bericht 05:2024</link>.')
    b.p('<b>Flexible Anschlüsse.</b> Netze BW, Beschreibung flexibler Netzanschlussvereinbarungen. '
        '<link href="https://www.netze-bw.de/netzanschluss/flexible-netzanschlussvereinbarung" '
        'color="#17687b">Flexible Netzanschlussvereinbarung</link>.')
    b.p("Ergebnisnachweise", "heading")
    b.p("Die Datentabellen liegen unter results/tables. Die zentralen Nachweise sind "
        "review_source_curve.csv, review_sensitivity.csv, review_reinforcement.csv, "
        "review_reinforcement_lines.csv, delivery_line_lengths.csv, "
        "delivery_transfer_option.csv und review_calendar_summary.csv.")
    b.p("Die Jahreswerte der Bestandslast stehen in hourly_baseline.csv. "
        "Die dokumentierten Modellvergleiche stehen in published_comparison.csv, "
        "review_fresh_solutions.csv, review_calendar_audit.csv und delivery_transfer_audit.csv.")
    b.p("Methodische Grundlage der Grafiken sind die gespeicherten Stundenwerte in "
        "connection_hourly.csv.gz und delivery_transfer_hourly.csv.gz sowie die "
        "Annahmen in config/study.json.")

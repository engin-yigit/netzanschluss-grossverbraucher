"""Create German study reports from the verified result tables."""
import csv
import json
import os
from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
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


def power(number):
    """Format calculated power to three significant figures."""
    value = Decimal(str(number))
    places = max(0, 2 - value.adjusted())
    return german(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP), places)


def ceil_mva(number):
    return german(Decimal(number).quantize(Decimal(".01"), rounding=ROUND_CEILING), 2)


def scientific(number):
    mantissa, exponent = f"{float(number):.2e}".split("e")
    return f"{mantissa.replace('.', ',')} × 10<super>{int(exponent)}</super>"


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
        self.curves = read("peak_supply_curve.csv")
        self.sens = read("peak_sensitivity.csv")
        self.transfer = read("transfer_option.csv")
        self.reinforcement = read("reinforcement_cases.csv")
        self.lines = read("reinforcement_lines.csv")
        self.lengths = read("parallel_line_lengths.csv")
        self.calendar = read("calendar_summary.csv")
        self.published = read("published_comparison.csv")[0]
        self.fresh = sum(len(read(n)) for n in ("nr_check_scenarios.csv", "nr_check_calendar.csv",
                                                "nr_check_transfer.csv"))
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
        value = self.cap[cap][state]["firm_mw"]
        if cap == self.cap_high and state == self.backup:
            return german(value, 2)
        return power(value)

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
                                subject="Modellstudie mit ausgewähltem Ersatzversorgungsfall")
        doc.build(self.story, canvasmaker=lambda *args, **kwargs: PageCounter(*args, report_type=report_type, **kwargs))


def source_link(name):
    return f'<link href="https://zenodo.org/records/7703070" color="#17687b">{name}</link>'


def data_sources(b):
    b.p("Daten und Quellen", "heading")
    b.p('Die Studie ergänzt das ' + source_link("CINELDI-Referenznetz von Sperstad et al.") +
        ' (Version 2023-03-06, <link href="https://creativecommons.org/licenses/by/4.0/" '
        'color="#17687b">CC BY 4.0</link>) um einen Industriebetrieb, die Ersatzschaltung und Netzvarianten. '
        'Der <link href="https://doi.org/10.1016/j.dib.2023.109025" color="#17687b">Datenartikel</link> '
        'und der <link href="https://www.sintef.no/globalassets/project/cineldi/cineldi-report_5-2024-wp6_case-study.pdf" '
        'color="#17687b">SINTEF-Bericht 05:2024</link> beschreiben das Netz. '
        '<link href="https://www.netze-bw.de/netzanschluss/flexible-netzanschlussvereinbarung" '
        'color="#17687b">Netze BW</link> erläutert die flexible Anschlussvereinbarung.', "small")


def assumptions(study):
    n, d, s = study.network, study.demand, study.sources
    return [
        ("Referenznetz", f"Anonymisiertes {german(n['nominal_kv'])}-kV-Verteilnetz in Norwegen mit "
         "stündlichen Lastprofilen", "CINELDI"),
        ("Industriebetrieb", f"Zweischichtbetrieb an Knoten {n['site_bus']} mit "
         f"{german(d['request_mw'], 1)} MW Spitze und cos φ = {german(d['site_pf'], 2)} (induktiv)", "Annahme"),
        ("Schaltung", f"Einspeisung über Knoten {n['main_bus']}, nach Ausfall der Leitung "
         f"{n['main_line'][0]}–{n['main_line'][1]} über Knoten {n['selected_backup']}", "Szenario"),
        ("Einspeisung", f"{german(study.cap_low)} oder {german(study.cap_high)} MVA bei "
         f"{german(s['reference_vm_pu'], 3)} pu am aktiven Einspeisepunkt", "Annahme"),
        ("Spannungsband", f"{german(n['voltage_min_pu'], 3)} bis {german(n['voltage_max_pu'], 3)} pu "
         "an den Netzknoten", "Annahme nach SINTEF 05:2024"),
    ]


def inputs(s, b):
    b.table("Netzdaten und Annahmen", ["Größe", "Modellansatz", "Grundlage"],
            assumptions(s), [.23, .55, .22])


def firm_table(s, b):
    rows = []
    for cap in (s.cap_low, s.cap_high):
        joint = min((s.normal, s.backup), key=lambda state: Decimal(s.cap[cap][state]["firm_mw"]))
        rows.append([f"{german(cap)} MVA", f"{s.firm(cap, s.normal)} MW",
                     f"{s.firm(cap, s.backup)} MW", f"{s.firm(cap, joint)} MW"])
    b.table(f"Lastspitze ohne Eingriff bei {german(s.sources['reference_vm_pu'], 3)} pu",
            ["Einspeiseleistung", "Normalbetrieb", "Ersatzversorgung", "Beide Zustände"],
            rows, [.26, .23, .26, .25])


def options(s, b):
    normal, backup = s.package_n, s.package_b
    supply = german(s.cap_high)
    peak = german(s.demand["request_mw"], 1)
    lines = [r["line"] for r in s.lengths]
    sections = f"{', '.join(lines[:-1])} und {lines[-1]}" if len(lines) > 1 else ", ".join(lines)
    rows = [
        ("Fester Bezug",
         f"Bei {supply} MVA und {german(s.sources['reference_vm_pu'], 3)} pu kann der Betrieb in beiden "
         f"Schaltungen dasselbe Profil mit rund {s.firm(s.cap_high, s.backup)} MW Spitze nutzen."),
        ("Begrenzung durch den Netzbetreiber",
         f"Im Normalbetrieb sind bei {supply} MVA bis zu {s.firm(s.cap_high, s.normal)} MW "
         "möglich. Vor der Wiederzuschaltung muss der Bezug auf rund "
         f"{german(s.command['transfer_allowable_ceiling_mw'], 2)} MW begrenzt werden. "
         f"Das entspricht einer Reduzierung um bis zu {power(s.max_reduction)} MW."),
        ("Stündlich flexibler Bezug",
         f"Bei {supply} MVA und einer Bedarfsspitze von {peak} MW bleiben rund "
         f"{german(s.joint['unserved_mwh'])} MWh ungedeckt, wenn die Ersatzversorgung für jede "
         "Stunde des Referenzjahres angesetzt wird."),
        ("Netzverstärkung",
         f"Für {peak} MW in beiden Fällen werden die Abschnitte {sections} "
         f"durch rund {german(s.total_length)} km Parallelleitungen verstärkt. Der aktive Einspeisepunkt "
         f"muss im Normalbetrieb {ceil_mva(normal['required_source_mva'])} MVA bei "
         f"{german(normal['source_vm_pu'], 3)} pu und im Ersatzfall "
         f"{ceil_mva(backup['required_source_mva'])} MVA bei {german(backup['source_vm_pu'], 3)} pu bereitstellen."),
    ]
    b.table("Bezugsprofile und Voraussetzungen", ["Option", "Auswirkung auf den Betrieb"], rows, [.25, .75])


def finding(s, b):
    b.callout(f"Um in beiden Schaltungen bis zu <b>{german(s.demand['request_mw'], 1)} MW</b> zu beziehen, "
              f"braucht der Betrieb in der untersuchten Variante rund {german(s.total_length)} km "
              f"Parallelleitungen und etwas mehr als {german(s.cap_high)} MVA am aktiven Einspeisepunkt. "
              f"Im bestehenden Netz sind bei {german(s.cap_high)} MVA und "
              f"{german(s.sources['reference_vm_pu'], 3)} pu ohne Eingriff rund "
              f"<b>{s.firm(s.cap_high, s.backup)} MW</b> in beiden Fällen möglich. "
              f"Im Normalbetrieb allein sind es <b>{s.firm(s.cap_high, s.normal)} MW</b>.")


def critical_day(s, b):
    b.figure("kritischer_tag.png", 99.4,
             f"Ersatzversorgung bei {german(s.cap_high)} MVA am kritischen Tag. Oben sind der angefragte "
             "Bedarf und das Normalprofil mit den jeweiligen Begrenzungen dargestellt. Unten ist zu sehen, "
             "wie das Betreiberkommando die Leitungen entlastet.")


def make_summary(s, b):
    b.p(REPORT_TITLE, "title")
    b.p("Kurzfassung der Modellstudie im CINELDI-Referenznetz mit pandapower", "small")
    b.p("Wie viel Leistung bleibt nach dem Umschalten verfügbar?", "heading")
    finding(s, b)
    b.p("Netz und Betriebszustände", "heading")
    b.p("Bei der Umschaltung auf Ersatzversorgung ändert sich der Weg, über den die Leistung "
        "zum Betrieb gelangt. Welcher Engpass den Bezug begrenzt, hängt daher von der Schaltung ab.")
    inputs(s, b)
    b.figure("netzschema.png", 50, "Die grünen Linien kennzeichnen die drei Abschnitte, "
             "für die jeweils eine Parallelleitung untersucht wurde.")
    b.page()

    b.p("Entscheidung im Überblick", "chapter")
    b.p(f"Für jede Schaltung wurden dieselben {german(s.year_hours)} Stunden untersucht. Soll das "
        "Lastprofil auch nach dem Umschalten unverändert bleiben, ist der niedrigere Spitzenwert maßgebend.")
    firm_table(s, b)
    b.p(f"Bei {german(s.cap_low)} MVA setzt die verfügbare Einspeiseleistung im Normalbetrieb die engere "
        f"Grenze. Bei {german(s.cap_high)} MVA bestimmt dagegen der Strom auf Leitung {s.line['line']} "
        "im Ersatzfall, wie viel Leistung in beiden Schaltungen verfügbar ist.")
    b.p("Welche Maßnahmen kommen infrage?", "heading")
    options(s, b)
    b.p(f"Bei {german(s.cap_high)} MVA würde das Normalprofil ohne Eingriff im Ersatzfall in "
        f"{s.command['transfer_unsafe_hours_without_command']} Stunden einen Grenzwert verletzen. "
        "Die Begrenzung eignet sich deshalb nur, wenn der Betrieb seine Last rechtzeitig senken kann.")
    b.page()

    b.p("Begrenzung am kritischen Tag", "chapter")
    b.p(f"Die stündliche Begrenzung geht vom angefragten Bedarf mit {german(s.demand['request_mw'], 1)} MW "
        f"Spitze aus. Das Betreiberkommando bezieht sich dagegen auf das kleinere Normalprofil "
        f"mit {s.firm(s.cap_high, s.normal)} MW Spitze.")
    critical_day(s, b)
    b.p("Grenzen", "heading")
    b.p("Die stündliche Begrenzung setzt voraus, dass die Lasten bekannt sind. Ein fester Kalenderplan "
        "aus demselben Referenzjahr führt in einzelnen Stunden zu Überlastungen, wenn der betrachtete Monat "
        "bei der Planung fehlt. Ein zweites Jahr steht für den Vergleich nicht zur Verfügung.")
    b.p("Die tatsächlich fehlende Energie hängt von Zeitpunkt, Dauer und Häufigkeit der Störungen sowie "
        "von der Umschaltzeit ab. Für einen konkreten Anschluss sind außerdem die verfügbare Leistung, "
        "die Spannungsregelung, die Trafodaten und die Mindestleistung des Prozesses zu klären.")
    b.p("Validierung", "heading")
    b.p("Das Modell bildet die veröffentlichte Lastflusslösung von CINELDI nach. "
        f"Für ausgewählte Betriebspunkte bestätigten {german(s.fresh)} Nachrechnungen mit Newton-Raphson "
        "die Ergebnisse der Fixpunktiteration.", "small")
    data_sources(b)


def make_report(s, b):
    n, d = s.network, s.demand
    low, high = map(german, (s.cap_low, s.cap_high))
    peak = german(d["request_mw"], 1)
    normal_peak = s.firm(s.cap_high, s.normal)
    ref = german(s.sources["reference_vm_pu"], 3)
    b.p(REPORT_TITLE, "title")
    b.p("Modellstudie im CINELDI-Referenznetz mit pandapower", "small")
    b.p("1  Fragestellung und Einordnung", "chapter")
    b.p(f"Ein Industriebetrieb plant an Knoten {n['site_bus']} des {german(n['nominal_kv'])}-kV-Netzes "
        f"einen Anschluss für bis zu {peak} MW. Wie viel davon kann er auch dann beziehen, "
        "wenn die reguläre Einspeisung ausfällt?")
    finding(s, b)
    b.p("Warum die Ersatzversorgung entscheidend ist", "heading")
    b.p(f"Im Normalbetrieb speist Knoten {n['main_bus']} das Netz. Fällt die Leitung "
        f"{n['main_line'][0]}–{n['main_line'][1]} aus, übernimmt Knoten {n['selected_backup']} nach der "
        "Umschaltung die Versorgung. Dadurch ändern sich die Ströme auf den einzelnen Leitungen und "
        "die Spannungen an den Lastknoten.")
    b.p("Für einen festen Anschluss muss das Lastprofil in beiden Schaltungen zulässig sein. "
        "Kann der Betrieb seine Leistung vor der Wiederzuschaltung senken, lässt sich die höhere "
        "Bezugsleistung im Normalbetrieb nutzen.")
    b.p("Entscheidungskriterien", "heading")
    b.p("Die Studie vergleicht den festen Anschluss mit einer stündlichen Begrenzung, einem Kalenderplan, "
        "einem Eingriff des Netzbetreibers und einer Verstärkung von drei Leitungsabschnitten.")
    b.p("Neben der verfügbaren Scheinleistung am Einspeisepunkt sind die Knotenspannungen und die "
        "Leitungsströme maßgebend. Für den Betrieb zählt außerdem, wie stark und wie lange er den Bezug "
        "senken muss und wie viel Energie ihm dabei fehlt.")
    b.page()

    b.p("2  Netz, Daten und Annahmen", "chapter")
    b.p("Das CINELDI-Modell basiert auf einem anonymisierten norwegischen Verteilnetz. "
        "Die Lastprofile der bestehenden Verbraucher wurden aus Messungen abgeleitet und den "
        "Netzknoten zugeordnet. Für den neuen Betrieb wird ein Zweischichtprofil angenommen.")
    inputs(s, b)
    b.figure("netzschema.png", 52, "Einspeisepunkte und Anschluss des Industriebetriebs. "
             "Grün markiert sind die Abschnitte, die in der Ausbauvariante eine Parallelleitung erhalten.")
    b.p("Lastprofil des Industriebetriebs", "heading")
    b.p(f"Von Montag bis Freitag bezieht der Betrieb zwischen {d['weekday_start_hour']:02d}:00 und "
        f"{d['weekday_end_hour']:02d}:00 Uhr {german(100 * d['weekday_factor'], 1).removesuffix(',0')}&nbsp;% der Profilspitze. "
        f"Samstags sind es von {d['saturday_start_hour']:02d}:00 bis {d['saturday_end_hour']:02d}:00 Uhr "
        f"{german(100 * d['saturday_factor'], 1).removesuffix(',0')}&nbsp;%. Außerhalb der Schichten beträgt die Last "
        f"noch {german(100 * d['standby_factor'], 1).removesuffix(',0')}&nbsp;% der Spitze. Alle Zeiten gelten für Oslo (Ortszeit).")
    b.page()

    b.p("3  Methodik", "chapter")
    b.p(f"Beiden Schaltungen liegen dieselben {german(s.year_hours)} Stunden des Referenzjahres "
        "zugrunde. Die bestehenden Verbraucher folgen den zugeordneten Wirk- und Blindleistungsprofilen. "
        "Beim neuen Betrieb bestimmt der angenommene Leistungsfaktor den Blindleistungsbedarf.")
    b.p("Für jede Stunde wird geprüft, ob der Lastfluss konvergiert, alle Lasten versorgt "
        "werden und die Leistungsbilanz aufgeht.")
    b.p("Anschluss ohne Bezugsbegrenzung", "heading")
    b.p("Zunächst wird geprüft, ob das Netz die Bestandslasten ohne Grenzverletzung versorgen kann. "
        "Anschließend wird die Spitze des neuen Profils bei unveränderter Form so weit erhöht, "
        "wie es Spannung, Leitungsstrom und Einspeiseleistung in allen Stunden zulassen.")
    b.p("Die kleinere der beiden Profilspitzen bestimmt, welche Leistung dem Betrieb in beiden "
        "Schaltungen ohne Eingriff zur Verfügung steht.")
    b.p("Stündliche Begrenzung und Kalenderplan", "heading")
    b.p("Für die stündliche Begrenzung muss die Last im jeweiligen Intervall bekannt sein. "
        "Würde der angefragte Bezug eine Grenze verletzen, sucht das Verfahren schrittweise nach dem "
        "höchsten zulässigen Wert, indem es das Intervall zwischen zulässigem und unzulässigem Bezug halbiert.")
    b.p("Der Kalenderplan fasst die stündlichen Grenzen beider Schaltungen nach Jahreszeit und "
        "Tageszeit zusammen. Um die Übertragbarkeit zu untersuchen, wird der Plan jeweils ohne einen "
        "Monat erstellt und anschließend auf diesen Monat angewendet.")
    b.p("Begrenzung durch den Netzbetreiber", "heading")
    b.p("Im Normalbetrieb nutzt der Betrieb das dort zulässige Lastprofil. Erst beim Wechsel auf "
        "Ersatzversorgung greift eine feste Bezugsgrenze, die vor der Wiederzuschaltung wirksam sein muss.")
    b.p("Berechnungsverfahren", "heading")
    b.p("Die stündliche Anschlussrechnung verwendet das Newton-Raphson-Verfahren in pandapower. "
        "Für die Jahresrechnungen mit unterschiedlichen Einspeiseleistungen, Spannungen, "
        "Blindleistungsannahmen und Parallelleitungen kommt eine Fixpunktiteration zum Einsatz.")
    b.page()

    b.p("4  Validierung", "chapter")
    pub = s.published
    b.p("Das nachgebildete Netz stimmt bei Knotenspannungen, Winkeln und Leistungsflüssen mit der "
        "veröffentlichten CINELDI-Lösung überein. Für ausgewählte Betriebspunkte bestätigten "
        f"{german(s.fresh)} Nachrechnungen mit neu aufgebauten pandapower-Netzen und Newton-Raphson "
        "die Ergebnisse der Fixpunktiteration.")
    b.table("Vergleich mit der veröffentlichten Lastflusslösung",
            ["Vergleichsgröße", "Größte absolute Abweichung"],
            [["Knotenspannung", f"{scientific(pub['max_abs_voltage_error_pu'])} pu"],
             ["Spannungswinkel", f"{scientific(pub['max_abs_angle_error_deg'])} Grad"],
             ["Wirk- und Blindleistung an den Leitungsenden",
              f"{scientific(pub['max_abs_terminal_flow_error_mw_or_mvar'])} MW bzw. MVAr"]],
            [.58, .42])
    line = s.line
    calculated = Decimal(line["peak_amp"]) / Decimal(line["rating_amp"]) * 100
    b.p("Auslastung der Leitung im Ersatzfall", "heading")
    b.p(f"Bei der angefragten Lastspitze von {peak} MW übersteigt der Strom auf Leitung "
        f"{line['line']} ohne Verstärkung den zulässigen Dauerstrom.")
    b.callout(f"{german(line['peak_amp'], 1)} A / {german(line['rating_amp'])} A × 100 ≈ "
              f"<b>{german(calculated, 1)} %</b><br/>"
              f"Auslastung aus dem Lastfluss: {german(line['peak_loading_pct'], 1)} %")
    pub_balance = Decimal(pub["source_p_mw"]) - Decimal(pub["demand_mw"])
    b.p("Wirkleistungsbilanz des Referenznetzes", "heading")
    b.p("Die Differenz zwischen Einspeisung und Last bestätigt die berechneten Netzverluste.")
    b.callout(f"Einspeisung: {german(pub['source_p_mw'], 3)} MW<br/>"
              f"Last: {german(pub['demand_mw'], 3)} MW<br/>"
              f"Verluste aus der Differenz: <b>{power(pub_balance)} MW</b><br/>"
              f"Verluste aus dem Lastfluss: {power(pub['loss_mw'])} MW")
    b.page()

    b.p("5  Ergebnisse", "chapter")
    firm_table(s, b)
    normal_limit = power(s.cap[s.cap_high][s.normal]["source_plateau_mva"])
    backup_limit = power(s.cap[s.cap_high][s.backup]["source_plateau_mva"])
    b.p(f"Bei {low} MVA begrenzt die verfügbare Einspeiseleistung den Bezug in beiden Schaltungen. "
        f"Oberhalb von rund {normal_limit} MVA entscheidet im Normalbetrieb die niedrigste "
        f"Knotenspannung. Im Ersatzfall setzt bereits oberhalb von rund {backup_limit} MVA der Strom "
        f"auf Leitung {s.line['line']} die Grenze.")
    b.p("Wie sich die Begrenzung auf den Tagesverlauf auswirkt", "heading")
    b.p(f"Die stündliche Begrenzung geht vom Bedarf mit {peak} MW Spitze aus. "
        f"Für das Betreiberkommando ist das im Normalbetrieb zulässige Profil mit {normal_peak} MW maßgebend.")
    critical_day(s, b)
    b.p(f"Bei {high} MVA würde das Normalprofil im Ersatzfall in "
        f"{s.command['transfer_unsafe_hours_without_command']} Stunden einen Grenzwert verletzen. "
        f"Mit dem Betreiberkommando sinkt der Bezug um bis zu {power(s.max_reduction)} MW, "
        "sodass die Grenzwerte in allen Stunden eingehalten werden.")
    b.page()

    b.p("6  Optionen und Entscheidung", "chapter")
    options(s, b)
    b.p("Stündliche Begrenzung oder fester Kalender?", "heading")
    b.p(f"Bei {high} MVA und ganzjähriger Ersatzversorgung sinkt der Bezug gegenüber dem angefragten "
        f"Profil mit {peak} MW Spitze um bis zu {power(s.joint['max_reduction_mw'])} MW. "
        f"Die längste zusammenhängende Reduzierung dauert {s.joint['longest_event_h']} Stunden, "
        f"der größte Energiefehlbetrag je Ereignis beträgt {german(s.joint['max_event_mwh'], 1)} MWh.")
    b.p(f"Mit einem festen Kalenderplan bleiben im Referenzjahr in beiden Schaltungen jeweils "
        f"{german(s.fitted['unserved_mwh'])} MWh ungedeckt. Wird jeweils ein Monat "
        "bei der Planung ausgelassen, überschreitet der Leitungsstrom im Ersatzfall in insgesamt "
        f"{s.holdout['unsafe_hours']} Stunden den Grenzwert.")
    reference_v = str(Decimal(str(s.sources["reference_vm_pu"])).normalize())
    reference_package = one(s.reinforcement, case=s.normal, source_vm_pu=reference_v, parallel_lines=s.package)
    b.p("Warum die Parallelleitungen allein nicht ausreichen", "heading")
    b.p(f"Bei {ref} pu tritt im Normalbetrieb trotz der Parallelleitungen in "
        f"{reference_package['voltage_violation_hours']} Stunden Unterspannung auf. "
        f"Für diese Variante liegt die Spannungsschwelle am Einspeisepunkt bei rund "
        f"{german(s.package_n['normal_package_voltage_threshold_pu'], 4)} pu. Tabelle {b.table_no} nennt die "
        "gewählten Sollwerte und die jeweils benötigte Scheinleistung einschließlich der Bestandslasten.")
    b.page()

    b.p("7  Grenzen und fehlende Informationen", "chapter")
    b.p("Die Studie betrachtet den stationären Zustand nach Ausfall einer einzelnen Leitung. "
        "Weitere Ausfälle, der dynamische Umschaltvorgang und das Verhalten der Schutzeinrichtungen "
        "sind nicht Gegenstand der Rechnung.")
    b.p("Wie viel Reserve hat das bestehende Netz?", "heading")
    b.p("Der Referenzdatensatz gibt weder die verfügbare Scheinleistung an den Einspeisepunkten "
        "noch die Bemessungsleistung des Eingangstransformators vor. Deshalb variiert die Studie "
        "die verfügbare Leistung und die Spannung am Einspeisepunkt.")
    b.p(f"Bei {german(s.sources['stress_capacity_mva'])} MVA überschreitet schon die Bestandslast die "
        f"Einspeisegrenze im Normalbetrieb in {s.under5_n['base_violation_hours']} Stunden und bei "
        f"Ersatzversorgung in {s.under5_b['base_violation_hours']} Stunden. Bei "
        f"{german(s.low_voltage['source_vm_pu'], 3)} pu tritt im Normalbetrieb bereits ohne den neuen "
        f"Verbraucher in {s.low_voltage['base_voltage_hours']} Stunden Unterspannung auf.")

    def joint_peak(variant):
        return power(min(Decimal(s.sensitivity(variant, state)["firm_mw"]) for state in (s.normal, s.backup)))

    high_v = s.sensitivity("voltage_high", s.normal)
    low_pf = s.sensitivity("site_pf_low", s.backup)
    unity_pf = s.sensitivity("site_pf_unity", s.backup)
    low_q = s.sensitivity("existing_q_low", s.backup)
    high_q = s.sensitivity("existing_q_high", s.backup)
    b.table(f"Gemeinsame Lastspitze im bestehenden Netz bei {high} MVA",
            ["Geänderte Annahme", "Einstellung", "Lastspitze"],
            [["Spannung am Einspeisepunkt", f"{german(high_v['source_vm_pu'], 3)} pu",
              f"{joint_peak('voltage_high')} MW"],
             ["Leistungsfaktor des Betriebs", f"cos φ = {german(low_pf['site_pf'], 2)} / "
              f"{german(unity_pf['site_pf'], 2)}", f"{joint_peak('site_pf_low')} / {joint_peak('site_pf_unity')} MW"],
             ["Verhältnis Q/P der Bestandslasten", f"Faktor {german(low_q['existing_q_multiplier'], 2)} / "
              f"{german(high_q['existing_q_multiplier'], 2)}", f"{joint_peak('existing_q_low')} / "
              f"{joint_peak('existing_q_high')} MW"]], [.41, .31, .28])
    b.p(f"Bei {german(high_v['source_vm_pu'], 3)} pu steigt die Lastspitze allein im Normalbetrieb von "
        f"{normal_peak} MW auf {power(high_v['firm_mw'])} MW. Dann begrenzt die verfügbare "
        f"Einspeiseleistung den Bezug. Tabelle {b.table_no} nennt dagegen jeweils die Lastspitze, "
        "die in beiden Schaltungen möglich ist.")
    b.p("Welche Angaben für den Standort fehlen", "heading")
    b.p("Für die Anschlussentscheidung braucht der Netzbetreiber Messwerte zu Spannung und Last, "
        "Daten zu Transformator und Stufenschalter, thermische Leitungsgrenzen sowie die verfügbare "
        "Dauer- und Ersatzleistung. Der Betrieb muss seine Mindestleistung, seine Reaktionszeit und die Kommunikation mit dem Netzbetreiber klären.")
    b.p("Der Kalenderplan beruht auf einem einzigen Jahr. Wie viel Energie bei realen Störungen fehlt, "
        "hängt von deren Zeitpunkt, Dauer und Häufigkeit sowie von der Unterbrechung beim&nbsp;Umschalten&nbsp;ab.")
    b.page()

    b.p("8  Quellen", "chapter")
    b.p("Referenznetz und Lastprofile", "heading")
    b.p('Sperstad et al. beschreiben das norwegische Verteilnetz und die Zuordnung der Lastprofile '
        'im Artikel <link href="https://doi.org/10.1016/j.dib.2023.109025" color="#17687b">'
        '„Reference data set for a Norwegian medium voltage power distribution system“</link> '
        '(Data in Brief 47, 109025, 2023).')
    b.p('Die Netz- und Lastdaten sowie die veröffentlichte Lastflusslösung stammen aus dem '
        + source_link("CINELDI MV reference system") + ' von Sperstad et al. '
        '(Zenodo 7703070, Version 2023-03-06). Der Datensatz steht unter '
        '<link href="https://creativecommons.org/licenses/by/4.0/" color="#17687b">CC BY 4.0</link>.')
    b.p("Für die Studie wurde das Netz in pandapower abgebildet und um den Industriebetrieb, "
        "die Ersatzschaltung und Varianten für Spannung, Einspeiseleistung und Parallelleitungen ergänzt.")
    b.p("Spannungsband und Netzbetrieb", "heading")
    b.p('Der <link href="https://www.sintef.no/globalassets/project/cineldi/cineldi-report_5-2024-wp6_case-study.pdf" '
        'color="#17687b">CINELDI-Bericht 05:2024 von SINTEF</link> beschreibt den Netzfall und '
        'dient als Bezug für das gewählte Spannungsband.')
    b.p("Flexible Netzanschlüsse", "heading")
    b.p('<link href="https://www.netze-bw.de/netzanschluss/flexible-netzanschlussvereinbarung" '
        'color="#17687b">Netze BW</link> erläutert, wie sich der Leistungsbezug in einer flexiblen '
        'Netzanschlussvereinbarung regeln lässt. Die Bezugsgrenzen dieser Studie ergeben sich aus dem '
        'Modell und übernehmen keine Vertragsbedingungen des Netzbetreibers.')
    b.p("Ergebnisse und Berechnungsgrundlagen", "heading")
    b.p("Die Ergebnistabellen im Projekt enthalten die Lastflüsse des Bestands, die Bezugsgrenzen, "
        "die Sensitivitäten und die Nachrechnungen. Die Stundenwerte für den flexiblen Bezug und das "
        "Betreiberkommando bilden die Grundlage für den Vergleich am kritischen Tag in Kapitel 5.")

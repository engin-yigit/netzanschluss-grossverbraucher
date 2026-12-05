"""Plot the selected supply path and critical day from recorded result tables."""
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MultipleLocator
import networkx as nx
import numpy as np
import pandas as pd

from .config import CONFIG
from .plotstyle import CONTROL, CRITICAL, GRID, REFERENCE, REINFORCEMENT, TEXT, figure_style
from .reference_model import read_reference


def german_decimal(value, places=1):
    return f"{value:.{places}f}".replace(".", ",")


def reference_scenario(tables):
    curve = pd.read_csv(tables / "review_source_curve.csv")
    backup = CONFIG["network"]["selected_backup"]
    capacity = CONFIG["sources"]["capacity_cases_mva"][-1]
    selected = curve.loc[
        (curve["case"] == f"backup_{backup}")
        & (curve["variant"] == "reference")
        & (curve["source_cap_mva"] == capacity)
    ]
    if len(selected) != 1:
        raise ValueError("The selected reference scenario is missing or ambiguous")
    return selected.iloc[0], capacity


def line_diagram(tables, output):
    lengths = pd.read_csv(tables / "delivery_line_lengths.csv")
    segments = [tuple(int(bus) for bus in line.split("–")) for line in lengths["line"]]
    if len(segments) != 3 or segments[1][1] != segments[2][0]:
        raise ValueError("The stored reinforcement segments cannot be shown in the selected path diagram")
    main, lost_line_end = CONFIG["network"]["main_line"]
    customer = CONFIG["network"]["site_bus"]
    backup = CONFIG["network"]["selected_backup"]
    capacity = CONFIG["sources"]["capacity_cases_mva"][-1]
    curve = pd.read_csv(tables / "review_source_curve.csv")
    normal = curve.loc[(curve["case"] == "normal") & (curve["variant"] == "reference")
                       & (curve["source_cap_mva"] == capacity)]
    if len(normal) != 1 or not str(normal.iloc[0]["internal_limit"]).startswith("voltage:"):
        raise ValueError("The expected normal-operation voltage limit is missing")
    voltage_bus = int(normal.iloc[0]["internal_limit"].split(":", 1)[1])
    branch_bus, tie_bus = 47, 61
    nodes = [main, lost_line_end, 45, customer, branch_bus, *segments[0], *segments[1], segments[2][1], tie_bus, backup]
    if len(set(nodes)) != len(nodes):
        raise ValueError("The selected diagram requires distinct displayed nodes")

    data = read_reference()
    graph = nx.from_pandas_edgelist(data.branches, "f_bus", "t_bus")
    path = nx.shortest_path(graph, main, backup)
    if [node for node in path if node in nodes] != nodes:
        raise ValueError("The displayed supply path does not match the archive")
    branch = nx.shortest_path(graph, branch_bus, voltage_bus)
    if set(branch[1:]).intersection(path):
        raise ValueError("The voltage-critical branch does not leave the supply path at the displayed bus")
    switch = data.switches.loc[(data.switches.f_bus == backup) & (data.switches.t_bus == tie_bus)]
    if len(switch) != 1 or switch.disconnector_closed.item():
        raise ValueError("The restoration tie must be normally open at the displayed buses")

    with figure_style():
        fig = Figure(figsize=(11, 3.25), facecolor="white")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(-.5, 11.6), ylim=(-1.75, 2.08))
        ax.axis("off")
        x = dict(zip(nodes, range(len(nodes))))
        for left, right in zip(nodes, nodes[1:]):
            a, b = x[left], x[right]
            if right == backup:
                ax.plot([a, a + .35, a + .62], [0, 0, .21], color=REFERENCE, lw=1.8)
                ax.plot([b - .28, b], [0, 0], color=REFERENCE, lw=1.8)
                ax.scatter([a + .35, b - .28], [0, 0], s=14, color=REFERENCE, zorder=3)
            else:
                direct = graph.has_edge(left, right)
                ax.plot([a, b], [0, 0], color=CRITICAL if left == main else REFERENCE,
                        lw=1.8, ls="-" if direct else (0, (3, 2)))
            if (left, right) in segments:
                ax.plot([a, b], [-.22, -.22], color=REINFORCEMENT, lw=2.3)
                ax.plot([a, a], [-.22, 0], color=REINFORCEMENT, lw=1)
                ax.plot([b, b], [-.22, 0], color=REINFORCEMENT, lw=1)

        for node, position in x.items():
            ax.plot([position, position], [-.09, .09], color=TEXT, lw=2)
            label_position = position - .08 if node == branch_bus else position
            ax.text(label_position, .16, str(node), ha="right" if node == branch_bus else "center", va="bottom",
                    weight="bold" if node in {main, customer, backup} else "normal")

        branch_x = x[branch_bus]
        ax.plot([branch_x, branch_x, branch_x + .9], [0, .98, .98], color=REFERENCE, lw=1.5, ls=(0, (3, 2)))
        ax.plot([branch_x + .9, branch_x + .9], [.88, 1.08], color=TEXT, lw=2)
        ax.text(branch_x + 1.04, .96, f"Knoten {voltage_bus}\nSpannungsgrenze im Normalbetrieb",
                ha="left", va="center", size=9)
        ax.annotate("", (x[customer], -.62), (x[customer], -.04),
                    arrowprops={"arrowstyle": "-|>", "color": CONTROL, "lw": 1.8})
        ax.text(x[customer], -.75, "Neuer Industrieverbraucher", ha="center", va="top", color=CONTROL, size=9)
        ax.text(0, 1.49, f"Normaleinspeisung · Knoten {main}", ha="left", weight="bold")
        ax.text(0, 1.17, f"Szenario: Ausfall Leitung {main}–{lost_line_end}", ha="left", size=9, color=CRITICAL)
        ax.text(11, 1.49, f"Ersatzversorgung · Knoten {backup}", ha="right", weight="bold")
        ax.text(11, 1.17, "Kuppelschalter im Normalbetrieb offen", ha="right", size=9)
        ax.text(11, -.75, "Grün: geprüfte Parallelkreise", ha="right", va="top",
                color=REINFORCEMENT, size=9)
        ax.text(0, -1.41, f"Referenznetz · {german_decimal(CONFIG['network']['nominal_kv'], 0)} kV · "
                "Ausschnitt ohne Maßstab · gestrichelte Abschnitte verkürzt",
                ha="left", size=9, color=REFERENCE)
        fig.subplots_adjust(left=.025, right=.975, top=.985, bottom=.02)
        fig.savefig(output, dpi=160)


def critical_day(tables, output):
    selected, capacity = reference_scenario(tables)
    zone = CONFIG["demand"]["timezone"]
    critical = pd.Timestamp(selected.critical_utc).tz_convert(zone)
    start = critical.normalize()
    end = start + pd.DateOffset(days=1)

    def day_data(filename, columns, **selection):
        frame = pd.read_csv(tables / filename, usecols=["utc_start", *columns, *selection])
        for key, value in selection.items():
            frame = frame.loc[frame[key] == value]
        frame.index = pd.to_datetime(frame.utc_start, utc=True).dt.tz_convert(zone)
        frame = frame.loc[(frame.index >= start) & (frame.index < end)].sort_index()
        if not frame.index.equals(pd.date_range(start, end, freq="1h", inclusive="left")):
            raise ValueError(f"Incomplete critical day in {filename}")
        return frame

    backup = CONFIG["network"]["selected_backup"]
    flexible = day_data("connection_hourly.csv.gz", ["request_mw", "flexible_mw"],
                        source_cap_mva=capacity, case=f"backup_{backup}")
    dispatch = day_data("delivery_transfer_hourly.csv.gz",
                        ["normal_mw", "transfer_mw", "transfer_max_line_pct", "transfer_max_line_pct_without_command"],
                        source_cap_mva=capacity)
    transfer_summary = pd.read_csv(tables / "delivery_transfer_option.csv")
    normal_peak = transfer_summary.loc[transfer_summary.source_cap_mva == capacity, "normal_firm_peak_mw"]
    if len(normal_peak) != 1:
        raise ValueError("The reference normal profile is missing or ambiguous")
    hour_edges = np.append((flexible.index - start).total_seconds() / 3600, (end - start).total_seconds() / 3600)
    critical_hour = (critical - start).total_seconds() / 3600
    request = german_decimal(CONFIG["demand"]["request_mw"])

    with figure_style():
        fig = Figure(figsize=(10.5, 6), facecolor="white")
        FigureCanvasAgg(fig)
        upper, lower = fig.subplots(2, 1, sharex=True)
        for ax in (upper, lower):
            ax.axvspan(critical_hour, critical_hour + 1, color=REFERENCE, alpha=.1, ec="none", zorder=0)
            ax.spines[["right", "top"]].set_visible(False)
            ax.spines[["left", "bottom"]].set_color(REFERENCE)
            ax.grid(axis="y", color=GRID)
            ax.set_xlim(hour_edges[0], hour_edges[-1])
            ax.set_axisbelow(True)

        upper.stairs(flexible.request_mw, hour_edges, baseline=None, color=REFERENCE, ls=":", lw=2,
                     label=f"Szenario: Bedarf bei {request} MW")
        upper.stairs(flexible.flexible_mw, hour_edges, baseline=None, color=CONTROL, ls="--", lw=1.8,
                     label=f"Stündlich zulässig ({request} MW Bedarf)")
        upper.stairs(dispatch.normal_mw, hour_edges, baseline=None, color=REFERENCE, lw=1.8,
                     label=f"Normalprofil bei {german_decimal(normal_peak.item(), 3)} MW")
        upper.stairs(dispatch.transfer_mw, hour_edges, baseline=None, color=CONTROL, lw=2.1,
                     label="Bezug nach Betreiberkommando")
        upper.set(ylabel="Bezug [MW]", ylim=(0, max(flexible.request_mw) * 1.14))
        upper.yaxis.set_major_locator(MultipleLocator(.5))
        upper.yaxis.set_major_formatter(FuncFormatter(lambda value, _: german_decimal(value)))
        upper.legend(loc="lower center", bbox_to_anchor=(.5, 1.02), ncols=2, frameon=False, fontsize=9)

        lower.axhline(100, color=REFERENCE, lw=1.2, ls="--", label="Dauerstromgrenze")
        lower.stairs(dispatch.transfer_max_line_pct_without_command, hour_edges, baseline=None,
                     color=CRITICAL, lw=1.8, label="Normalprofil ohne Begrenzung")
        lower.stairs(dispatch.transfer_max_line_pct, hour_edges, baseline=None, color=CONTROL,
                     lw=2.1, label="Nach Betreiberkommando")
        lower.set(ylabel="Höchste Leitungsauslastung [%]",
                  xlabel=f"Stundenbeginn [h] · {start:%d.%m.%Y} · Oslo (Ortszeit)")
        lower.yaxis.set_major_locator(MultipleLocator(10))
        lower.yaxis.set_major_formatter(FuncFormatter(lambda value, _: german_decimal(value, 0)))
        lower.xaxis.set_major_locator(MultipleLocator(2))
        lower.legend(loc="lower center", bbox_to_anchor=(.5, 1.02), ncols=3, frameon=False, fontsize=9)
        fig.text(.11, .02, f"Referenzdaten · Szenario Ersatzversorgung · Annahme: "
                 f"{german_decimal(capacity)} MVA am Einspeisepunkt · grau: kritische Stunde",
                 color=REFERENCE, size=9)
        fig.subplots_adjust(left=.11, right=.98, bottom=.13, top=.88, hspace=.58)
        fig.savefig(output, dpi=160)


def main(tables, output_dir):
    tables = Path(tables)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    line_diagram(tables, output_dir / "netzschema.png")
    critical_day(tables, output_dir / "kritischer_tag.png")

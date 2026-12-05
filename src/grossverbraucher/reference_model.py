"""Load the published CINELDI 22 kV case and build balanced AC operating states."""

from dataclasses import dataclass
from hashlib import md5
from math import pi, sqrt
from pathlib import Path
from zipfile import ZipFile

import networkx as nx
import numpy as np
import pandas as pd
import pandapower as pp

from .config import CONFIG, ROOT


ARCHIVE = ROOT / "data" / "raw" / "CINELDI_MV_reference_system_v_2023-03-06.zip"
ARCHIVE_MD5 = "d338e28578a8ee3cdbcde5e1fec6f958"
GRID = "CINELDI_MV_reference_grid_"
SYSTEM = "CINELDI_MV_reference_system_"
BASE_MVA = CONFIG["network"]["base_mva"]
KV = CONFIG["network"]["nominal_kv"]
HZ = CONFIG["network"]["frequency_hz"]
MAIN = CONFIG["network"]["main_bus"]
MAIN_LINE = tuple(CONFIG["network"]["main_line"])
BACKUP_BUSES = tuple(CONFIG["network"]["backup_buses"])
LINE_RESULTS = ["p_from_mw", "q_from_mvar", "p_to_mw", "q_to_mvar"]


@dataclass
class ReferenceData:
    buses: pd.DataFrame
    branches: pd.DataFrame
    switches: pd.DataFrame
    branch_solution: pd.DataFrame
    demand_mw: pd.DataFrame
    demand_mvar: pd.DataFrame
    source_hour_labels: pd.Series


def read_reference(archive=ARCHIVE):
    if md5(archive.read_bytes()).hexdigest() != ARCHIVE_MD5:
        raise ValueError("CINELDI source archive does not match Zenodo record 7703070")
    with ZipFile(archive) as source:
        buses = pd.read_csv(source.open(GRID + "base_bus.csv"), sep=";").set_index("bus_i", verify_integrity=True)
        branches = pd.read_csv(source.open(GRID + "base_branch.csv"), sep=";")
        lengths = pd.read_csv(source.open(GRID + "base_branch_extra.csv"), sep=";")
        solution = pd.read_csv(source.open(GRID + "base_branch_pf_sol.csv"), sep=";")
        switches = pd.read_csv(source.open(SYSTEM + "switchgear.csv"), sep=";")
        mapping = pd.read_csv(source.open("mapping_loads_to_CINELDI_MV_reference_grid.csv"), sep=";")
        shapes = pd.read_csv(source.open("load_data_CINELDI_MV_reference_system.csv"), sep=";")

    if (len(buses), len(branches), len(lengths), len(solution)) != (124, 123, 123, 123):
        raise ValueError("Unexpected reference grid dimensions")
    if not (buses.base_kV.eq(KV).all() and list(buses.index[buses.bus_type == 3]) == [MAIN]):
        raise ValueError("Unexpected voltage level or main supply")
    if buses[["Gs", "Bs"]].ne(0).any().any() or branches[["tap", "shift"]].ne(0).any().any():
        raise ValueError("Unexpected shunt or transformer element in the reference grid")
    buses["Vmin"] = CONFIG["network"]["voltage_min_pu"]
    buses["Vmax"] = CONFIG["network"]["voltage_max_pu"]
    branches["length_km"] = lengths.length_km
    if not (branches[["length_km", "rate_A"]].gt(0).all().all() and branches.br_status.eq(1).all()):
        raise ValueError("Invalid line length, rating or published benchmark status")

    existing = mapping.loc[mapping.existing_load].set_index("bus_i", verify_integrity=True)
    if set(existing.index) != set(buses.index[buses.Pd > 0]) or len(existing) != 54:
        raise ValueError("Load series must cover each of the 54 existing demand buses")
    labels = shapes.pop("Time")
    days = pd.to_datetime(labels.str.slice(0, 8), format="%d/%m/%y")
    hours = labels.str.slice(9).astype(int)
    if not hours.between(1, 24).all():
        raise ValueError("Unexpected hour-ending labels")
    starts = days + pd.to_timedelta(hours - 1, unit="h")
    utc = pd.DatetimeIndex(starts).tz_localize(CONFIG["demand"]["timezone"], ambiguous="infer").tz_convert("UTC")
    if len(utc) != 8760 or not utc.equals(pd.date_range(utc[0], periods=8760, freq="h")):
        raise ValueError("Expected a continuous year of 8,760 hourly intervals")
    norm = shapes.loc[:, existing.time_series_ID.astype(str)].copy()
    norm.columns = existing.index
    norm.index = utc
    if not np.isfinite(norm).all().all() or not ((norm >= 0) & (norm <= 1)).all().all():
        raise ValueError("An existing load uses an invalid normalized hourly profile")
    labels.index = utc
    return ReferenceData(
        buses, branches, switches, solution,
        norm.mul(buses.Pd.reindex(existing.index), axis="columns"),
        norm.mul(buses.Qd.reindex(existing.index), axis="columns"), labels,
    )


def make_network(data, *, backup=None, source_vm=CONFIG["sources"]["reference_vm_pu"], benchmark=False):
    """Restore the entire load tree via one published backup node after loss of line 1–2."""
    if backup is not None and (backup not in BACKUP_BUSES or benchmark):
        raise ValueError("Choose one documented backup node for an operating case")
    source = MAIN if backup is None else backup
    net = pp.create_empty_network(sn_mva=BASE_MVA, f_hz=HZ)
    for bus in data.buses.itertuples():
        pp.create_bus(net, bus.base_kV, index=bus.Index, name=str(bus.Index))
    line_by_edge = {}
    graph = nx.Graph()
    graph.add_nodes_from(data.buses.index)
    z_base = KV ** 2 / BASE_MVA
    for row in data.branches.itertuples():
        key = frozenset([row.f_bus, row.t_bus])
        available = backup is None or key != frozenset(MAIN_LINE)
        name = f"{row.f_bus}–{row.t_bus}"
        pp.create_line_from_parameters(
            net, row.f_bus, row.t_bus, row.length_km,
            r_ohm_per_km=row.br_r * z_base / row.length_km,
            x_ohm_per_km=row.br_x * z_base / row.length_km,
            c_nf_per_km=1e9 * row.br_b / (2 * pi * HZ * z_base * row.length_km),
            max_i_ka=row.rate_A / (sqrt(3) * KV),
            index=row.Index, name=name, in_service=available,
        )
        if available:
            graph.add_edge(row.f_bus, row.t_bus)
        line_by_edge[key] = row.Index

    for switch in data.switches.itertuples(index=False):
        closed = benchmark or switch.disconnector_closed or switch.f_bus == backup
        edge = (switch.f_bus, switch.t_bus)
        if backup is not None and frozenset(edge) == frozenset(MAIN_LINE):
            closed = False
        pp.create_switch(
            net, switch.f_bus, line_by_edge[frozenset(edge)], et="l", closed=closed,
            type="CB" if switch.circuit_breaker else "DS",
        )
        if not closed and graph.has_edge(*edge):
            graph.remove_edge(*edge)

    load_buses = data.demand_mw.columns
    supplied = nx.node_connected_component(graph, source)
    if set(load_buses) - supplied or not nx.is_tree(graph.subgraph(supplied)):
        raise ValueError("The operating state must be radial and supply all 54 load buses")
    pp.create_ext_grid(net, source, vm_pu=source_vm)
    for bus in load_buses:
        demand = data.buses.loc[bus]
        pp.create_load(net, bus, p_mw=demand.Pd, q_mvar=demand.Qd, index=bus)
    return net


def apply_demands(net, active, reactive):
    net.load.loc[:, "p_mw"] = active.reindex(net.load.index)
    net.load.loc[:, "q_mvar"] = reactive.reindex(net.load.index)


def compare_published_solution(data):
    case = make_network(data, benchmark=True)
    pp.runpp(case, calculate_voltage_angles=CONFIG["solver"]["calculate_voltage_angles"], tolerance_mva=CONFIG["solver"]["tolerance_mva"], numba=False)
    voltage_error = (case.res_bus.vm_pu - data.buses.Vm).abs().max()
    angle_error = (case.res_bus.va_degree - data.buses.Va).abs().max()
    flow_error = (case.res_line[LINE_RESULTS] - data.branch_solution[LINE_RESULTS]).abs().max().max()
    if not (voltage_error <= 1e-7 and angle_error <= 1e-5 and flow_error <= 1e-6):
        raise ValueError(f"Published comparison failed: ΔV={voltage_error}, Δangle={angle_error}, Δflow={flow_error}")
    return case, float(voltage_error), float(angle_error), float(flow_error)

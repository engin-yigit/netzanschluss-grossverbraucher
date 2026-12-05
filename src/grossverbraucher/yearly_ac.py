"""Batch balanced AC power flow using the admittances of the pandapower model."""

from dataclasses import dataclass
from math import acos, sqrt, tan

import numpy as np
import pandapower as pp
from scipy.sparse.linalg import splu

from .config import CONFIG
from .connection_options import SITE_BUS, SITE_PF
from .reference_model import BASE_MVA, KV, make_network


@dataclass
class YearFlow:
    source_mva: np.ndarray
    min_vm_pu: np.ndarray
    max_vm_pu: np.ndarray
    max_line_ratio: np.ndarray
    voltage_ratio: np.ndarray
    voltage_bus: np.ndarray
    line_name: np.ndarray
    line_peak_amp: np.ndarray
    line_peak_ratio: np.ndarray

    @property
    def network_ratio(self):
        return np.maximum(self.voltage_ratio, self.max_line_ratio)

    def unsafe(self, source_cap=np.inf):
        return (self.network_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]) | (self.source_mva > source_cap + CONFIG["solver"]["flow_source_mva_tolerance"])


class YearlyAC:
    def __init__(self, data, backup, source_vm=CONFIG["sources"]["reference_vm_pu"], site_pf=SITE_PF, existing_q_scale=1.0, parallel_lines=()):
        self.net = make_network(data, backup=backup, source_vm=source_vm)
        if not set(parallel_lines).issubset(self.net.line.name):
            raise ValueError("An unknown line was selected for reinforcement")
        self.net.line.loc[self.net.line.name.isin(parallel_lines), "parallel"] = 2
        pp.runpp(self.net, numba=False, calculate_voltage_angles=CONFIG["solver"]["calculate_voltage_angles"])

        # The installed pandapower version supplies active branches and auxiliary buses
        # at open line terminals. Reusing them preserves charging of energized stubs.
        internal = self.net._ppc["internal"]
        ybus = internal["Ybus"].tocsc()
        if len(internal["ref"]) != 1 or self.net.sn_mva != BASE_MVA:
            raise ValueError("The model requires one slack and the published power base")
        self.slack = int(internal["ref"][0])
        self.source_vm = source_vm
        pq = np.delete(np.arange(ybus.shape[0]), self.slack)
        self.pq = pq
        self.factor = splu(ybus[pq, :][:, pq])
        self.no_load = self.factor.solve(-ybus[pq, self.slack].toarray().ravel() * source_vm)
        self.source_row = ybus[self.slack, :].tocsr()
        self.yf = internal["Yf"].tocsr()
        self.yt = internal["Yt"].tocsr()
        self.site_q_per_p = tan(acos(site_pf))

        lookup = self.net._pd2ppc_lookups["bus"]
        bus_ids = self.net.bus.index.to_numpy()
        active_bus = (lookup[bus_ids] >= 0) & (lookup[bus_ids] < ybus.shape[0])
        self.bus_ids = bus_ids[active_bus]
        self.bus_positions = lookup[self.bus_ids]
        self.voltage_limits = data.buses.loc[self.bus_ids, ["Vmin", "Vmax"]].to_numpy()
        self.site = int(lookup[SITE_BUS])
        demand_buses = lookup[data.demand_mw.columns.to_numpy()]
        if not set(demand_buses) <= set(pq) or self.site not in pq:
            raise ValueError("An existing load or bus 46 is not supplied")
        self.specified = np.zeros((ybus.shape[0], len(data.demand_mw)), dtype=complex)
        load = data.demand_mw.to_numpy() + 1j * existing_q_scale * data.demand_mvar.to_numpy()
        self.specified[demand_buses] = -load.T / BASE_MVA
        active_lines = self.net.line.loc[internal["branch_is"]]
        self.line_names = active_lines.name.to_numpy()
        self.line_amp = 1000 * (active_lines.max_i_ka * active_lines.parallel * active_lines.df).to_numpy()
        self.base_amp = 1000 * BASE_MVA / (sqrt(3) * KV)

    def solve(self, site_mw, hours=slice(None)):
        specified = self.specified[:, hours].copy()
        specified[self.site] -= np.asarray(site_mw) * complex(1, self.site_q_per_p) / BASE_MVA
        demand = specified[self.pq]
        voltage = np.broadcast_to(self.no_load[:, None], demand.shape).copy()
        for _ in range(CONFIG["solver"]["fixed_point_iterations"]):
            next_voltage = self.no_load[:, None] + self.factor.solve(np.conj(demand / voltage))
            if np.max(np.abs(next_voltage - voltage)) < CONFIG["solver"]["fixed_point_tolerance"]:
                break
            voltage = next_voltage
        else:
            raise ValueError("The AC batch did not converge")
        full = np.empty_like(specified)
        full[self.slack] = self.source_vm
        full[self.pq] = next_voltage

        source_mva = self.source_vm * np.abs((self.source_row @ full).ravel()) * BASE_MVA
        vm = np.abs(full[self.bus_positions])
        v_ratio = np.maximum(self.voltage_limits[:, 0, None] / vm, vm / self.voltage_limits[:, 1, None])
        amp = self.base_amp * np.maximum(np.abs(self.yf @ full), np.abs(self.yt @ full))
        load_ratio = amp / self.line_amp[:, None]
        return YearFlow(
            source_mva, vm.min(axis=0), vm.max(axis=0), load_ratio.max(axis=0),
            v_ratio.max(axis=0), self.bus_ids[v_ratio.argmax(axis=0)],
            self.line_names[load_ratio.argmax(axis=0)], amp.max(axis=1), load_ratio.max(axis=1),
        )

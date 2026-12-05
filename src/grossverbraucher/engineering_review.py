"""Source capacity envelopes, electrical sensitivities and reinforcement cases."""

from dataclasses import dataclass
from itertools import combinations
from math import acos, floor, hypot, tan

import numpy as np
import pandas as pd
import pandapower as pp
from scipy.optimize import brentq

from .config import CONFIG, RESULTS
from .baseline import SELECTED_BACKUP
from .connection_options import REQUEST_MW, SITE_BUS, SITE_PF, demand_factors
from .reference_model import ROOT, apply_demands, make_network, read_reference
from .yearly_ac import YearlyAC


SOURCE_SWEEP = np.arange(*CONFIG["sources"]["sweep_mva"])


@dataclass(frozen=True)
class Conditions:
    backup: int | None
    voltage: float = CONFIG["sources"]["reference_vm_pu"]
    site_pf: float = SITE_PF
    q_scale: float = 1.0
    parallels: tuple[str, ...] = ()

    @property
    def state(self):
        return "normal" if self.backup is None else f"backup_{self.backup}"

    def model(self, data):
        return YearlyAC(data, self.backup, self.voltage, self.site_pf, self.q_scale, self.parallels)


class FirmEnvelope:
    def __init__(self, case, profile):
        self.case = case
        self.profile = profile
        self.base = case.solve(0)
        self.evaluated = {}
        if self.base.unsafe().any():
            self.network_peak = None
        else:
            hi = next((p for p in CONFIG["sensitivity"]["network_brackets_mw"] if self.evaluate(p)[0] > 1), None)
            if hi is None:
                raise ValueError("No internal limit was bracketed up to 8 MW")
            self.network_peak = brentq(lambda p: self.evaluate(p)[0] - 1, 0, hi, xtol=CONFIG["solver"]["root_xtol"])

    def evaluate(self, peak):
        if peak not in self.evaluated:
            flow = self.case.solve(peak * self.profile)
            network_hour = int(flow.network_ratio.argmax())
            source_hour = int(flow.source_mva.argmax())
            if flow.voltage_ratio[network_hour] >= flow.max_line_ratio[network_hour]:
                element = f"voltage:{flow.voltage_bus[network_hour]}"
            else:
                element = f"line:{flow.line_name[network_hour]}"
            self.evaluated[peak] = (float(flow.network_ratio[network_hour]), float(flow.source_mva[source_hour]),
                                    network_hour, source_hour, element)
        return self.evaluated[peak]

    def at_capacity(self, cap, times):
        base_v = self.base.voltage_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]
        base_i = self.base.max_line_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]
        base_s = self.base.source_mva > cap + CONFIG["solver"]["flow_source_mva_tolerance"]
        base = {"base_violation_hours": int((base_v | base_i | base_s).sum()),
                "base_voltage_hours": int(base_v.sum()), "base_thermal_hours": int(base_i.sum()),
                "base_source_hours": int(base_s.sum()), "base_source_peak_mva": self.base.source_mva.max()}
        if base["base_violation_hours"]:
            return {**base, "status": "existing_load_infeasible"}
        _, plateau, internal_hour, _, internal_limit = self.evaluate(self.network_peak)
        if cap >= plateau:
            peak, hour, limit = self.network_peak, internal_hour, internal_limit
        else:
            peak = brentq(lambda p: self.evaluate(p)[1] - cap, 0, self.network_peak, xtol=CONFIG["solver"]["root_xtol"])
            hour, limit = self.evaluate(peak)[3], "source_mva"
        verified = floor(CONFIG["solver"]["firm_rounding_per_mw"] * peak) / CONFIG["solver"]["firm_rounding_per_mw"]
        load_ratio, source, *_ = self.evaluate(verified)
        if load_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"] or source > cap + CONFIG["solver"]["flow_source_mva_tolerance"]:
            raise ValueError("The rounded firm profile failed annual validation")
        return {**base, "status": "feasible", "firm_mw": verified, "threshold_mw": peak,
                "limit": limit, "critical_utc": times[hour], "network_only_mw": self.network_peak,
                "source_plateau_mva": plateau, "internal_limit": internal_limit}


def fresh_check(data, conditions, powers, batch, hours, label, audit):
    for i in sorted(set(int(h) for h in hours)):
        net = make_network(data, backup=conditions.backup, source_vm=conditions.voltage)
        net.line.loc[net.line.name.isin(conditions.parallels), "parallel"] = 2
        apply_demands(net, data.demand_mw.iloc[i], data.demand_mvar.iloc[i] * conditions.q_scale)
        pp.create_load(net, SITE_BUS, p_mw=powers[i], q_mvar=powers[i] * tan(acos(conditions.site_pf)))
        pp.runpp(net, numba=False, calculate_voltage_angles=CONFIG["solver"]["calculate_voltage_angles"], tolerance_mva=CONFIG["solver"]["tolerance_mva"], max_iteration=CONFIG["solver"]["fresh_max_iterations"])
        if not np.allclose(net.res_load[["p_mw", "q_mvar"]], net.load[["p_mw", "q_mvar"]], atol=1e-9, rtol=0):
            raise ValueError("An independent solution changed the specified active or reactive load")
        vmax = net.res_bus.vm_pu.max()
        vmin = net.res_bus.vm_pu.min()
        currents = net.res_line[["i_from_ka", "i_to_ka"]].max(axis=1)
        line_load = (currents / (net.line.max_i_ka * net.line.parallel * net.line.df)).max()
        source = hypot(*net.res_ext_grid.loc[0, ["p_mw", "q_mvar"]])
        delta = np.abs(np.array([vmin, vmax, line_load, source]) -
                       np.array([batch.min_vm_pu[i], batch.max_vm_pu[i], batch.max_line_ratio[i], batch.source_mva[i]]))
        if np.any(delta > np.array(CONFIG["solver"]["fresh_validation_tolerance"])):
            raise ValueError(f"New pandapower model disagrees for {label}: {delta}")
        audit.append({"case": conditions.state, "check": label, "timestamp_utc": data.demand_mw.index[i],
                      "site_mw": powers[i], "min_vm_pu": vmin, "max_vm_pu": vmax,
                      "max_line_pct": 100 * line_load, "source_mva": source,
                      "delta_min_vm_pu": delta[0], "delta_max_vm_pu": delta[1],
                      "delta_line_ratio": delta[2], "delta_source_mva": delta[3]})


def sensitivity(data, profile, audit):
    v_low, v_ref, v_high = CONFIG["sources"]["voltage_cases_pu"]
    choices = CONFIG["sensitivity"]
    variants = [
        ("reference", v_ref, SITE_PF, 1.0), ("voltage_low", v_low, SITE_PF, 1.0), ("voltage_high", v_high, SITE_PF, 1.0),
        ("site_pf_low", v_ref, choices["site_pf_low"], 1.0), ("site_pf_unity", v_ref, choices["site_pf_unity"], 1.0),
        ("existing_q_low", v_ref, SITE_PF, choices["existing_q_low"]), ("existing_q_high", v_ref, SITE_PF, choices["existing_q_high"]),
    ]
    times = data.demand_mw.index
    curves = []
    rows = []
    for backup in (None, SELECTED_BACKUP):
        for tag, v, pf, q in variants:
            settings = Conditions(backup, v, pf, q)
            model = settings.model(data)
            envelope = FirmEnvelope(model, profile)
            capacities = SOURCE_SWEEP if tag == "reference" else tuple(CONFIG["sources"]["capacity_cases_mva"])
            for capacity in capacities:
                result = envelope.at_capacity(capacity, times)
                row = {"case": settings.state, "variant": tag, "source_vm_pu": v,
                       "site_pf": pf, "existing_q_multiplier": q, "source_cap_mva": capacity, **result}
                if tag == "reference":
                    curves.append(row)
                if capacity in CONFIG["sources"]["capacity_cases_mva"]:
                    rows.append(row)
                if capacity == CONFIG["sources"]["capacity_cases_mva"][1] or (tag == "reference" and capacity == CONFIG["sources"]["capacity_cases_mva"][0]):
                    injection = profile * result.get("firm_mw", 0)
                    flow = model.solve(injection)
                    fresh_check(data, settings, injection, flow,
                                [flow.source_mva.argmax(), flow.network_ratio.argmax()],
                                f"firm_{tag}_{capacity:g}", audit)
            print(f"{settings.state} {tag}: annual margins checked", flush=True)
    return pd.DataFrame(curves), pd.DataFrame(rows)


def risk_snapshot(flow, times):
    return {"required_source_mva": flow.source_mva.max(), "source_peak_utc": times[flow.source_mva.argmax()],
            "min_vm_pu": flow.min_vm_pu.min(), "max_vm_pu": flow.max_vm_pu.max(),
            "max_line_pct": 100 * flow.max_line_ratio.max(),
            "voltage_violation_hours": int((flow.voltage_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]).sum()),
            "line_violation_hours": int((flow.max_line_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]).sum()),
            "grid_violation_hours": int(flow.unsafe().sum())}


def reinforcement(data, profile, audit):
    times = data.demand_mw.index
    request = REQUEST_MW * profile
    trials = []
    line_rows = []
    configurations = [Conditions(backup, v) for backup in (None, SELECTED_BACKUP) for v in CONFIG["sources"]["voltage_cases_pu"]]
    backup_base = Conditions(SELECTED_BACKUP).model(data)
    original = backup_base.solve(request)
    candidates = tuple(backup_base.line_names[original.line_peak_ratio > 1])
    configurations.extend(Conditions(SELECTED_BACKUP, v, parallels=circuits)
                          for v in CONFIG["sources"]["voltage_cases_pu"][1:] for count in range(1, len(candidates) + 1)
                          for circuits in combinations(candidates, count))
    configurations.extend(Conditions(None, v, parallels=candidates) for v in CONFIG["sources"]["voltage_cases_pu"][1:])

    def package_margin(voltage):
        case = Conditions(None, voltage, parallels=candidates).model(data)
        return case.solve(request).network_ratio.max() - 1

    # The same physical circuits stay installed in both operating states.
    if package_margin(CONFIG["sources"]["voltage_cases_pu"][1]) > 0 and package_margin(CONFIG["sources"]["voltage_cases_pu"][2]) < 0:
        voltage_threshold = brentq(package_margin, *CONFIG["sources"]["voltage_cases_pu"][1:], xtol=CONFIG["solver"]["root_xtol"])
        rounded_voltage = np.ceil(CONFIG["solver"]["voltage_rounding_per_pu"] * voltage_threshold) / CONFIG["solver"]["voltage_rounding_per_pu"]
        configurations.append(Conditions(None, float(rounded_voltage), parallels=candidates))
    else:
        voltage_threshold = np.nan
    for settings in configurations:
        case = settings.model(data)
        base = case.solve(0)
        flow = case.solve(request)
        parallels = "|".join(settings.parallels) or "none"
        snapshot = risk_snapshot(flow, times)
        trials.append({"case": settings.state, "source_vm_pu": settings.voltage, "parallel_lines": parallels,
                       "base_grid_violation_hours": int(base.unsafe().sum()),
                       "normal_package_voltage_threshold_pu": (voltage_threshold if settings.backup is None and
                                                               settings.parallels == candidates else np.nan), **snapshot})
        fresh_check(data, settings, request, flow, [flow.source_mva.argmax(), flow.network_ratio.argmax()],
                    f"{REQUEST_MW:g}_mw_{settings.voltage}_{parallels}", audit)
        if settings.backup == SELECTED_BACKUP and settings.voltage == CONFIG["sources"]["reference_vm_pu"]:
            for i, line in enumerate(case.line_names):
                if line in candidates or flow.line_peak_ratio[i] > 1:
                    line_rows.append({"parallel_lines": parallels, "line": line, "rating_amp": case.line_amp[i],
                                      "peak_amp": flow.line_peak_amp[i], "peak_loading_pct": 100 * flow.line_peak_ratio[i]})
    return pd.DataFrame(trials), pd.DataFrame(line_rows)


def main():
    data = read_reference()
    profile = demand_factors(data.demand_mw.index)
    audit = []
    curves, sensitivities = sensitivity(data, profile, audit)
    trials, lines = reinforcement(data, profile, audit)
    outputs = {"review_source_curve.csv": curves, "review_sensitivity.csv": sensitivities,
               "review_reinforcement.csv": trials, "review_reinforcement_lines.csv": lines,
               "review_fresh_solutions.csv": pd.DataFrame(audit)}
    for filename, table in outputs.items():
        table.to_csv(RESULTS / filename, index=False, float_format="%.10g")


if __name__ == "__main__":
    main()

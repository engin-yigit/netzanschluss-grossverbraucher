"""Verify the reference solution and screen existing load before adding a customer."""

from math import hypot

import numpy as np
import pandas as pd
import pandapower as pp

from .config import CONFIG, RESULTS
from .reference_model import BACKUP_BUSES, ROOT, apply_demands, compare_published_solution, make_network, read_reference


SELECTED_BACKUP = CONFIG["network"]["selected_backup"]
VOLTAGE_CASES = tuple(CONFIG["sources"]["voltage_cases_pu"])
SOURCE_CAPS_MVA = (CONFIG["sources"]["stress_capacity_mva"], *CONFIG["sources"]["capacity_cases_mva"])
SOLVER = {key: CONFIG["solver"][key] for key in ("calculate_voltage_angles", "tolerance_mva")}
RECYCLE = CONFIG["solver"]["recycle"]


def extract_result(net, data):
    loads = net.res_load
    source = net.res_ext_grid.iloc[0]
    power_error_mw = abs(source.p_mw - loads.p_mw.sum() - net.res_line.pl_mw.sum())
    reactive_error_mvar = abs(source.q_mvar - loads.q_mvar.sum() - net.res_line.ql_mvar.sum())
    if not (net.converged and np.isfinite(loads.to_numpy()).all()):
        raise ValueError("The existing demand did not converge or had no supply")
    if max(power_error_mw, reactive_error_mvar) > 1e-6:
        raise ValueError("P or Q balance failed")

    voltages = net.res_bus.vm_pu.dropna()
    limits = data.buses.loc[voltages.index]
    loading = net.res_line.loading_percent.dropna()
    thermal = loading.idxmax()
    return {
        "demand_mw": float(loads.p_mw.sum()),
        "source_p_mw": float(source.p_mw),
        "source_q_mvar": float(source.q_mvar),
        "source_mva": hypot(source.p_mw, source.q_mvar),
        "loss_mw": float(net.res_line.pl_mw.sum()),
        "min_vm_pu": float(voltages.min()),
        "min_vm_bus": int(voltages.idxmin()),
        "max_vm_pu": float(voltages.max()),
        "voltage_violation": bool((voltages < limits.Vmin).any() or (voltages > limits.Vmax).any()),
        "max_line_pct": float(loading[thermal]),
        "max_line": net.line.at[thermal, "name"],
        "bus_21_vm_pu": float(voltages.loc[21]),
        "bus_46_vm_pu": float(voltages.loc[46]),
        "p_balance_error_mw": float(power_error_mw),
        "q_balance_error_mvar": float(reactive_error_mvar),
    }


def calculate_year(data, backup):
    net = make_network(data, backup=backup)
    times = data.demand_mw.index
    ordered_bus_ids = net.load.index
    active = data.demand_mw.loc[:, ordered_bus_ids].to_numpy()
    reactive = data.demand_mvar.loc[:, ordered_bus_ids].to_numpy()
    cold_checks = {0, int(active.sum(axis=1).argmax()), len(times) - 1}
    results = []
    for i, time in enumerate(times):
        net.load.loc[:, "p_mw"] = active[i]
        net.load.loc[:, "q_mvar"] = reactive[i]
        pp.runpp(net, **SOLVER, recycle=RECYCLE if i else None)
        result = extract_result(net, data)
        if i in cold_checks:
            cold = make_network(data, backup=backup)
            apply_demands(cold, data.demand_mw.loc[time], data.demand_mvar.loc[time])
            pp.runpp(cold, **SOLVER, numba=False)
            for calculated, independent in [(net.res_bus.vm_pu, cold.res_bus.vm_pu),
                                            (net.res_line.p_from_mw, cold.res_line.p_from_mw)]:
                if not np.allclose(calculated, independent, atol=1e-7, rtol=0, equal_nan=True):
                    raise ValueError(f"Reused model and fresh solution differ at {time}")
        results.append({"utc_start": time, "source_hour_label": data.source_hour_labels.loc[time], **result})
    return pd.DataFrame(results).set_index("utc_start")


def compare_boundaries(data, times):
    results = []
    for backup in (None, *BACKUP_BUSES):
        for vm in VOLTAGE_CASES:
            net = make_network(data, backup=backup, source_vm=vm)
            for time in times:
                apply_demands(net, data.demand_mw.loc[time], data.demand_mvar.loc[time])
                pp.runpp(net, **SOLVER, numba=False)
                row = extract_result(net, data)
                row.update({"backup_bus": backup, "source_vm_pu": vm, "utc_start": time,
                            "source_hour_label": data.source_hour_labels.loc[time]})
                for cap in SOURCE_CAPS_MVA:
                    row[f"margin_at_{cap:g}_mva"] = cap - row["source_mva"]
                results.append(row)
    return pd.DataFrame(results)


def main():
    data = read_reference()
    reference, vm_error, angle_error, flow_error = compare_published_solution(data)
    benchmark = extract_result(reference, data)
    benchmark.update({"max_abs_voltage_error_pu": vm_error, "max_abs_angle_error_deg": angle_error,
                      "max_abs_terminal_flow_error_mw_or_mvar": flow_error})

    peak_hour = data.demand_mw.sum(axis=1).idxmax()
    normal = calculate_year(data, None)
    print(f"Normal: {len(normal)} hours verified", flush=True)
    restored = calculate_year(data, SELECTED_BACKUP)
    print(f"Backup {SELECTED_BACKUP}: {len(restored)} hours verified", flush=True)
    times = list(dict.fromkeys([peak_hour, normal.min_vm_pu.idxmin(), restored.max_line_pct.idxmax(),
                                restored.min_vm_pu.idxmin()]))
    boundary = compare_boundaries(data, times)
    results = RESULTS
    results.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([benchmark]).to_csv(results / "published_comparison.csv", index=False, float_format="%.10g")
    pd.concat({"normal": normal, f"backup_{SELECTED_BACKUP}": restored}, names=["case"]).to_csv(
        results / "hourly_baseline.csv", float_format="%.10g",
    )
    boundary.to_csv(results / "source_sensitivity.csv", index=False, float_format="%.10g")
    print(f"Published maximum deviations: {vm_error:.3g} p.u., {angle_error:.3g} deg, {flow_error:.3g} MW/MVAr")


if __name__ == "__main__":
    main()

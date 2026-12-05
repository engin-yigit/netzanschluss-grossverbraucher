"""Test a preannounced import schedule using the same profile and two feeding states."""

import numpy as np
import pandas as pd

from .config import CONFIG
from .baseline import SELECTED_BACKUP
from .connection_options import REQUEST_MW, SOURCE_CAPS_MVA, curtailment_events, demand_factors
from .engineering_review import RESULTS, Conditions, fresh_check
from .reference_model import read_reference


WINTER_MONTHS = tuple(CONFIG["schedule"]["winter_months"])
STEP_MW = CONFIG["schedule"]["step_mw"]
RESERVE_MW = CONFIG["schedule"]["reserve_mw"]
STATES = ("normal", f"backup_{SELECTED_BACKUP}")


def reference_envelopes(data):
    hourly = pd.read_csv(RESULTS / "connection_hourly.csv.gz", parse_dates=["utc_start"])
    windows = pd.DataFrame(index=data.demand_mw.index)
    local = windows.index.tz_convert(CONFIG["demand"]["timezone"])
    windows["month"] = local.month
    windows["season"] = np.where(local.month.isin(WINTER_MONTHS), "cold", "warm")
    factor = demand_factors(windows.index)
    windows["window"] = np.select([factor == CONFIG["demand"]["weekday_factor"], factor == CONFIG["demand"]["saturday_factor"]], ["weekday_shift", "saturday_shift"], default="standby")
    windows["request_mw"] = REQUEST_MW * factor
    oracle = {}
    for (case, capacity), rows in hourly.groupby(["case", "source_cap_mva"], sort=False):
        indexed = rows.set_index("utc_start", verify_integrity=True)
        if not indexed.index.equals(windows.index) or not np.allclose(indexed.request_mw, windows.request_mw):
            raise ValueError("Step 4 and the calendar use different time intervals or loads")
        oracle[(case, capacity)] = indexed
    if set(oracle) != {(state, capacity) for state in STATES for capacity in SOURCE_CAPS_MVA}:
        raise ValueError("The calendar requires both states for each capacity assumption")
    return windows, oracle


def schedule(windows, joint_ceiling, capacity, withheld_month=None):
    train = windows if withheld_month is None else windows[windows.month != withheld_month]
    rows = []
    limits = {}
    for key, group in train.groupby(["season", "window"]):
        allowed = joint_ceiling.loc[group.index].min()
        full = group.request_mw.iloc[0]
        limit = full if allowed >= full - 1e-9 else max(0., np.floor((allowed - RESERVE_MW) / STEP_MW) * STEP_MW)
        limits[key] = limit
        rows.append({"source_cap_mva": capacity, "withheld_month": withheld_month, "season": key[0],
                     "window": key[1], "training_hours": len(group), "training_ceiling_mw": allowed,
                     "announced_limit_mw": limit})
    if len(limits) != 6:
        raise ValueError("All six time windows require training data")
    values = [limits[key] for key in zip(windows.season, windows.window)]
    return np.minimum(values, windows.request_mw.to_numpy()), rows


def performance(data, windows, settings, cap, mode, powers, flow, oracle):
    request = windows.request_mw.to_numpy()
    reductions = np.maximum(request - powers, 0.)
    unsafe = flow.unsafe(cap)
    v_unsafe = flow.voltage_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]
    i_unsafe = flow.max_line_ratio > 1 + CONFIG["solver"]["flow_network_tolerance"]
    s_unsafe = flow.source_mva > cap + CONFIG["solver"]["flow_source_mva_tolerance"]
    correction = np.where(unsafe, np.maximum(0., powers - oracle.flexible_mw.to_numpy()), 0.)
    table = pd.DataFrame({"utc_start": windows.index, "source_hour_label": data.source_hour_labels.to_numpy(),
                          "reduction_mw": reductions, "limiting_constraints": mode})
    events = curtailment_events(table)
    if not events.empty:
        events["case"] = settings.state
        events["source_cap_mva"] = cap
        events["plan"] = mode
    curtail_hours = int(np.count_nonzero(reductions > 0))
    if not events.empty and (events.duration_h.sum() != curtail_hours
                             or not np.isclose(events.unserved_mwh.sum(), reductions.sum())):
        raise ValueError("Calendar event energy or duration disagrees with the hourly calculation")
    summary = {"case": settings.state, "source_cap_mva": cap, "plan": mode,
               "curtailed_hours": curtail_hours, "max_reduction_mw": reductions.max(), "events": len(events),
               "longest_event_h": int(events.duration_h.max()) if not events.empty else 0,
               "max_event_mwh": float(events.unserved_mwh.max()) if not events.empty else 0.,
               "unserved_mwh": reductions.sum(), "served_mwh": powers.sum(), "requested_mwh": request.sum(),
               "unsafe_hours": int(unsafe.sum()), "undervoltage_or_overvoltage_hours": int(v_unsafe.sum()),
               "line_overload_hours": int(i_unsafe.sum()), "source_overload_hours": int(s_unsafe.sum()),
               "additional_cut_peak_mw": correction.max(), "additional_cut_mwh": correction.sum()}
    hours = pd.DataFrame({"case": settings.state, "source_cap_mva": cap, "plan": mode,
                          "utc_start": windows.index, "source_hour_label": data.source_hour_labels.to_numpy(),
                          "month": windows.month, "season": windows.season, "window": windows.window,
                          "requested_mw": request, "scheduled_mw": powers, "reduction_mw": reductions,
                          "source_mva": flow.source_mva, "min_vm_pu": flow.min_vm_pu, "max_vm_pu": flow.max_vm_pu,
                          "max_line_pct": 100 * flow.max_line_ratio, "worst_line": flow.line_name,
                          "voltage_unsafe": v_unsafe, "line_unsafe": i_unsafe, "source_unsafe": s_unsafe,
                          "unsafe": unsafe, "additional_cut_mw": correction})
    return summary, events, hours


def main():
    data = read_reference()
    windows, oracle = reference_envelopes(data)
    audit, plan_rows, summaries, all_events, all_hours = [], [], [], [], []
    for cap in SOURCE_CAPS_MVA:
        joint = pd.concat([oracle[(state, cap)].flexible_mw for state in STATES], axis=1).min(axis=1)
        fitted, rows = schedule(windows, joint, cap)
        plan_rows.extend(rows)
        withheld = np.empty(len(windows))
        for month in range(1, 13):
            prediction, rows = schedule(windows, joint, cap, month)
            mask = windows.month == month
            withheld[mask] = prediction[mask]
            plan_rows.extend(rows)
        for backup in (None, SELECTED_BACKUP):
            settings = Conditions(backup)
            model = settings.model(data)
            reference = oracle[(settings.state, cap)]
            for label, powers in (("hourly_reference", reference.flexible_mw.to_numpy()),
                                  ("joint_hourly_reference", joint.to_numpy()),
                                  ("calendar_fitted", fitted), ("calendar_month_held_out", withheld)):
                flow = model.solve(powers)
                if label == "hourly_reference":
                    for actual, saved in ((flow.source_mva, reference.flex_source_mva),
                                          (flow.min_vm_pu, reference.flex_min_vm_pu),
                                          (100 * flow.max_line_ratio, reference.flex_max_line_pct)):
                        if not np.allclose(actual, saved, rtol=0, atol=1e-5):
                            raise ValueError("The batch model disagrees with Step 4 hourly power flow")
                summary, events, hours = performance(data, windows, settings, cap, label, powers, flow, reference)
                if label != "calendar_month_held_out" and summary["unsafe_hours"]:
                    raise ValueError("The fitted calendar or technical reference violates its training envelope")
                fresh_check(data, settings, powers, flow,
                            [flow.source_mva.argmax(), flow.network_ratio.argmax(), hours.additional_cut_mw.argmax()],
                            f"{label}_{cap:g}", audit)
                summaries.append(summary)
                all_events.append(events)
                all_hours.append(hours)
    ledger = pd.concat(all_hours, ignore_index=True)
    monthly = (ledger.loc[ledger.plan == "calendar_month_held_out"]
               .groupby(["case", "source_cap_mva", "month"], as_index=False)
               .agg(hours=("unsafe", "size"), unsafe_hours=("unsafe", "sum"), planned_unserved_mwh=("reduction_mw", "sum"),
                    additional_cut_mwh=("additional_cut_mw", "sum")))
    outputs = {"review_calendar_windows.csv": pd.DataFrame(plan_rows), "review_calendar_summary.csv": pd.DataFrame(summaries),
               "review_calendar_months.csv": monthly, "review_calendar_events.csv": pd.concat(all_events, ignore_index=True),
               "review_calendar_audit.csv": pd.DataFrame(audit), "review_calendar_hourly.csv.gz": ledger}
    for name, table in outputs.items():
        compression = {"method": "gzip", "mtime": 0} if name.endswith(".gz") else None
        table.to_csv(RESULTS / name, index=False, float_format="%.10g", compression=compression)
    print(pd.DataFrame(summaries).to_string(index=False))


if __name__ == "__main__":
    main()

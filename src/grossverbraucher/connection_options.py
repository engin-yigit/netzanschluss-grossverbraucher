"""Compare firm and curtailable demand at bus 46 over the reference year."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from math import acos, floor, hypot, tan
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import pandapower as pp

from .config import CONFIG, RESULTS
from .baseline import RECYCLE, SELECTED_BACKUP, SOLVER
from .reference_model import ROOT, make_network, read_reference


SITE_BUS = CONFIG["network"]["site_bus"]
REQUEST_MW = CONFIG["demand"]["request_mw"]
SITE_PF = CONFIG["demand"]["site_pf"]
SOURCE_VM_PU = CONFIG["sources"]["reference_vm_pu"]
SOURCE_CAPS_MVA = tuple(CONFIG["sources"]["capacity_cases_mva"])
STRESS_CAP_MVA = CONFIG["sources"]["stress_capacity_mva"]
RESOLUTION_MW = CONFIG["solver"]["resolution_mw"]
REPLAY_TOLERANCE = np.array(CONFIG["solver"]["replay_tolerance"])  # MVA, p.u., percentage points


def demand_factors(times):
    """Two weekday shifts, a shorter Saturday shift and standby consumption."""
    demand = CONFIG["demand"]
    local = times.tz_convert(demand["timezone"])
    weekday = (local.dayofweek < 5) & (local.hour >= demand["weekday_start_hour"]) & (local.hour < demand["weekday_end_hour"])
    saturday = (local.dayofweek == 5) & (local.hour >= demand["saturday_start_hour"]) & (local.hour < demand["saturday_end_hour"])
    return np.select([weekday, saturday], [demand["weekday_factor"], demand["saturday_factor"]], default=demand["standby_factor"])


@dataclass(frozen=True)
class Flow:
    source_mva: float
    min_vm_pu: float
    min_vm_bus: int
    max_vm_pu: float
    max_line_pct: float
    max_line: str
    network_violations: tuple[str, ...]

    def violations(self, source_cap):
        if self.source_mva > source_cap:
            return (*self.network_violations, "source_mva")
        return self.network_violations


class OperatingCase:
    def __init__(self, data, backup, *, recycle=True):
        self.net = make_network(data, backup=backup, source_vm=SOURCE_VM_PU)
        existing = self.net.load.index
        self.active = data.demand_mw[existing].to_numpy()
        self.reactive = data.demand_mvar[existing].to_numpy()
        self.new_load = pp.create_load(self.net, SITE_BUS, p_mw=0, q_mvar=0, name="New industrial demand")
        self.buses = self.net.bus.index.to_numpy()
        self.v_min = data.buses.Vmin.reindex(self.buses).to_numpy()
        self.v_max = data.buses.Vmax.reindex(self.buses).to_numpy()
        self.lines = self.net.line.name.to_numpy()
        self.reactive_ratio = tan(acos(SITE_PF))
        self.started = False
        self.recycle = recycle

    def set_hour(self, row):
        self.p = self.active[row]
        self.q = self.reactive[row]
        self.net.load.loc[:, "p_mw"] = np.append(self.p, 0.0)
        self.net.load.loc[:, "q_mvar"] = np.append(self.q, 0.0)

    def solve(self, power_mw):
        reactive_mvar = self.reactive_ratio * power_mw
        net = self.net
        net.load.loc[self.new_load, ["p_mw", "q_mvar"]] = [power_mw, reactive_mvar]
        kwargs = {"recycle": RECYCLE} if self.recycle and self.started else {"numba": self.recycle}
        pp.runpp(net, **SOLVER, **kwargs)
        self.started = True
        served_p = net.res_load.p_mw.to_numpy()
        served_q = net.res_load.q_mvar.to_numpy()
        if not (np.allclose(served_p[:-1], self.p, atol=1e-9, rtol=0)
                and np.allclose(served_q[:-1], self.q, atol=1e-9, rtol=0)
                and abs(served_p[-1] - power_mw) < 1e-9
                and abs(served_q[-1] - reactive_mvar) < 1e-9):
            raise ValueError("The solver did not serve the specified existing or new load")

        p_source = net.res_ext_grid.p_mw.iat[0]
        q_source = net.res_ext_grid.q_mvar.iat[0]
        p_error = abs(p_source - served_p.sum() - net.res_line.pl_mw.sum())
        q_error = abs(q_source - served_q.sum() - net.res_line.ql_mvar.sum())
        if max(p_error, q_error) > 1e-6:
            raise ValueError("Active or reactive power balance failed")

        vm = net.res_bus.vm_pu.to_numpy()
        line_load = net.res_line.loading_percent.to_numpy()
        if np.isfinite(vm).sum() != 121:
            raise ValueError("An unexpected number of buses is energized")
        min_pos = np.nanargmin(vm)
        max_line_pos = np.nanargmax(line_load)
        physical_violations = (
            *(f"undervoltage:{bus}" for bus in self.buses[vm < self.v_min]),
            *(f"overvoltage:{bus}" for bus in self.buses[vm > self.v_max]),
            *(f"line:{line}" for line in self.lines[line_load > 100.0]),
        )
        return Flow(
            hypot(p_source, q_source), float(vm[min_pos]), int(self.buses[min_pos]),
            float(np.nanmax(vm)), float(line_load[max_line_pos]),
            str(self.lines[max_line_pos]), physical_violations,
        )


def flexible_limit(case, source_cap, request, at_zero, at_request):
    if at_zero.violations(source_cap):
        raise ValueError(f"Existing demand violates the {source_cap:g} MVA case with the new load off")
    failed = at_request.violations(source_cap)
    if not failed:
        return request, at_request, None, ()

    low = 0.0
    high = request
    accepted = at_zero
    while high - low > RESOLUTION_MW:
        trial = (low + high) / 2
        flow = case.solve(trial)
        violations = flow.violations(source_cap)
        if violations:
            high, failed = trial, violations
        else:
            low, accepted = trial, flow
    return low, accepted, high, failed


def record_hour(time, label, factor, request, at_zero, at_request, source_cap, result):
    served, flow, next_failed, limits = result
    return {
        "utc_start": time, "source_hour_label": label, "source_cap_mva": source_cap,
        "demand_factor": factor, "request_mw": request, "flexible_mw": served,
        "reduction_mw": request - served, "first_failed_bracket_mw": next_failed,
        "limiting_constraints": "|".join(limits),
        "full_request_violations": "|".join(at_request.violations(source_cap)),
        "base_source_mva": at_zero.source_mva, "full_source_mva": at_request.source_mva,
        "full_min_vm_pu": at_request.min_vm_pu, "full_max_line_pct": at_request.max_line_pct,
        "flex_source_mva": flow.source_mva, "flex_min_vm_pu": flow.min_vm_pu,
        "flex_max_vm_pu": flow.max_vm_pu, "flex_max_line_pct": flow.max_line_pct,
        "flex_max_line": flow.max_line,
    }


def curtailment_events(hourly):
    affected = hourly.reduction_mw > 0
    event_id = (affected & ~affected.shift(fill_value=False)).cumsum()
    rows = []
    for number, event in hourly.loc[affected].groupby(event_id[affected], sort=False):
        strongest = event.loc[event.reduction_mw.idxmax()]
        rows.append({
            "event_id": number, "start_utc": event.utc_start.iloc[0],
            "end_utc_exclusive": event.utc_start.iloc[-1] + pd.Timedelta(hours=1),
            "start_source_label": event.source_hour_label.iloc[0],
            "last_hour_source_label": event.source_hour_label.iloc[-1],
            "duration_h": len(event), "unserved_mwh": event.reduction_mw.sum(),
            "max_reduction_mw": strongest.reduction_mw,
            "peak_limiting_constraints": strongest.limiting_constraints,
        })
    return pd.DataFrame(rows)


def validate_and_summarize(data, backup, case, hourly, source_cap):
    # Every run uses a continuous UTC calendar of one-hour intervals.
    allowed_peak = hourly.flexible_mw / hourly.demand_factor
    critical_row = int(allowed_peak.idxmin())
    max_reduction_row = int(hourly.reduction_mw.idxmax())
    failed_peak = hourly.first_failed_bracket_mw / hourly.demand_factor
    firm_peak = floor((allowed_peak.iloc[critical_row] + 1e-10) / RESOLUTION_MW) * RESOLUTION_MW
    firm_upper = failed_peak.min()

    # Certify the same scaled profile against both grid and source limits for every hour.
    for row, factor in enumerate(hourly.demand_factor):
        case.set_hour(row)
        if case.solve(firm_peak * factor).violations(source_cap):
            raise ValueError(f"The proposed firm profile failed at {hourly.utc_start.iloc[row]}")

    cold = OperatingCase(data, backup, recycle=False)
    audit_rows = {0, critical_row, max_reduction_row, len(hourly) - 1}
    if pd.notna(firm_upper):
        audit_rows.add(int(failed_peak.idxmin()))
    replay_error = np.zeros(3)
    for row in audit_rows:
        cold.set_hour(row)
        target = hourly.iloc[row]
        replay = cold.solve(target.flexible_mw)
        if replay.violations(source_cap):
            raise ValueError(f"Fresh solution failed at {target.utc_start}")
        fresh_values = np.array([replay.source_mva, replay.min_vm_pu, replay.max_line_pct])
        recorded_values = np.array([target.flex_source_mva, target.flex_min_vm_pu, target.flex_max_line_pct])
        delta = np.abs(fresh_values - recorded_values)
        replay_error = np.maximum(replay_error, delta)
        if np.any(delta > REPLAY_TOLERANCE):
            raise ValueError(f"Reused and fresh solutions differ at {target.utc_start}: {delta}")
        if pd.notna(target.first_failed_bracket_mw):
            if not cold.solve(target.first_failed_bracket_mw).violations(source_cap):
                raise ValueError("A stored first infeasible value passed a fresh solve")
            # Check the search direction at critical hours independently of bisection.
            powers = np.linspace(0.0, target.request_mw, 101)
            feasible = np.array([not cold.solve(power).violations(source_cap) for power in powers])
            if np.any(feasible[1:] & ~feasible[:-1]):
                raise ValueError("The critical-hour sweep found a disconnected feasible interval")

    events = curtailment_events(hourly)
    critical = hourly.iloc[critical_row]
    strongest = hourly.iloc[max_reduction_row]
    curtailed_hours = int((hourly.reduction_mw > 0).sum())
    unserved = hourly.reduction_mw.sum()
    if not events.empty:
        if events.duration_h.sum() != curtailed_hours or abs(events.unserved_mwh.sum() - unserved) > 1e-8:
            raise ValueError("Hourly reductions and event metrics disagree")
    summary = {
        "source_cap_mva": source_cap, "request_peak_mw": REQUEST_MW,
        "firm_profile_peak_mw": firm_peak, "firm_peak_infeasible_upper_mw": firm_upper,
        "firm_critical_utc": critical.utc_start, "firm_critical_source_label": critical.source_hour_label,
        "firm_limiting_constraints": critical.limiting_constraints,
        "hours_with_reduction": curtailed_hours, "events": len(events),
        "max_reduction_mw": strongest.reduction_mw, "max_reduction_utc": strongest.utc_start,
        "max_reduction_source_label": strongest.source_hour_label,
        "reduction_limiting_constraints": strongest.limiting_constraints,
        "max_event_duration_h": int(events.duration_h.max()) if not events.empty else 0,
        "max_event_unserved_mwh": events.unserved_mwh.max() if not events.empty else 0.0,
        "unserved_mwh": unserved, "requested_mwh": hourly.request_mw.sum(),
        "served_mwh": hourly.flexible_mw.sum(),
        "max_replay_delta_mva": replay_error[0], "max_replay_delta_vm_pu": replay_error[1],
        "max_replay_delta_line_pp": replay_error[2],
    }
    if not events.empty:
        events.insert(0, "source_cap_mva", source_cap)
    return events, summary


def calculate(backup):
    data = read_reference()
    case = OperatingCase(data, backup)
    label = "normal" if backup is None else f"backup_{backup}"
    times = data.demand_mw.index
    factors = demand_factors(times)
    rows = {cap: [] for cap in SOURCE_CAPS_MVA}
    for i, (time, factor) in enumerate(zip(times, factors)):
        case.set_hour(i)
        request = REQUEST_MW * factor
        at_zero = case.solve(0)
        at_request = case.solve(request)
        for cap, table in rows.items():
            result = flexible_limit(case, cap, request, at_zero, at_request)
            table.append(record_hour(time, data.source_hour_labels.iat[i], factor, request, at_zero, at_request, cap, result))
    print(f"{label}: hourly full and flexible requests complete; verifying firm profile", flush=True)

    tables = []
    all_events = []
    summaries = []
    for cap, records in rows.items():
        hourly = pd.DataFrame(records)
        events, summary = validate_and_summarize(data, backup, case, hourly, cap)
        hourly.insert(0, "case", label)
        events.insert(0, "case", label)
        tables.append(hourly)
        all_events.append(events)
        summaries.append({"case": label, **summary})
    stress = {
        "case": label, "source_cap_mva": STRESS_CAP_MVA,
        "hours_existing_load_exceeds_cap": int((tables[0].base_source_mva > STRESS_CAP_MVA).sum()),
        "peak_existing_source_mva": tables[0].base_source_mva.max(),
    }
    print(f"{label}: firm profile and critical hours verified", flush=True)
    return pd.concat(tables, ignore_index=True), pd.concat(all_events, ignore_index=True), summaries, stress


def main():
    with ProcessPoolExecutor(max_workers=2, mp_context=get_context("spawn")) as pool:
        normal, backup = pool.map(calculate, (None, SELECTED_BACKUP))
    hourly = pd.concat([normal[0], backup[0]], ignore_index=True)
    events = pd.concat([normal[1], backup[1]], ignore_index=True)
    summary = pd.DataFrame(normal[2] + backup[2])
    stress = pd.DataFrame([normal[3], backup[3]])
    results = RESULTS
    results.mkdir(parents=True, exist_ok=True)
    files = {
        "connection_hourly.csv.gz": hourly, "connection_events.csv": events,
        "connection_summary.csv": summary, "connection_base_stress.csv": stress,
    }
    with TemporaryDirectory(dir=results) as temporary:
        staging = Path(temporary)
        for name, table in files.items():
            compression = {"method": "gzip", "mtime": 0} if name.endswith(".gz") else None
            table.to_csv(staging / name, index=False, float_format="%.10g", compression=compression)
        for name in files:
            (staging / name).replace(results / name)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()

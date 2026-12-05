"""Verify a firm normal connection with an operator command for one transfer case."""

import numpy as np
import pandas as pd

from .baseline import SELECTED_BACKUP
from .connection_options import SOURCE_CAPS_MVA, curtailment_events, demand_factors
from .engineering_review import RESULTS, Conditions, fresh_check
from .reference_model import read_reference


def main():
    data = read_reference()
    times = data.demand_mw.index
    shape = demand_factors(times)
    curve = pd.read_csv(RESULTS / "review_source_curve.csv").set_index(["case", "source_cap_mva"])
    summary, ledger, audit = [], [], []
    normal, transfer = Conditions(None), Conditions(SELECTED_BACKUP)
    normal_model, transfer_model = normal.model(data), transfer.model(data)
    for capacity in SOURCE_CAPS_MVA:
        normal_peak = float(curve.loc[(normal.state, capacity), "firm_mw"])
        transfer_cap = float(curve.loc[(transfer.state, capacity), "firm_mw"])
        if not np.isfinite([normal_peak, transfer_cap]).all():
            raise ValueError("The option needs a verified firm envelope in both states")
        normal_power = normal_peak * shape
        transfer_power = np.minimum(normal_power, transfer_cap)
        normal_flow = normal_model.solve(normal_power)
        transfer_flow = transfer_model.solve(transfer_power)
        transfer_uncapped = transfer_model.solve(normal_power)
        for conditions, power, flow in ((normal, normal_power, normal_flow), (transfer, transfer_power, transfer_flow)):
            if flow.unsafe(capacity).any():
                raise ValueError(f"The verified option exceeds a limit in {conditions.state} at {capacity:g} MVA")
            fresh_check(data, conditions, power, flow, [flow.source_mva.argmax(), flow.network_ratio.argmax()],
                        f"transfer_command_{capacity:g}", audit)
        reduction = normal_power - transfer_power
        hourly = pd.DataFrame({"source_cap_mva": capacity, "utc_start": times,
                               "source_hour_label": data.source_hour_labels.to_numpy(),
                               "normal_mw": normal_power, "transfer_mw": transfer_power, "reduction_mw": reduction,
                               "limiting_constraints": "operator_transfer_command",
                               "transfer_source_mva": transfer_flow.source_mva,
                               "transfer_min_vm_pu": transfer_flow.min_vm_pu,
                               "transfer_max_line_pct": 100 * transfer_flow.max_line_ratio,
                               "transfer_max_line_pct_without_command": 100 * transfer_uncapped.max_line_ratio})
        events = curtailment_events(hourly)
        summary.append({"source_cap_mva": capacity, "normal_firm_peak_mw": normal_peak,
                        "transfer_allowable_ceiling_mw": transfer_cap, "transfer_delivered_peak_mw": transfer_power.max(),
                        "max_reduction_mw": reduction.max(), "hours_with_reduction": int((reduction > 0).sum()),
                        "longest_reduction_h": int(events.duration_h.max()) if not events.empty else 0,
                        "largest_event_mwh": float(events.unserved_mwh.max()) if not events.empty else 0.,
                        "counterfactual_transfer_mwh": reduction.sum(),
                        "transfer_unsafe_hours_without_command": int(transfer_uncapped.unsafe(capacity).sum()),
                        "normal_unsafe_hours": int(normal_flow.unsafe(capacity).sum()),
                        "transfer_unsafe_hours": int(transfer_flow.unsafe(capacity).sum())})
        ledger.append(hourly)
    upgraded = pd.read_csv(RESULTS / "review_reinforcement_lines.csv")
    segments = set(upgraded.loc[upgraded.parallel_lines == "none", "line"])
    lengths = data.branches.assign(line=data.branches.f_bus.astype(str) + "–" + data.branches.t_bus.astype(str))
    lengths = lengths.loc[lengths.line.isin(segments), ["line", "length_km"]]
    if len(lengths) != len(segments):
        raise ValueError("The reinforcement results could not be joined to the archived line lengths")
    files = {"delivery_transfer_option.csv": pd.DataFrame(summary), "delivery_transfer_audit.csv": pd.DataFrame(audit),
             "delivery_transfer_hourly.csv.gz": pd.concat(ledger, ignore_index=True), "delivery_line_lengths.csv": lengths}
    for filename, table in files.items():
        compression = {"method": "gzip", "mtime": 0} if filename.endswith(".gz") else None
        table.to_csv(RESULTS / filename, index=False, float_format="%.10g", compression=compression)
    print(pd.DataFrame(summary).to_string(index=False))


if __name__ == "__main__":
    main()

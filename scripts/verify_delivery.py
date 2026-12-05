"""Check numerical results against independently rebuilt power-flow models."""
import argparse
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
import re
import sys
import time
from urllib.parse import unquote, urlsplit

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from grossverbraucher.config import CONFIG
from grossverbraucher.connection_options import OperatingCase, demand_factors
from grossverbraucher.reference_model import read_reference
from grossverbraucher.engineering_review import Conditions
from grossverbraucher.delivery_data import verify_files


EXPECTED_FILES = (
    "connection_base_stress.csv", "connection_events.csv", "connection_hourly.csv.gz",
    "connection_summary.csv", "delivery_line_lengths.csv", "delivery_transfer_audit.csv",
    "delivery_transfer_hourly.csv.gz", "delivery_transfer_option.csv", "hourly_baseline.csv",
    "published_comparison.csv", "review_calendar_audit.csv", "review_calendar_events.csv",
    "review_calendar_hourly.csv.gz", "review_calendar_months.csv", "review_calendar_summary.csv",
    "review_calendar_windows.csv", "review_fresh_solutions.csv", "review_reinforcement.csv",
    "review_reinforcement_lines.csv", "review_sensitivity.csv", "review_source_curve.csv",
    "source_sensitivity.csv",
)


def verify_links(root):
    """Check local Markdown links and images without accessing external sites."""
    root = root.resolve()
    checked = 0
    for name in ("README.md", "METHODIK.md"):
        document = root / name
        text = document.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = target.strip().split(maxsplit=1)[0].strip("<>")
            url = urlsplit(target)
            if url.scheme in ("http", "https", "mailto"):
                continue
            if url.scheme or url.netloc or url.path.startswith("/"):
                raise ValueError(f"Invalid repository link in {name}: {target}")
            path = (document.parent / unquote(url.path)).resolve() if url.path else document
            if not path.is_relative_to(root) or not path.exists():
                raise ValueError(f"Missing or outside repository link in {name}: {target}")
            if url.fragment:
                if path.suffix.lower() != ".md":
                    raise ValueError(f"Cannot check non-Markdown anchor in {name}: {target}")
                headings = re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", path.read_text(encoding="utf-8"), re.M)
                slugs = [re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings]
                if unquote(url.fragment).lower() not in slugs:
                    raise ValueError(f"Missing heading in {name}: {target}")
            checked += 1
    print(f"Verified {checked} local documentation links")


def verify(tables):
    started = time.monotonic()
    missing = [name for name in EXPECTED_FILES if not (tables / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing result tables: {missing}")
    data = read_reference()
    profile = demand_factors(data.demand_mw.index)
    curve = pd.read_csv(tables / "review_source_curve.csv").set_index(["case", "source_cap_mva"])
    transfer = pd.read_csv(tables / "delivery_transfer_option.csv").set_index("source_cap_mva")
    caps = CONFIG["sources"]["capacity_cases_mva"]
    states = ((None, "normal"), (CONFIG["network"]["selected_backup"], f"backup_{CONFIG['network']['selected_backup']}"))
    for backup, state in states:
        fresh = OperatingCase(data, backup, recycle=False)
        for cap in caps:
            row = curve.loc[(state, cap)]
            index = data.demand_mw.index.get_loc(pd.Timestamp(row.critical_utc))
            fresh.set_hour(index)
            firm = float(row.firm_mw)
            power = firm * profile[index]
            if fresh.solve(power).violations(cap):
                raise ValueError(f"Firm connection fails: {state} {cap}")
            next_power = (firm + CONFIG["solver"]["resolution_mw"]) * profile[index]
            if not fresh.solve(next_power).violations(cap):
                raise ValueError(f"Firm connection not bounded by recorded precision: {state} {cap}")
            print(f"Verified firm peak {state}, {cap:g} MVA: {firm:.3f} MW")

    selected_cap = caps[-1]
    recorded = transfer.loc[selected_cap]
    model = Conditions(CONFIG["network"]["selected_backup"]).model(data)
    normal = recorded.normal_firm_peak_mw * profile
    limited = np.minimum(normal, recorded.transfer_allowable_ceiling_mw)
    no_command = model.solve(normal)
    command = model.solve(limited)
    reduction = normal - limited
    if not np.isclose(reduction.max(), recorded.max_reduction_mw, atol=1e-9, rtol=0):
        raise ValueError("Operator reduction disagrees with the stored result")
    if int(no_command.unsafe(selected_cap).sum()) != recorded.transfer_unsafe_hours_without_command:
        raise ValueError("Uncontrolled restoration violation count disagrees")
    if command.unsafe(selected_cap).any():
        raise ValueError("Operator command causes a limit violation")
    print(f"Verified maximum operator reduction {reduction.max():.3f} MW and "
          f"{int(no_command.unsafe(selected_cap).sum())} uncontrolled hours")

    lengths = pd.read_csv(tables / "delivery_line_lengths.csv")
    edges = data.branches.assign(line=data.branches.f_bus.astype(str) + "–" + data.branches.t_bus.astype(str))
    archived = edges.set_index("line").loc[lengths.line, "length_km"].to_numpy()
    if not np.allclose(archived, lengths.length_km, rtol=0, atol=1e-9):
        raise ValueError("Reinforcement lengths disagree with the archive")
    print(f"Verified reinforcement length {sum(archived):.3f} km")
    package = "|".join(lengths.line)
    reinforcement = pd.read_csv(tables / "review_reinforcement.csv")
    for backup, state in states:
        settings_rows = reinforcement[(reinforcement.case == state) & (reinforcement.parallel_lines == package)
                                      & (reinforcement.grid_violation_hours == 0)]
        voltage = CONFIG["sources"]["reference_vm_pu"] if backup is not None else CONFIG["sources"]["voltage_cases_pu"][-1]
        settings_rows = settings_rows[np.isclose(settings_rows.source_vm_pu, voltage)]
        if len(settings_rows) != 1:
            raise ValueError(f"Expected one reinforcement scenario for {state} at {voltage}")
        settings = settings_rows.iloc[0]
        condition = Conditions(backup, float(settings.source_vm_pu), parallels=tuple(lengths.line))
        rebuilt = condition.model(data).solve(CONFIG["demand"]["request_mw"] * profile)
        actual = rebuilt.source_mva.max()
        if not np.isclose(actual, settings.required_source_mva, rtol=0, atol=1e-7) or rebuilt.unsafe().any():
            raise ValueError(f"Reinforcement result disagrees for {state}")
        rounded = Decimal(str(actual)).quantize(Decimal(".01"), rounding=ROUND_CEILING)
        print(f"Verified required supply {state}: {rounded} MVA")
    elapsed = time.monotonic() - started
    print(f"Verification completed in {elapsed:.1f} s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", type=Path, default=ROOT / "results" / "tables")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "results" / "data")
    args = parser.parse_args()
    verify_links(ROOT)
    verify_files(args.tables.resolve(), args.data_dir.resolve(), ROOT / "config" / "study.json",
                 ROOT / "data" / "cineldi_manifest.json")
    print("Verified decision table and validation record")
    verify(args.tables.resolve())


if __name__ == "__main__":
    main()

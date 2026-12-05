"""Read the model assumptions and locate generated result tables."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "study.json"


def load_config(path=CONFIG_PATH):
    with Path(path).open(encoding="utf-8") as handle:
        data = json.load(handle)
    required = {"network", "demand", "sources", "sensitivity", "schedule", "solver"}
    if set(data) != required:
        raise ValueError("Study configuration sections are missing or unexpected")
    network, demand, sources = data["network"], data["demand"], data["sources"]
    if not (0 < network["voltage_min_pu"] < network["voltage_max_pu"]
            and 0 < demand["site_pf"] <= 1 and demand["request_mw"] > 0
            and network["selected_backup"] in network["backup_buses"]
            and len(sources["capacity_cases_mva"]) == 2
            and all(cap > 0 for cap in sources["capacity_cases_mva"])):
        raise ValueError("Invalid study assumptions")
    return data


CONFIG = load_config()
RESULTS = Path(os.environ.get("GROSSVERBRAUCHER_RESULTS", ROOT / "results" / "tables")).resolve()

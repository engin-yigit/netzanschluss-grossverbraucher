"""Derive the decision and validation records from existing study outputs."""
import csv
from datetime import date
from decimal import Decimal, ROUND_CEILING
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
INPUT_TABLES = (
    "review_source_curve.csv", "delivery_transfer_option.csv", "review_calendar_summary.csv",
    "delivery_line_lengths.csv", "review_reinforcement.csv", "review_reinforcement_lines.csv",
    "published_comparison.csv", "review_fresh_solutions.csv", "review_calendar_audit.csv",
    "delivery_transfer_audit.csv",
)
FIELDS = (
    "option", "operating_state", "critical_element", "critical_time_utc", "time_reference",
    "assumed_supply_mva", "normal_source_voltage_pu", "backup_source_voltage_pu",
    "request_peak_mw", "common_profile_peak_mw", "normal_profile_peak_mw", "backup_ceiling_mw", "max_reduction_mw",
    "unserved_energy_mwh", "reinforcement_length_km", "required_normal_supply_mva",
    "required_backup_supply_mva", "decision", "sources",
)


def rows(tables, name):
    with (tables / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def one(items, **filters):
    selected = [item for item in items if all(item.get(k) == str(v) for k, v in filters.items())]
    if len(selected) != 1:
        raise ValueError(f"Expected one row for {filters}, found {len(selected)}")
    return selected[0]


def decimal(number):
    return Decimal(str(number))


def fixed(number, places, rounding=None):
    return str(decimal(number).quantize(Decimal(1).scaleb(-places), rounding=rounding))


def decision_rows(tables, config):
    network, demand, sources = config["network"], config["demand"], config["sources"]
    backup = f"backup_{network['selected_backup']}"
    cap = str(decimal(sources["capacity_cases_mva"][-1]).normalize())
    curves = rows(tables, "review_source_curve.csv")
    normal = one(curves, case="normal", variant="reference", source_cap_mva=cap)
    restoration = one(curves, case=backup, variant="reference", source_cap_mva=cap)
    command = one(rows(tables, "delivery_transfer_option.csv"), source_cap_mva=cap)
    flex = one(rows(tables, "review_calendar_summary.csv"), case=backup,
               source_cap_mva=cap, plan="joint_hourly_reference")
    lengths = rows(tables, "delivery_line_lengths.csv")
    package = "|".join(row["line"] for row in lengths)
    measures = rows(tables, "review_reinforcement.csv")
    normal_v = str(decimal(sources["voltage_cases_pu"][-1]).normalize())
    backup_v = str(decimal(sources["reference_vm_pu"]).normalize())
    reinforced_normal = one(measures, case="normal", source_vm_pu=normal_v, parallel_lines=package)
    reinforced_backup = one(measures, case=backup, source_vm_pu=backup_v, parallel_lines=package)
    if any(row["grid_violation_hours"] != "0" for row in (reinforced_normal, reinforced_backup)):
        raise ValueError("Reinforcement scenario has grid violations")
    common = fixed(min(decimal(normal["firm_mw"]), decimal(restoration["firm_mw"])), 3)
    critical = normal if decimal(normal["firm_mw"]) < decimal(restoration["firm_mw"]) else restoration
    base = {field: "" for field in FIELDS}
    def build(**kwargs):
        return {**base, **kwargs}
    return [
        build(option="Fester Anschluss", operating_state="Normalbetrieb und ausgewählter Ersatzversorgungsfall",
              critical_element=critical["limit"], critical_time_utc=critical["critical_utc"],
              time_reference="Kritische Stunde", assumed_supply_mva=cap,
              normal_source_voltage_pu=normal["source_vm_pu"], backup_source_voltage_pu=restoration["source_vm_pu"],
              request_peak_mw=str(demand["request_mw"]), common_profile_peak_mw=common,
              backup_ceiling_mw=restoration["firm_mw"],
              decision=f"Gemeinsame Profilspitze im Modell ohne Bezugsbegrenzung bei angenommenen {cap} MVA.",
              sources="review_source_curve.csv"),
        build(option="Betreiberkommando", operating_state="Normalbetrieb; Begrenzung im ausgewählten Ersatzversorgungsfall",
              critical_element=restoration["limit"], critical_time_utc=restoration["critical_utc"],
              time_reference="Kritische Stunde der Ersatzgrenze", assumed_supply_mva=cap,
              normal_source_voltage_pu=normal["source_vm_pu"], backup_source_voltage_pu=restoration["source_vm_pu"],
              normal_profile_peak_mw=command["normal_firm_peak_mw"],
              backup_ceiling_mw=command["transfer_allowable_ceiling_mw"], max_reduction_mw=command["max_reduction_mw"],
              decision="Im Modell wirkt die Begrenzung vor Wiederzuschaltung. Der MW-Wert ist die maximale Reduzierung des Normalprofils.",
              sources="delivery_transfer_option.csv;review_source_curve.csv"),
        build(option="Flexibler Bezug", operating_state="Normalbetrieb und ausgewählter Ersatzversorgungsfall",
              assumed_supply_mva=cap, normal_source_voltage_pu=normal["source_vm_pu"],
              backup_source_voltage_pu=restoration["source_vm_pu"],
              request_peak_mw=str(demand["request_mw"]), unserved_energy_mwh=fixed(flex["unserved_mwh"], 2),
              decision="Technische stündliche Referenz; nicht gedeckte Energie bei ganzjährig angenommenem Ersatzfall, kein realer Jahresausfall.",
              sources="review_calendar_summary.csv"),
        build(option="Netzverstärkung", operating_state="Normalbetrieb und ausgewählter Ersatzversorgungsfall",
              critical_element=package, critical_time_utc=reinforced_normal["source_peak_utc"],
              time_reference="Spitze der benötigten Einspeiseleistung im Normalbetrieb",
              normal_source_voltage_pu=normal_v, backup_source_voltage_pu=backup_v,
              request_peak_mw=str(demand["request_mw"]),
              reinforcement_length_km=fixed(sum(decimal(row["length_km"]) for row in lengths), 3),
              required_normal_supply_mva=fixed(reinforced_normal["required_source_mva"], 2, ROUND_CEILING),
              required_backup_supply_mva=fixed(reinforced_backup["required_source_mva"], 2, ROUND_CEILING),
              decision=f"Modellvariante mit Parallelleitungen und Sammelschienenspannung von "
                       f"{normal_v} pu im Normalbetrieb und {backup_v} pu im Ersatzfall.",
              sources="delivery_line_lengths.csv;review_reinforcement.csv"),
    ]


def test_count():
    suite = unittest.TestLoader().discover(str(ROOT / "tests"))
    return suite.countTestCases()


def validation_data(tables, config_path, manifest_path, created=None):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    backup = f"backup_{config['network']['selected_backup']}"
    cap = str(decimal(config["sources"]["capacity_cases_mva"][-1]).normalize())
    curve = one(rows(tables, "review_source_curve.csv"), case=backup, variant="reference", source_cap_mva=cap)
    limit = curve["internal_limit"]
    if not limit.startswith("line:"):
        raise ValueError("The published hand calculation requires a line limit")
    line = one(rows(tables, "review_reinforcement_lines.csv"), parallel_lines="none", line=limit.split(":", 1)[1])
    published = one(rows(tables, "published_comparison.csv"))
    current, rating = decimal(line["peak_amp"]), decimal(line["rating_amp"])
    supply, demand = decimal(published["source_p_mw"]), decimal(published["demand_mw"])
    fresh_sources = ("review_fresh_solutions.csv", "review_calendar_audit.csv", "delivery_transfer_audit.csv")
    return {
        "meta": {
            "created": created or date.today().isoformat(),
            "script": "scripts/write_delivery_data.py",
            "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
            "input_sha256": manifest["sha256"],
            "result_tables_sha256": {name: hashlib.sha256((tables / name).read_bytes()).hexdigest()
                                      for name in INPUT_TABLES},
            "seed": None,
            "pandapower_version": version("pandapower"),
        },
        "test_count": test_count(),
        "fresh_power_flow_count": sum(len(rows(tables, name)) for name in fresh_sources),
        "fresh_power_flow_sources": list(fresh_sources),
        "hand_calculations": {
            "line_loading": {"line": line["line"], "current_a": float(current), "rating_a": float(rating),
                             "calculated_percent": float(current / rating * 100),
                             "reported_percent": float(line["peak_loading_pct"]),
                             "source": "review_reinforcement_lines.csv"},
            "active_power_balance": {"source_mw": float(supply), "demand_mw": float(demand),
                                     "calculated_loss_mw": float(supply - demand),
                                     "reported_loss_mw": float(published["loss_mw"]),
                                     "source": "published_comparison.csv"},
        },
    }


def write_files(tables, data_dir, config_path, manifest_path):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    decision = decision_rows(tables, config)
    validation = validation_data(tables, config_path, manifest_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    with (tables / "decision_table.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(decision)
    (data_dir / "validation.json").write_text(json.dumps(validation, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def verify_files(tables, data_dir, config_path, manifest_path):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    with (tables / "decision_table.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS or list(reader) != decision_rows(tables, config):
            raise ValueError("Decision table does not match the source tables")
    actual = json.loads((data_dir / "validation.json").read_text(encoding="utf-8"))
    date.fromisoformat(actual["meta"]["created"])
    expected = validation_data(tables, config_path, manifest_path, created=actual["meta"]["created"])
    if actual != expected:
        raise ValueError("Validation record does not match the source tables or environment")
    hand = actual["hand_calculations"]
    if abs(hand["line_loading"]["calculated_percent"] - hand["line_loading"]["reported_percent"]) > 1e-6:
        raise ValueError("Line loading hand calculation disagrees")
    if abs(hand["active_power_balance"]["calculated_loss_mw"] - hand["active_power_balance"]["reported_loss_mw"]) > 1e-6:
        raise ValueError("Active power balance hand calculation disagrees")

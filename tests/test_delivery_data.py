"""Check traceability and consistency of the derived delivery data."""
import csv
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from grossverbraucher.delivery_data import INPUT_TABLES, decision_rows, validation_data, verify_files, write_files


class DeliveryDataTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.tables = self.root / "tables"
        self.tables.mkdir()
        self.data = self.root / "data"
        self.config = ROOT / "config" / "study.json"
        self.manifest = ROOT / "data" / "cineldi_manifest.json"
        for name in INPUT_TABLES:
            shutil.copyfile(ROOT / "results" / "tables" / name, self.tables / name)

    def test_decisions_match_distinct_report_assumptions(self):
        decisions = decision_rows(self.tables, json.loads(self.config.read_text(encoding="utf-8")))
        self.assertEqual([r["option"] for r in decisions],
                         ["Fester Anschluss", "Betreiberkommando", "Flexibler Bezug", "Netzverstärkung"])
        self.assertEqual(decisions[0]["backup_ceiling_mw"], "0.911")
        self.assertEqual(decisions[1]["normal_profile_peak_mw"], "1.573")
        self.assertEqual(decisions[1]["max_reduction_mw"], "0.662")
        self.assertEqual(decisions[2]["unserved_energy_mwh"], "556.32")
        self.assertEqual(decisions[3]["reinforcement_length_km"], "1.014")
        self.assertEqual(decisions[3]["required_normal_supply_mva"], "8.37")
        self.assertEqual(decisions[3]["required_backup_supply_mva"], "8.16")

    def test_validation_records_physical_calculations(self):
        value = validation_data(self.tables, self.config, self.manifest, created="2026-12-01")
        self.assertEqual(value["fresh_power_flow_count"], 86)
        line = value["hand_calculations"]["line_loading"]
        self.assertAlmostEqual(line["current_a"] / line["rating_a"] * 100, line["reported_percent"], places=6)
        balance = value["hand_calculations"]["active_power_balance"]
        self.assertAlmostEqual(balance["source_mw"] - balance["demand_mw"], balance["reported_loss_mw"], places=6)
        self.assertEqual(len(value["meta"]["input_sha256"]), 64)

    def test_changed_derived_table_is_rejected(self):
        write_files(self.tables, self.data, self.config, self.manifest)
        verify_files(self.tables, self.data, self.config, self.manifest)
        path = self.tables / "decision_table.csv"
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = reader.fieldnames
            data = list(reader)
        data[1]["max_reduction_mw"] = "0"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(data)
        with self.assertRaises(ValueError):
            verify_files(self.tables, self.data, self.config, self.manifest)
        write_files(self.tables, self.data, self.config, self.manifest)
        validation = self.data / "validation.json"
        payload = json.loads(validation.read_text(encoding="utf-8"))
        payload["fresh_power_flow_count"] = 0
        validation.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(ValueError):
            verify_files(self.tables, self.data, self.config, self.manifest)

    def test_reproduction_derives_data_after_the_22_tables(self):
        spec = importlib.util.spec_from_file_location("reproduce", ROOT / "scripts" / "reproduce.py")
        reproduce = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reproduce)
        calls = []

        def fake_run(command, **kwargs):
            if "env" in kwargs:
                calls.append("calculation")
                destination = Path(kwargs["env"]["GROSSVERBRAUCHER_RESULTS"])
                for source in (ROOT / "results" / "tables").iterdir():
                    if source.name != "decision_table.csv":
                        shutil.copyfile(source, destination / source.name)
            else:
                calls.append("derived")
                self.assertEqual(len(list(self.tables.iterdir())), 22)
                write_files(self.tables, self.data, self.config, self.manifest)

        argv = ["reproduce.py", "--output-dir", str(self.tables), "--data-dir", str(self.data)]
        with patch.object(reproduce, "ROOT", self.root), patch.object(reproduce, "MODULES", ("baseline",)), \
             patch.object(reproduce.subprocess, "run", side_effect=fake_run), patch.object(sys, "argv", argv), \
             redirect_stdout(io.StringIO()):
            reproduce.main()
        self.assertEqual(calls, ["calculation", "derived"])
        verify_files(self.tables, self.data, self.config, self.manifest)

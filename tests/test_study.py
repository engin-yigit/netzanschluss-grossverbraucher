"""Physical and input validation for the reference study."""
from hashlib import sha256
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pandapower as pp

from grossverbraucher.config import CONFIG, load_config, ROOT
from grossverbraucher.reference_model import read_reference, make_network, apply_demands, compare_published_solution
from grossverbraucher.connection_options import demand_factors
from grossverbraucher.baseline import extract_result


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_reference()

    def test_published_solution(self):
        _, v, angle, flow = compare_published_solution(self.data)
        self.assertLessEqual(v, 1e-7)
        self.assertLessEqual(angle, 1e-5)
        self.assertLessEqual(flow, 1e-6)

    def test_power_balance(self):
        net = make_network(self.data)
        peak = self.data.demand_mw.sum(axis=1).idxmax()
        apply_demands(net, self.data.demand_mw.loc[peak], self.data.demand_mvar.loc[peak])
        pp.runpp(net, numba=False, calculate_voltage_angles=True, tolerance_mva=CONFIG["solver"]["tolerance_mva"])
        result = extract_result(net, self.data)
        self.assertLess(result["p_balance_error_mw"], 1e-6)
        self.assertLess(result["q_balance_error_mvar"], 1e-6)

    def test_normal_and_restoration_supply_all_loads(self):
        for backup in (None, CONFIG["network"]["selected_backup"]):
            net = make_network(self.data, backup=backup)
            pp.runpp(net, numba=False)
            self.assertEqual(len(net.load), len(self.data.demand_mw.columns))
            self.assertTrue(np.isfinite(net.res_load.p_mw).all())

    def test_shift_schedule_boundaries(self):
        local = pd.DatetimeIndex(["2018-03-01 05:00", "2018-03-01 06:00",
                                  "2018-03-01 22:00", "2018-03-03 06:00",
                                  "2018-03-03 14:00"]).tz_localize(CONFIG["demand"]["timezone"])
        d = CONFIG["demand"]
        np.testing.assert_allclose(demand_factors(local), [d["standby_factor"], d["weekday_factor"],
                                     d["standby_factor"], d["saturday_factor"], d["standby_factor"]])

    def test_all_reference_hours_contiguous(self):
        index = self.data.demand_mw.index
        self.assertEqual(len(index), 8760)
        self.assertTrue((np.diff(index.asi8) == pd.Timedelta(hours=1).value).all())

    def test_config_rejects_invalid_voltage_band(self):
        parent = ROOT / "results" / "generated"
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            path = Path(folder) / "config.json"
            data = json.loads(json.dumps(CONFIG))
            data["network"]["voltage_min_pu"] = data["network"]["voltage_max_pu"]
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                load_config(path)

    def test_manifest_checksum(self):
        meta = json.loads((ROOT / "data" / "cineldi_manifest.json").read_text())
        path = ROOT / "data" / "raw" / meta["filename"]
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), meta["sha256"])
        self.assertIn(meta["version"], meta["filename"])

    def test_downloader_reuses_verified_archive(self):
        spec = importlib.util.spec_from_file_location("download_data", ROOT / "scripts" / "download_data.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch.object(module, "urlopen", side_effect=AssertionError("unexpected download")):
            self.assertTrue(module.ensure_archive().exists())

    def test_downloader_preserves_bad_existing_archive_if_download_fails(self):
        spec = importlib.util.spec_from_file_location("download_data", ROOT / "scripts" / "download_data.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        meta = json.loads((ROOT / "data" / "cineldi_manifest.json").read_text())
        with tempfile.TemporaryDirectory(dir=ROOT / "results" / "generated") as folder:
            existing = Path(folder) / meta["filename"]
            existing.write_bytes(b"incorrect")
            with patch.object(module, "urlopen", return_value=BytesIO(b"bad download")):
                with self.assertRaises(ValueError):
                    module.ensure_archive(destination=folder)
            self.assertEqual(existing.read_bytes(), b"incorrect")

    def test_downloader_verifies_new_archive_before_installing(self):
        spec = importlib.util.spec_from_file_location("download_data", ROOT / "scripts" / "download_data.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(dir=ROOT / "results" / "generated") as folder:
            root = Path(folder)
            payload = b"reference archive fixture"
            meta = {"version": "2023-03-06", "filename": "cineldi_2023-03-06.zip",
                    "sha256": sha256(payload).hexdigest(), "download_url": "https://example.test/data"}
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps(meta))
            with patch.object(module, "urlopen", return_value=BytesIO(payload)) as network:
                archive = module.ensure_archive(manifest, root / "raw")
            network.assert_called_once()
            self.assertEqual(archive.read_bytes(), payload)
            archive.unlink()
            with patch.object(module, "urlopen", return_value=BytesIO(b"incorrect")):
                with self.assertRaises(ValueError):
                    module.ensure_archive(manifest, root / "raw")
            self.assertFalse(archive.exists())


if __name__ == "__main__":
    unittest.main()

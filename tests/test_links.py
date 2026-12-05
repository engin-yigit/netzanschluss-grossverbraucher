"""Checks for the publication's repository-local links."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_delivery.py"
SPEC = importlib.util.spec_from_file_location("verify_delivery", SCRIPT)
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "METHODIK.md").write_text("# Methodik\n", encoding="utf-8")
        self.addCleanup(self.temporary.cleanup)

    def test_existing_link_and_heading(self):
        (self.root / "README.md").write_text("[Methodik](METHODIK.md#methodik)\n", encoding="utf-8")
        VERIFY.verify_links(self.root)

    def test_missing_target_fails(self):
        (self.root / "README.md").write_text("[missing](absent.md)\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            VERIFY.verify_links(self.root)

    def test_parent_escape_fails(self):
        (self.root / "README.md").write_text("[outside](../)\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            VERIFY.verify_links(self.root)

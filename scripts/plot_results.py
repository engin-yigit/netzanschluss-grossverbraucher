"""Generate publication figures from existing tables without running power flows."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from grossverbraucher.delivery_assets import main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", type=Path, default=ROOT / "results" / "tables")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "figures")
    args = parser.parse_args()
    main(args.tables, args.output_dir)

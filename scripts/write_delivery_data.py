"""Generate decision_table.csv and validation.json without new power-flow calculations."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from grossverbraucher.delivery_data import write_files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", type=Path, default=ROOT / "results" / "tables")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "results" / "data")
    args = parser.parse_args()
    write_files(args.tables.resolve(), args.data_dir.resolve(), ROOT / "config" / "study.json",
                ROOT / "data" / "cineldi_manifest.json")
    print("Generated decision_table.csv and validation.json from existing results")


if __name__ == "__main__":
    main()

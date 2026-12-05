"""Build the German executive summary from existing study results."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from grossverbraucher.reporting import Builder, Study, fonts, make_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "reports")
    parser.add_argument("--font-dir", type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    fonts(args.font_dir)
    builder = Builder()
    make_summary(Study(), builder)
    output = args.output_dir / "Netzanschluss_Grossverbraucher_Kurzfassung_DE.pdf"
    builder.build(output, "Kurzfassung")
    print(output)


if __name__ == "__main__":
    main()

"""Reproduce all numerical tables in dependency order."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("baseline", "connection_options", "engineering_review", "operating_plan", "transfer_option")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "tables",
                        help="Final directory for generated tables")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "results" / "data",
                        help="Directory for the derived validation record")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    generated = ROOT / "results" / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="reproduce-", dir=generated) as temporary:
        env = os.environ.copy()
        env["GROSSVERBRAUCHER_RESULTS"] = temporary
        env["PYTHONPATH"] = str(ROOT / "src")
        for module in MODULES:
            print(f"Running {module}", flush=True)
            subprocess.run([sys.executable, "-u", "-B", "-m", f"grossverbraucher.{module}"],
                           cwd=ROOT, env=env, check=True)
        files = sorted(Path(temporary).iterdir())
        if len(files) != 22 or any(not f.is_file() for f in files):
            raise ValueError("Reproduction did not generate the expected 22 files")
        output.mkdir(parents=True, exist_ok=True)
        for path in files:
            temporary_output = output / (path.name + ".tmp")
            shutil.copyfile(path, temporary_output)
            temporary_output.replace(output / path.name)
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "write_delivery_data.py"),
                    "--tables", str(output), "--data-dir", str(args.data_dir.resolve())],
                   cwd=ROOT, check=True)
    print(f"Reproduced {len(files)} tables in {time.monotonic()-start:.1f} s", flush=True)


if __name__ == "__main__":
    main()

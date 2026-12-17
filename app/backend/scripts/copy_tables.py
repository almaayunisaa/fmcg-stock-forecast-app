"""Copy the inventory notebook's tables into backend/data.

Usage: python scripts/copy_tables.py /path/to/outputs/policy/tables
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.data import REQUIRED  # noqa: E402

src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("outputs/policy/tables")
dst = Path(__file__).resolve().parent.parent / "data"
missing = [f for f in REQUIRED if not (src / f).exists()]
if missing:
    sys.exit(f"Missing in {src}: {missing}")
dst.mkdir(exist_ok=True)
for f in REQUIRED:
    shutil.copy2(src / f, dst / f)
print(f"Copied {len(REQUIRED)} files to {dst}")

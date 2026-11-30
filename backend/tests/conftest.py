import sys
from pathlib import Path

# Make `services.*` importable when running `pytest` from backend/ or backend/tests/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

"""Make the shared builders in tests/factories.py importable from every test."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

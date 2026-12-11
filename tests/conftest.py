"""Pytest config — adds project root to sys.path so tests can import vaultx_core and ui.*"""

import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

"""Pytest configuration: put the project root on sys.path.

This lets test modules `import calc`, `import ledger`, `import store`, etc.
regardless of whether the suite is run as `pytest` or `python -m pytest`.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

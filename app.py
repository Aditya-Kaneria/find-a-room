"""Entry point for hosting the API on Vercel, which looks for an `app` in ./app.py.

The code lives in src/findaroom; this only puts src/ on the import path so the app
loads whether or not the host installed the package. Locally, use
`uv run findaroom serve` instead.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from findaroom.api import app

__all__ = ["app"]

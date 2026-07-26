"""Allow `python -m infragen` - the reliable fallback when the console
script isn't on PATH (common on Windows)."""

from infragen.main import app

app()

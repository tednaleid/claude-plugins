# ABOUTME: pytest path setup for the renovate-sweep plugin script
# ABOUTME: makes plugins/renovate-sweep/scripts importable as renovate_sweep

import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[2] / "plugins" / "renovate-sweep" / "scripts"),
)

"""Access to the single-file installer for the tests ported from dev, where the installer is split in misc/installer/NN-*.sh.

BW_TEST_INSTALLER_SCRIPT points the suite at another copy of the script (a red run against an unfixed tree).
"""

import os
from pathlib import Path

from _t7_helpers import ROOT

SCRIPT = Path(os.environ.get("BW_TEST_INSTALLER_SCRIPT") or ROOT / "misc" / "install-bunkerweb.sh")


def installer_path() -> Path:
    return SCRIPT


def installer_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")

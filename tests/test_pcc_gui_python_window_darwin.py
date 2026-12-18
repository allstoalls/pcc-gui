"""The pcc-Python AppKit window owner, built by pcc1 with no Objective-C source.

This is the PCC1 counterpart of the bridge's clang focus oracle: the same
focus, thread-boundary and deallocation facts, plus Metal rendering, an
offscreen pixel readback, a click delivered by the event pump, and window
text in chrome and document slots with a UTF-8 highlight.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gui_compiler import compiler_path

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"


@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit and Metal window")
def test_python_window_owner_without_objective_c(tmp_path: Path, pcc_py_runtime_archive: Path) -> None:
    for name in ("python_metal_window.py", "metal_window_probe.py"):
        shutil.copy(FIXTURES / name, tmp_path / name)
    executable = tmp_path / "python-metal-window"
    env = dict(os.environ)
    env.pop("LC_ALL", None)
    env["PCC_RUNTIME_ARCHIVE"] = str(pcc_py_runtime_archive)
    built = subprocess.run(
        [str(compiler_path()), "--backend", "self", "--ir-scaffold=on",
         str(tmp_path / "python_metal_window.py"), "-o", str(executable)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=600,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    # No class or category was compiled from Objective-C source.
    sections = subprocess.run(["otool", "-l", str(executable)], capture_output=True, text=True, timeout=60)
    assert sections.returncode == 0, sections.stderr
    assert "__objc_classlist" not in sections.stdout
    assert "__objc_catlist" not in sections.stdout
    result = subprocess.run([str(executable)], env=env, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[-2:] == [
        "offscreen 255,255,255 230,20,20 10,40,220 255,255,255",
        "PCC_GUI_PYTHON_WINDOW_OK cycles=3 windows=6 rejected_worker=1 outputs_preserved=1 clicks=3 tracked=20 texts=3",
    ]

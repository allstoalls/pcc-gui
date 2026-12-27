"""Exercise the final frame when a document producer exits after a burst."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit document host")
def test_final_frame_after_diagnostics(tmp_path):
    resources = tmp_path / "resources"
    resources.mkdir()
    renderer = resources / "translated-renderer"
    frame = dict(schema="t2-browser-presentation-v1", width=300, height=200, nodes=[
        dict(index=0, parent=-1, tag="", name="#document", text="",
             attributes={}, children=[], styles=[])
    ])
    renderer.write_text(
        "#!/bin/sh\nsleep 2.2\n"
        "i=0\nwhile [ $i -lt 128 ]; do echo phase; i=$((i+1)); done\n"
        "printf '%s' 'T2_BROWSER_'\n"
        f"echo 'FRAME {json.dumps(frame)}'\n"
    )
    renderer.chmod(0o755)
    config = tmp_path / "config.json"
    config.write_text(json.dumps(dict(name="Document", executable="Document",
                                      identifier="org.example.document-fixture")))
    app = tmp_path / "Document.app"
    subprocess.run([sys.executable, ROOT / "tools/package_document_app.py", "--resources",
                    resources, "--config", config, "--out", app], check=True, timeout=45)
    receipt = tmp_path / "receipt.json"
    subprocess.run([app / "Contents/MacOS/Document", "--once", "--receipt", receipt],
                   check=True, timeout=15)
    assert json.loads(receipt.read_bytes())["translated_document_presented"]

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


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit document host")
def test_boxless_parent_preserves_grid_tracks_and_local_vector(tmp_path):
    """Grid descendants of a contents wrapper have their own measurable boxes."""
    resources = tmp_path / "resources"
    resources.mkdir()
    nodes = []

    def node(parent, tag, attrs=None, **style):
        index = len(nodes)
        if parent >= 0:
            nodes[parent]["children"].append(index)
        nodes.append(dict(index=index, parent=parent, tag=tag, name=tag or "#document",
                          text="", attributes=attrs or {}, children=[], styles=[
                              dict(name=k.replace("_", "-"), value=v, important=False,
                                   ids=0, classes=1, types=0)
                              for k, v in style.items()]))
        return index

    document = node(-1, "")
    grid = node(document, "div", display="grid", height="100%",
                grid_template_columns="30px minmax(0px, 1fr) 60px",
                grid_template_rows="minmax(0, 1fr) 20px")
    wrapper = node(grid, "section", {"id": "wrapper"}, display="contents", color="#0000ff")
    middle = node(wrapper, "section", {"id": "middle"}, grid_area="1/2", display="flex",
                  justify_content="space-between", align_items="center")
    left = node(middle, "svg", {"id": "left", "width": "24", "height": "16"})
    node(left, "use", {"href": "#mark"})
    node(middle, "div", {"id": "right"}, width="min(100%, calc(2 * 12px))", height="16px")
    node(grid, "div", {"id": "footer"}, grid_row="2", grid_column="1 / -1")
    sprite = node(document, "svg", width="0px", height="0px")
    symbol = node(sprite, "symbol", {"id": "mark", "viewBox": "0 0 24 16"})
    node(symbol, "path", {"d": "M0 0h24v16H0z", "fill": "currentColor"})
    frame = dict(schema="t2-browser-presentation-v1", width=600, height=400, nodes=nodes)
    source = resources / "document.json"
    source.write_text(json.dumps(frame))
    renderer = resources / "translated-renderer"
    renderer.write_text('#!/bin/sh\nprintf "T2_BROWSER_FRAME %s\\n" "$(cat "$(dirname "$0")/document.json")"\n')
    renderer.chmod(0o755)
    config = tmp_path / "app.json"
    config.write_text(json.dumps(dict(name="Document", executable="Document",
                                      identifier="org.example.document-layout")))
    app = tmp_path / "Document.app"
    subprocess.run([sys.executable, ROOT / "tools/package_document_app.py", "--resources",
                    resources, "--config", config, "--out", app], check=True, timeout=60)
    receipt = tmp_path / "receipt.json"
    capture = tmp_path / "capture.png"
    subprocess.run([app / "Contents/MacOS/Document", "--once", "--width", "600",
                    "--height", "400", "--receipt", receipt, "--capture", capture],
                   check=True, timeout=20)
    data = json.loads(receipt.read_bytes())
    assert data["translated_document_presented"]
    assert data["node_count"] == len(nodes)
    boxes = {r["id"]: tuple(r[k] for k in ("x", "y", "width", "height"))
             for r in data["rects"]}
    assert boxes["wrapper"] == (0, 0, 0, 0)
    assert boxes["middle"] == (30, 0, 510, 380)
    assert boxes["left"] == (30, 182, 24, 16)
    assert boxes["right"] == (516, 182, 24, 16)
    assert boxes["footer"] == (0, 380, 600, 20)
    assert capture.read_bytes().startswith(b"\x89PNG")

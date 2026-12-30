"""Exercise the final frame when a document producer exits after a burst."""
import json
import os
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
        # A separate blocking AppKit wait per record would exceed the timeout.
        "i=0\nwhile [ $i -lt 1536 ]; do echo phase; i=$((i+1)); done\n"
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


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit document host")
def test_live_layout_round_trip_and_stale_generation(tmp_path):
    resources = tmp_path / "resources"
    resources.mkdir()
    config = tmp_path / "app.json"
    config.write_text(json.dumps(dict(name="Document", executable="Document", layout=True,
                                      status="Layout inspection",
                                      identifier="org.example.measured-document")))
    app = tmp_path / "Document.app"
    renderer = resources / "translated-renderer"
    renderer.write_text(f"#!{sys.executable}\n" + r"""
import json, os, struct, sys
assert os.environ['PCC_DOCUMENT_LAYOUT'] == '1'
assert os.environ['TZ']
if 'EXPECT_ZONE' in os.environ: assert os.environ['TZ'] == os.environ['EXPECT_ZONE']
def render(gen, width):
    rules = {'display':'flex', 'width':width, 'height':'48px', 'padding':'4px 8px 8px',
             'gap':'6px 12px', 'border':'1px solid black'}
    nodes = [dict(index=0,parent=-1,name='#document',tag='',text='',attributes={},children=[1],styles=[]),
             dict(index=1,parent=0,name='div',tag='div',text='',attributes={},children=[],styles=[
                 dict(name=k,value=v,important=False,ids=0,classes=1,types=0) for k,v in rules.items()])]
    print('T2_BROWSER_FRAME '+json.dumps(dict(schema='t2-browser-presentation-v1',width=600,height=400,nodes=nodes)))
    print('T2_BROWSER_BOX', gen, 1, flush=True)
    packet=sys.stdin.buffer.read(64)
    if not packet: return
    frame,node,*numbers=struct.unpack('<II14i', packet)
    assert (frame,node)==(gen,1)
    print(json.dumps([v/64 for v in numbers]),file=sys.stderr,flush=True)
render(1,'75%')
render(2,'211.125px')
if os.environ.get('LATE_FAILURE'):sys.exit(7)
if os.environ.get('BAD_FRAME'):print('T2_BROWSER_BOX 1 1',flush=True)
""")
    renderer.chmod(0o755)
    subprocess.run([sys.executable, ROOT / "tools/package_document_app.py", "--resources",
                    resources, "--config", config, "--out", app], check=True, timeout=60)
    receipt = tmp_path / "receipt.json"
    command = [app / "Contents/MacOS/Document", "--once", "--width", "600",
               "--height", "400", "--receipt", receipt]
    environment = dict(os.environ)
    environment.pop('TZ', None)
    subprocess.run(command, env=environment, check=True, timeout=20)
    first, second = [json.loads(line) for line in (tmp_path / "receipt.json.stderr").read_text().splitlines()]
    assert first[:-1] == [0, 0, 450, 48, 8, 4, 8, 8, 432, 34, 448, 46, 12]
    assert second[:-1] == [0, 0, 211.125, 48, 8, 4, 8, 8, 193.125, 34, 209.125, 46, 12]
    assert first[-1] == second[-1] > 0
    for item in (receipt, tmp_path / 'receipt.json.2'):
        assert json.loads(item.read_bytes())['document_status'] == 'Layout inspection'
    late = subprocess.run(command, env=dict(os.environ, LATE_FAILURE='1', TZ='Etc/UTC', EXPECT_ZONE='Etc/UTC'),
                          timeout=20, capture_output=True)
    assert late.returncode == 1
    assert b'renderer exited with status 7' in late.stderr
    failed = subprocess.run(command, env=dict(os.environ, BAD_FRAME='1'), timeout=20, capture_output=True)
    assert failed.returncode == 1
    assert b'stale document measurement' in failed.stderr


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit document host")
def test_scroll_extent_clamping_and_restoration(tmp_path):
    resources = tmp_path / "resources"
    resources.mkdir()
    config = tmp_path / 'config.json'
    config.write_text(json.dumps(dict(name='Document', executable='Document', layout=True,
                                      scroll=True, identifier='org.example.document-scroll')))
    renderer = resources / 'translated-renderer'
    renderer.write_text(f'#!{sys.executable}\n' + r"""
import json, sys, struct
def node(index, parent, children, **css):
    return dict(index=index, parent=parent, name='div' if index else '#document', tag='div' if index else '',
                text='', attributes={}, children=children, styles=[
                   dict(name=k,value=v,important=False,classes=0,ids=0,types=1) for k,v in css.items()])
def present(height):
    nodes=[node(0,-1,[1]), node(1,0,[2],width='120px',height='40px',overflow='auto'),
           node(2,1,[],width='250px',height=height)]
    print('T2_BROWSER_FRAME '+json.dumps(dict(schema='t2-browser-presentation-v1',width=600,height=400,nodes=nodes)))
def scroll(g,axis=0,x=0,y=0):
    print('T2_BROWSER_SCROLL',g,1,axis,x,y,flush=True)
    frame,node,*values=struct.unpack('<6I',sys.stdin.buffer.read(24))
    assert (frame,node)==(g,1)
    return [v/64 for v in values]
present('190px')
assert scroll(1)==[250,190,0,0]
assert scroll(1,2,0,99)==[250,190,0,99]
assert scroll(1,1,9000,0)==[250,190,130,99]
assert scroll(1,2,0,300)==[250,190,130,150]
assert scroll(1,3,111,114)==[250,190,111,114]
assert scroll(1,2,0,0)==[250,190,111,0]
assert scroll(1,3,200,20)==[250,190,130,20]
print('T2_BROWSER_BOX 1 2',flush=True)
assert struct.unpack('<II14i',sys.stdin.buffer.read(64))[2:4]==(-130*64,-20*64)
present('16px')
assert scroll(2)==[250,40,130,0]
assert scroll(2,1,-25,0)==[250,40,0,0]
""")
    renderer.chmod(0o755)
    app = tmp_path / 'Document.app'
    subprocess.run([sys.executable, ROOT / 'tools/package_document_app.py', '--resources',
                    resources, '--config', config, '--out', app], check=True, timeout=60)
    receipt = tmp_path / 'receipt'
    result = subprocess.run([app/'Contents/MacOS/Document', '--once', '--receipt', receipt],
                            timeout=20, capture_output=True)
    assert result.returncode == 0, (result.stderr, (tmp_path/'receipt.stderr').read_bytes())

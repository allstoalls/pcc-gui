"""Darwin document input must never race a synchronous geometry response."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != 'darwin', reason='AppKit document host')
def test_edit_activate_and_reject_stale_event_request(tmp_path):
    resources = tmp_path / 'resources'
    resources.mkdir()
    config = tmp_path / 'document.json'
    config.write_text(json.dumps(dict(name='Document', executable='Document', layout=True, events=True,
                                      width=400, height=300, identifier='org.example.document.events')))
    app = tmp_path / 'Document.app'
    renderer = resources / 'translated-renderer'
    renderer.write_text(f'#!{sys.executable}\n' + r"""
import json, os, struct, sys
assert os.environ['PCC_DOCUMENT_EVENTS'] == os.environ['PCC_DOCUMENT_LAYOUT'] == '1'
assert 'TAGC_DOCUMENT_CLICKS' not in os.environ
def node(index, parent, tag, children, attributes, text=''):
    styles = [dict(name=k, value=v, important=False, ids=0, classes=1, types=0)
              for k,v in [('width','200px'), ('height','48px'), ('background-color','#ffffff')]] if tag else []
    return dict(index=index, parent=parent, tag=tag, name=tag or ('#text' if index else '#document'),
                children=children, attributes=attributes, styles=styles, text=text)
def present(generation, text=''):
    nodes = [node(0,-1,'',[1,3],{}), node(1,0,'div',[2],{'contenteditable':'true','role':'textbox'}),
             node(2,1,'',[],{},text), node(3,0,'button',[],{'aria-label':'Apply'})]
    if generation == 4:
        nodes[1]['attributes']['data-state']='done'
        nodes[3]['attributes']={'aria-label':'Reset','disabled':''}
    print('T2_BROWSER_FRAME '+json.dumps(dict(schema='t2-browser-presentation-v1',width=400,height=300,nodes=nodes)))
    print('T2_BROWSER_BOX',generation,1,flush=True)
    current,index,x,y,w,h,*_ = struct.unpack('<II14i',sys.stdin.buffer.read(64))
    assert (current,index,w,h)==(generation,1,200*64,48*64)
def event(generation, focus):
    for _ in range(40):
        print('T2_BROWSER_READY',generation,focus,flush=True)
        raw=sys.stdin.buffer.read(16)
        if not raw: sys.exit(3)
        current,kind,index,size=struct.unpack('<4I',raw)
        assert current==generation and size<=8192
        payload=sys.stdin.buffer.read(size)
        if kind==1:
            x,y,sx,sy,ox,oy,flags=struct.unpack('<7i',payload)
            assert (x,y,ox,oy,flags)==(100,24 if index==1 else 72,100,24,0)
            payload=b''
        text=payload.decode('utf-16le')
        if kind not in (0,7,8): return (kind,index,text)
    raise AssertionError('no input')
present(1)
if 'STALE' in os.environ:
    print('T2_BROWSER_READY 2 -1',flush=True)
    sys.stdin.buffer.read(1)
    sys.exit(0)
if 'NO_REQUEST' in os.environ: sys.exit(0)
assert event(1,-1)==(1,1,'')
assert event(1,1)==(2,1,'draft 🍜')
present(2,'draft 🍜')
def measure(start,end):
    print('T2_BROWSER_RANGE',2,2,start,end,flush=True)
    g,i,a,b,x,y,w,h=struct.unpack('<4I4i',sys.stdin.buffer.read(32))
    assert (g,i,a,b)==(2,2,start,end)
    return (x,y,w,h)
x,y,w,h=measure(6,8)
assert w>0 and h>0 and 0<x<200*64
assert measure(8,8)==(x+w,y,0,h)
assert event(2,1)==(3,1,'')
assert event(2,1)==(4,1,'')
assert event(2,1)==(1,3,'')
present(3,'Applied')
# A visible copy of the requested text outside the selected context must
# stay pending. Only the next committed frame has the matching ancestor.
for _ in range(40):
    print('T2_BROWSER_READY 3 -1',flush=True)
    generation,kind,index,size=struct.unpack('<4I',sys.stdin.buffer.read(16))
    assert generation==3 and kind in (0,7,8) and size==0
    if kind==0: break
else: raise AssertionError('missing pending wait')
present(4,'Applied')
assert event(4,-1)==(6,0,'')
""")
    renderer.chmod(0o700)
    subprocess.run([sys.executable, ROOT / 'tools/package_document_app.py', '--resources',
                    resources, '--config', config, '--out', app], check=True, timeout=55)
    events = tmp_path / 'input.json'
    events.write_text(json.dumps([
        dict(action='click', attribute='role', value='textbox'),
        dict(action='insert', text='draft 🍜'),
        dict(action='backspace'), dict(action='enter'),
        dict(action='click', attribute='aria-label', value='Apply'),
        dict(action='wait', text='Applied', attribute='data-state', value='done'),
        dict(action='wait-element', attribute='aria-label', value='Reset'),
    ]))
    receipt = tmp_path / 'receipt'
    command = [app / 'Contents/MacOS/Document', '--once',
               '--receipt', receipt, '--exercise-events', events, '--capture', tmp_path / 'display.png', '--observe-layout']
    invalid = subprocess.run([command[0], '--background-exercise'], timeout=10, capture_output=True)
    assert invalid.returncode == 2
    invalid = subprocess.run([*command, '--display-scale', '2'], timeout=10, capture_output=True)
    assert invalid.returncode == 2
    invalid = subprocess.run([*command, '--background-exercise', '--display-scale', '0'], timeout=10, capture_output=True)
    assert invalid.returncode == 2
    result = subprocess.run([*command, '--background-exercise'], timeout=25, capture_output=True)
    assert result.returncode == 0, (result.stderr, (tmp_path/'receipt.stderr').read_bytes())
    result = json.loads((tmp_path / 'receipt.events.json').read_bytes())
    assert result.pop('first_ready_generation') == 1
    first = result.pop('first_ready_seconds')
    times = result.pop('step_seconds')
    assert len(times) == 7 and sorted(times) == times and 0 <= first <= times[0]
    assert result == dict(
        generation=4, focused_node=-1, events=5, steps=7, interactive=True, closed=True)
    metrics = json.loads((tmp_path / 'receipt.3.layout.json').read_bytes())
    assert (metrics['width'],metrics['height']) == (400,300)
    assert any(n['index']==1 and n['width']==200 and n['fonts'] for n in metrics['nodes'])
    assert 'Applied' not in json.dumps(metrics)
    ready = json.loads((tmp_path / 'receipt.3').read_bytes())
    assert ready['interactive_application']
    assert (ready['width'], ready['height'], ready['document_status']) == (400, 300, '')
    assert (tmp_path / 'display.2.png').read_bytes() != (tmp_path / 'display.3.png').read_bytes()
    for flag in ['STALE', 'NO_REQUEST']:
        failed = subprocess.run([*command, '--background-exercise'], env={**os.environ, flag:'1'}, timeout=20, capture_output=True)
        assert failed.returncode == 1
        if flag == 'STALE':
            assert b'stale document event' in failed.stderr

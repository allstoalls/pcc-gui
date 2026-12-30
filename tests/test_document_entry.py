"""A signed entry can only retire into the other packaged document."""

import json
from pathlib import Path
import plistlib
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'tools/package_document_app.py'
package = runpy.run_path(str(TOOL))


def script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('#!/bin/sh\nset -eu\n' + body + '\n')
    path.chmod(0o755)


def test_entry_profile(tmp_path):
    profile = package['entry_profile']
    assert profile(tmp_path, {}) is None
    entry = dict(buttons=['next'], width=300, height=450, password_input='sample')
    config = dict(entry=entry, events=True, layout=True, width=800, height=600)
    with pytest.raises(ValueError, match='executable'):
        profile(tmp_path, config)
    renderer = tmp_path / 'entry/translated-renderer'
    script(renderer, 'exit 0')
    selected = profile(tmp_path, config)
    assert selected == dict(PCCDocumentWidth=300, PCCDocumentHeight=450,
                            PCCDocumentLayout=False, PCCDocumentEvents=False,
                            TAGDocumentButtons=['next'], TAGDocumentPasswordInput='sample')
    for change in (dict(renderer='/other'), dict(width=0), dict(height=True),
                   dict(buttons=['a', 'a']), dict(events=True), dict(entry=entry)):
        with pytest.raises(ValueError):
            profile(tmp_path, dict(entry=entry | change))
    renderer.rename(tmp_path / 'other')
    renderer.symlink_to(tmp_path / 'other')
    with pytest.raises(ValueError, match='executable'):
        profile(tmp_path, config)


def test_full_content_profile():
    window = dict(controls_origin=[12, 15], minimum=[240, 260], material='menu', effect='active',
                  resize=False, zoom=False, fullscreen=False, first_mouse=False,
                  full_content=True, show_on_frame=True)
    profile = package['document_profile']
    assert profile(dict(window=window))['PCCDocumentWindow'] == window
    for change in [dict(minimum=[1, 800]), dict(controls_origin=[False, 1]), dict(zoom=1),
                   dict(material='unknown'), dict(extra=True), dict(full_content=False)]:
        with pytest.raises(ValueError):
            profile(dict(window=window | change))


def test_password_requires_host_that_can_accept_focus(tmp_path):
    resources = tmp_path / 'resources'
    script(resources / 'translated-renderer', 'exit 0')
    script(resources / 'entry/translated-renderer', 'exit 0')
    info = tmp_path / 'old.app/Contents/Info.plist'
    info.parent.mkdir(parents=True)
    info.write_bytes(plistlib.dumps(dict(PCCDocumentEntryCapable=True)))
    config = dict(executable='Fixture', entry=dict(buttons=['next'], password_input='field',
                                                  width=260, height=180))
    with pytest.raises(ValueError, match='logical focus'):
        package['package_darwin'](resources, config, tmp_path / 'New.app', tmp_path / 'old.app')
    info.write_bytes(plistlib.dumps(dict(PCCDocumentEntryCapable=True, PCCDocumentSecureFocus=True)))
    with pytest.raises(ValueError, match='UTF-16 selection'):
        package['package_darwin'](resources, config, tmp_path / 'Next.app', tmp_path / 'old.app')


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != 'darwin', reason='AppKit document host')
def test_entry_route(tmp_path):
    resources = tmp_path / 'resources'
    frame = dict(schema='t2-browser-presentation-v1', width=300, height=200, nodes=[
        dict(index=0, parent=-1, tag='', name='#document', text='',
             attributes={}, children=[], styles=[])
    ])
    show = f"echo 'T2_BROWSER_FRAME {json.dumps(frame)}'"
    script(resources / 'translated-renderer', 'test -z "${TAGC_DOCUMENT_CLICKS:-}"\n' + show)
    script(resources / 'entry/translated-renderer',
           'test "$TAGC_DOCUMENT_CLICKS" = 1\n'
           'echo PCC_DOCUMENT_NEXT\n'
           'if read -r unexpected; then exit 3; fi\n'
           'exit "${ROUTE_TEST_STATUS:-42}"')
    window = dict(controls_origin=[12, 15], minimum=[240, 150], material='sidebar', effect='active',
                  resize=True, zoom=True, fullscreen=True, first_mouse=True,
                  full_content=True, show_on_frame=True)
    config = dict(name='Entry fixture', executable='Fixture', identifier='org.example.entry',
                  width=300, height=200, window=window,
                  entry=dict(buttons=['next'], width=260, height=180))
    app = tmp_path / 'Fixture.app'
    package['package_darwin'](resources, config, app, None)
    assert plistlib.loads((app / 'Contents/Info.plist').read_bytes())['PCCDocumentInputSelection']
    host = app / 'Contents/MacOS/Fixture'
    receipt = tmp_path / 'trace'
    args = [host, '--once', '--receipt', receipt]
    for status in ('0', '1'):
        result = subprocess.run(args, env={'PATH': '/usr/bin:/bin', 'ROUTE_TEST_STATUS': status}, timeout=15)
        assert result.returncode == 1
        assert not receipt.exists()
    assert subprocess.run([*args, '--renderer', '/usr/bin/false'], timeout=15).returncode == 2
    subprocess.run(args, check=True, timeout=15)
    assert not (tmp_path / 'trace.entry').exists()
    result = json.loads(receipt.read_bytes())
    assert (result['width'], result['height'], result['resizable']) == (300, 200, True)
    assert result['full_content']
    assert result['controls_origin'] == window['controls_origin']
    assert result['minimum'] == window['minimum']


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != 'darwin', reason='AppKit document host')
def test_secure_field_uses_cascaded_hint_without_changing_value_color(tmp_path):
    resources = tmp_path / 'resources'
    def style(name, value, **extra):
        return dict(name=name, value=value, ids=0, classes=0, types=1, important=False) | extra
    frame = dict(schema='t2-browser-presentation-v1', width=320, height=240, nodes=[
        dict(index=0, parent=-1, tag='', name='#document', text='', attributes={}, children=[1], styles=[]),
        dict(index=1, parent=0, tag='input', name='INPUT', text='', children=[],
             attributes=dict(id='secret', type='password', placeholder='Sample hint'), styles=[
                 style('width', '220px'), style('height', '42px'), style('font-size', '16px'),
                 style('--hint', '#226688'), style('color', '#102030'),
                 style('color', 'var(--hint)', pseudo='::placeholder', classes=1),
                 style('color', '#ffffff', pseudo='::placeholder'),
                 style('opacity', '50%', pseudo='::placeholder')])
    ])
    def show(node):
        message = frame | dict(focus=dict(node=node, active=False))
        return f"echo 'T2_BROWSER_FRAME {json.dumps(message)}'"
    script(resources / 'translated-renderer', 'exit 1')
    script(resources / 'entry/translated-renderer',
           'if [ -n "${INVALID_FOCUS:-}" ]; then\n' + show(2) + '\nelse\n' + show(1) + '\nfi')
    app = tmp_path / 'Field.app'
    config = dict(name='Field', executable='Field', identifier='org.example.document.field',
                  entry=dict(buttons=['next'], password_input='secret', width=320, height=240))
    package['package_darwin'](resources, config, app, None)
    args = [app / 'Contents/MacOS/Field', '--once', '--background-exercise', '--observe-layout',
            '--receipt', tmp_path / 'frame', '--capture', tmp_path / 'field.png']
    assert subprocess.run(args, timeout=15, env={'INVALID_FOCUS':'1','PATH':'/usr/bin:/bin'}).returncode == 1
    subprocess.run(args, timeout=15, check=True)
    report = (tmp_path / 'frame.entry.layout.json').read_bytes()
    assert b'Sample hint' not in report
    layout = json.loads(report)
    profile = subprocess.check_output(['/usr/bin/sips', '-g', 'profile',
                                       tmp_path / 'field.entry.png'], timeout=10)
    assert b'sRGB' in profile
    field, = layout['nodes']
    assert field['fonts']
    assert field['color'] == [16, 32, 48, 255]
    assert layout['secureEditor']['node'] == 1
    assert layout['secureEditor']['placeholderColor'] == [34, 102, 136, 128]

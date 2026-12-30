"""Package an application resource directory using the platform's PCC-GUI document host."""
import argparse
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile


def window_profile(config):
    window = config['window']
    flags = {'full_content', 'resize', 'zoom', 'fullscreen', 'first_mouse', 'show_on_frame'}
    dimensions = {'minimum', 'controls_origin'}
    if (not isinstance(window, dict) or set(window) != flags | dimensions | {'material', 'effect'}
            or any(type(window[name]) is not bool for name in flags)
            or not window['full_content'] or window['material'] not in ('menu', 'sidebar')
            or window['effect'] not in ('active', 'inactive', 'followWindow')):
        raise ValueError('Unsupported document window settings')
    limits = [config.get('width', 600), config.get('height', 700)]
    for name in dimensions:
        pair = window[name]
        if (not isinstance(pair, list) or len(pair) != 2
                or any(type(x) is not int or not 0 <= x <= bound for x, bound in zip(pair, limits))):
            raise ValueError('Unexpected window geometry')
    return window


def document_profile(config):
    size = {}
    for dimension in ('width', 'height'):
        if dimension not in config:
            continue
        value = config[dimension]
        if type(value) is not int or not 1 <= value <= 8192:
            raise ValueError(f'Expected a document {dimension} from 1 to 8192')
        size['PCCDocument' + dimension.title()] = value
    if config.get('events') and not config.get('layout'):
        raise ValueError('Live events require a layout session')
    if config.get('layout') and config.get('buttons'):
        raise ValueError('Layout and legacy button commands require separate channels')
    profile = dict(PCCDocumentLayout=bool(config.get('layout')),
                   PCCDocumentEvents=bool(config.get('events')),
                   TAGDocumentButtons=config.get('buttons', []), **size)
    if 'window' in config:
        profile['PCCDocumentWindow'] = window_profile(config)
    for key, setting in [('password_input','TAGDocumentPasswordInput'),('status','PCCDocumentStatus'),
                         ('opening_label','PCCDocumentOpeningLabel')]:
        if key in config:
            profile[setting]=config[key]
    return profile


def entry_profile(resources, config):
    if 'entry' not in config:
        return None
    entry = config['entry']
    if not isinstance(entry, dict) or entry.keys() - {
        'width', 'height', 'buttons', 'password_input', 'opening_label', 'status', 'window'
    }:
        raise ValueError('Expected an entry document with a fixed renderer')
    buttons = entry.get('buttons')
    if (not isinstance(buttons, list) or not buttons or
            not all(isinstance(b, str) and b for b in buttons) or len(set(buttons)) != len(buttons)):
        raise ValueError('An entry document needs distinct button identifiers')
    if config.get('buttons'):
        raise ValueError('Only the entry document can use the button channel')
    path = resources / 'entry' / 'translated-renderer'
    if (path.parent.is_symlink() or path.is_symlink() or not path.is_file()
            or not path.stat().st_mode & 0o111):
        raise ValueError('Missing executable entry/translated-renderer')
    return document_profile(entry)


def package_darwin(resources, config, output, reuse):
    profile = document_profile(config)
    entry = entry_profile(resources, config)
    executable = config['executable']
    if not executable or Path(executable).name != executable or executable in ('.', '..'):
        raise ValueError('Expected one executable filename')
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        bundle = Path(stage) / output.name
        target = bundle / 'Contents/MacOS' / executable
        target.parent.mkdir(parents=True)
        shutil.copytree(resources, bundle / 'Contents/Resources')
        if reuse:
            info = plistlib.loads((reuse / 'Contents/Info.plist').read_bytes())
            if entry and not info.get('PCCDocumentEntryCapable'):
                raise ValueError('The selected host cannot switch documents')
            if profile.get('TAGDocumentPasswordInput') or (entry or {}).get('TAGDocumentPasswordInput'):
                if not info.get('PCCDocumentSecureFocus'):
                    raise ValueError('Password input needs a host with logical focus and styled placeholders')
                if not info.get('PCCDocumentInputSelection'):
                    raise ValueError('Password input needs a host with UTF-16 selection reporting')
            if (('PCCDocumentWindow' in profile or 'PCCDocumentWindow' in (entry or {}))
                    and not info.get('PCCDocumentWindowCapable')):
                raise ValueError('The selected host cannot present full-content windows')
            if ('width' in config or 'height' in config) and not info.get('PCCDocumentInitialSize'):
                raise ValueError('Requested dimensions require a host with configurable initial size')
            if config.get('layout') and not info.get('PCCDocumentLayoutCapable'):
                raise ValueError('A layout session needs a host with live box readback')
            if config.get('scroll') and not info.get('PCCDocumentScroll'):
                raise ValueError('This renderer needs a host with scroll readback')
            if config.get('events') and not info.get('PCCDocumentTextRanges'):
                raise ValueError('Live editing needs a host with text range measurement')
            if config.get('events') and not info.get('PCCDocumentEventsCapable'):
                raise ValueError('Document input needs a host with live events')
            if info.get('PCCDocumentProtocol') != 2:
                # Earlier v2 hosts recorded their input protocol in this resource.
                receipt = reuse / 'Contents/Resources/direct-preview.json'
                if not receipt.is_file() or json.loads(receipt.read_bytes()).get('input_protocol') != 2:
                    raise ValueError('The selected host must support document input protocol v2')
            shutil.copy2(reuse / 'Contents/MacOS' / info['CFBundleExecutable'], target)
        else:
            native = Path(__file__).resolve().parents[1] / 'pcc_gui/native'
            sdk = subprocess.check_output(['xcrun','--sdk','macosx','--show-sdk-path'],text=True).strip()
            frameworks = [flag for name in ('AppKit','CoreGraphics','CoreText','Metal','QuartzCore')
                          for flag in ('-framework',name)]
            subprocess.run(['xcrun','--sdk','macosx','clang','-fobjc-arc','-fblocks','-O1',
                            '-Wno-deprecated-declarations','-isysroot',sdk,'-I',str(native),
                            str(native/'pcc_gui_document_host_darwin.m'),
                            str(native/'pcc_gui_metal_render_bridge.m'),*frameworks,'-o',str(target)],check=True)
        layout_capable = not reuse or info.get('PCCDocumentLayoutCapable', False)
        events_capable = not reuse or info.get('PCCDocumentEventsCapable', False)
        entry_capable = not reuse or info.get('PCCDocumentEntryCapable', False)
        window_capable = not reuse or info.get('PCCDocumentWindowCapable', False)
        info = dict(CFBundleName=config['name'], CFBundleDisplayName=config['name'],
                    CFBundleIdentifier=config['identifier'], CFBundlePackageType='APPL',
                    CFBundleExecutable=executable, CFBundleVersion='1', CFBundleShortVersionString='0.1',
                    NSHighResolutionCapable=True, NSRequiresAquaSystemAppearance=True,
                    PCCDocumentInitialSize=not reuse or info.get('PCCDocumentInitialSize', False),
                    PCCDocumentLayoutCapable=layout_capable,
                    PCCDocumentEntryCapable=entry_capable,
                    PCCDocumentWindowCapable=window_capable,
                    PCCDocumentSecureFocus=not reuse or info.get('PCCDocumentSecureFocus', False),
                    PCCDocumentInputSelection=not reuse or info.get('PCCDocumentInputSelection', False),
                    PCCDocumentScroll=not reuse or info.get('PCCDocumentScroll', False),
                    PCCDocumentTextRanges=not reuse or info.get('PCCDocumentTextRanges', False),
                    PCCDocumentEventsCapable=events_capable,
                    PCCDocumentProtocol=2, **profile)
        if entry:
            info['PCCDocumentEntry'] = entry
        (bundle/'Contents/Info.plist').write_bytes(plistlib.dumps(info))
        subprocess.run(['codesign','--force','--deep','--sign','-',str(bundle)],check=True)
        subprocess.run(['codesign','--verify','--strict','--deep',str(bundle)],check=True)
        bundle.rename(output)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resources',type=Path,required=True)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--reuse-host',type=Path)
    args=parser.parse_args()
    output=args.out.absolute()
    if output.exists():
        raise FileExistsError(output)
    if sys.platform!='darwin':
        parser.exit(2, f'PCC-GUI has no native document window provider for {sys.platform} yet. The renderer can run independently.\n')
    output.parent.mkdir(parents=True,exist_ok=True)
    package_darwin(args.resources,json.loads(args.config.read_bytes()),output,args.reuse_host)


if __name__=='__main__':
    main()

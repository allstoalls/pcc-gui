"""Build native arm64 form applications and their Swift framework."""

import argparse
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "pcc_gui"
HOST = GUI / "native/apple"
TARGETS = {
    "simulator": ("iphonesimulator", "arm64-apple-ios17.0-simulator", "IOSSIMULATOR", "iPhoneSimulator"),
    "device": ("iphoneos", "arm64-apple-ios17.0", "IOS", "iPhoneOS"),
    "mac": ("macosx", "arm64-apple-macos14.0", "MACOS", "MacOSX"),
}
BUILD_PLATFORMS = {"mac": 1, "device": 2, "simulator": 7}


def run(*command, **options):
    subprocess.run(command, check=True, timeout=options.pop("timeout", 180), **options)


def metadata(name, executable, identifier, target, kind, *, schemes=(), document_types=()):
    values = dict(CFBundleName=name, CFBundleDisplayName=name, CFBundleExecutable=executable,
                  CFBundleIdentifier=identifier, CFBundlePackageType=kind, CFBundleInfoDictionaryVersion="6.0",
                  CFBundleVersion="1", CFBundleShortVersionString="1.0",
                  CFBundleSupportedPlatforms=[TARGETS[target][3]])
    if target == "mac":
        values.update(LSMinimumSystemVersion="14.0", NSHighResolutionCapable=True)
    else:
        values.update(MinimumOSVersion="17.0", UIDeviceFamily=[1, 2])
        if kind == "APPL":
            values.update(UILaunchStoryboardName="LaunchScreen", UIApplicationSupportsIndirectInputEvents=True,
                          UIFileSharingEnabled=True, LSSupportsOpeningDocumentsInPlace=True,
                          UIRequiredDeviceCapabilities=["arm64"])
    if kind == "APPL" and schemes:
        if any(not re.fullmatch(r"[a-z][a-z0-9.+-]{1,62}", scheme)
               or scheme in ("file", "http", "https", "data", "mailto") for scheme in schemes):
            raise ValueError("expected a custom lowercase URL scheme")
        values["CFBundleURLTypes"] = [dict(CFBundleURLName=identifier, CFBundleURLSchemes=list(schemes))]
    if kind == "APPL" and document_types:
        if any(not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", t) for t in document_types):
            raise ValueError("expected a document type identifier")
        values["CFBundleDocumentTypes"] = [dict(CFBundleTypeName=name + " document",
            CFBundleTypeRole="Viewer", LSHandlerRank="Alternate", LSItemContentTypes=list(document_types))]
    return values


def check_engine(path, target, callback):
    info = subprocess.check_output(["xcrun", "vtool", "-show-build", path], text=True, timeout=20)
    if re.findall(r"^\s*platform\s+(\S+)", info, re.M) != [TARGETS[target][2]]:
        raise ValueError("engine and bundle target differ")
    minimum = re.search(r"^\s*minos\s+(\S+)", info, re.M)
    limit = (14, 0, 0) if target == "mac" else (17, 0, 0)
    if not minimum or tuple(map(int, minimum[1].split("."))) > limit:
        raise ValueError("engine deployment version exceeds the app minimum")
    run("xcrun", "lipo", "-verify_arch", "arm64", path)
    libraries = subprocess.check_output(["xcrun", "otool", "-L", path], text=True, timeout=20)
    if any("libpython" in line.lower() for line in libraries.splitlines()[1:]):
        raise ValueError("Apple packaging requires a PCC executable without libpython")
    symbols = subprocess.check_output(["xcrun", "nm", "-gU", path], text=True, timeout=30)
    if not re.search(r"\b_" + re.escape(callback) + "$", symbols, re.M):
        raise ValueError("missing PCC callback " + callback)
    return minimum[1]


def stamp_host_sdk(source, binary, target, callback):
    """Give the app the SDK of its Swift host before signing.

    Freestanding PCC binaries intentionally have no SDK. UIKit interprets
    that as a legacy app and letterboxes the content. Never retarget an
    engine or mutate a caller's executable.
    """
    minimum = check_engine(source, target, callback)
    sdk = subprocess.check_output(
        ["xcrun", "--sdk", TARGETS[target][0], "--show-sdk-version"], text=True, timeout=20).strip()
    run("xcrun", "vtool", "-set-build-version", str(BUILD_PLATFORMS[target]), minimum, sdk,
        "-replace", "-output", binary, source)


def build_host(parent, target, host, module, *, headers=False):
    sdk, triple, _, _ = TARGETS[target]
    sdk_path = subprocess.check_output(["xcrun", "--sdk", sdk, "--show-sdk-path"], text=True, timeout=20).strip()
    framework = parent / (module + ".framework")
    root = framework / "Versions" / "A" if target == "mac" else framework
    info = root / "Resources" if target == "mac" else root
    info.mkdir(parents=True)
    (info / "Info.plist").write_bytes(plistlib.dumps(metadata(
        module, module, "org.allstoalls." + module.lower(), target, "FMWK")))
    if headers:
        (root / "Headers").mkdir()
        shutil.copyfile(host / (module + ".h"), root / "Headers" / (module + ".h"))
        (root / "Modules").mkdir()
        (root / "Modules/module.modulemap").write_text(
            'framework module ' + module + ' { umbrella header "' + module + '.h" export * }\n')
    if target == "mac":
        (framework / "Versions/Current").symlink_to("A")
        for leaf in [module, "Resources"] + (["Headers", "Modules"] if headers else []):
            (framework / leaf).symlink_to("Versions/Current/" + leaf)
    install = "@rpath/" + str((root / module).relative_to(parent))
    sources = {source.name: source for source in host.glob("*.swift")}
    for shared in ("MountBatch.swift", "AppleApplication.swift", "DocumentWorkspace.swift"):
        sources[shared] = HOST / shared
    run("xcrun", "--sdk", sdk, "swiftc", "-swift-version", "5", "-sdk", sdk_path,
        "-target", triple, "-parse-as-library", "-module-name", module, "-emit-library",
        "-Xlinker", "-install_name", "-Xlinker", install, "-o", root / module,
        *sorted(sources.values()))
    return framework


def sign(path, identity="-", entitlements=None):
    flags = ["--entitlements", entitlements] if entitlements else []
    run("codesign", "--force", "--sign", identity, "--timestamp=none", *flags, path)
    run("codesign", "--verify", "--strict", path)


def build_engine(output, target, entry):
    if not os.environ.get("PCC_RUNTIME_ARCHIVE"):
        raise ValueError("set PCC_RUNTIME_ARCHIVE to a matching, verified archive")
    args = [] if target == "mac" else ["--target", TARGETS[target][1]]
    env = dict(os.environ, PCC_PACKAGE_SITE=str(GUI))
    run(sys.executable, "-m", "pcc", "--backend", "self", *args, "-o", output,
        entry, env=env, timeout=1500)


def package(args, *, host, module, callback, entry):
    destination = args.out.absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError("choose a new output path")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        work = Path(directory)
        if args.xcframework:
            if destination.suffix != ".xcframework":
                raise ValueError("use an .xcframework output")
            frameworks = []
            for target in TARGETS:
                frameworks += ["-framework", build_host(work / target, target, host, module, headers=True)]
            result = work / (module + ".xcframework")
            run("xcrun", "xcodebuild", "-create-xcframework", *frameworks, "-output", result)
            result.rename(destination)
            return
        if destination.suffix != ".app" or not args.target:
            raise ValueError("specify --target and an .app output")
        if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", args.identifier):
            raise ValueError("invalid bundle identifier")
        if args.profile or args.entitlements or args.identity != "-":
            if not (args.target == "device" and args.profile and args.entitlements and args.identity != "-"):
                raise ValueError("device provisioning needs identity, profile and entitlements together")
        mac = args.target == "mac"
        app = work / destination.name
        root = app / "Contents" if mac else app
        binary = root / "MacOS" / module if mac else root / module
        binary.parent.mkdir(parents=True)
        source = args.engine or work / "engine"
        if not args.engine:
            build_engine(source, args.target, entry)
        stamp_host_sdk(source, binary, args.target, callback)
        binary.chmod(0o755)
        (root / "Info.plist").write_bytes(plistlib.dumps(metadata(
            destination.stem, module, args.identifier, args.target, "APPL",
            schemes=args.url_scheme, document_types=args.document_type)))
        if not mac:
            run("xcrun", "--sdk", TARGETS[args.target][0], "ibtool",
                "--minimum-deployment-target", "17.0", "--target-device", "iphone",
                "--target-device", "ipad", "--compile", root / "LaunchScreen.storyboardc",
                HOST / "LaunchScreen.storyboard")
        if args.program:
            resources = root / "Resources" if mac else root
            resources.mkdir(exist_ok=True)
            (resources / "main.py").write_text(args.program.read_text(encoding="utf-8"), encoding="utf-8")
        if args.profile:
            shutil.copyfile(args.profile, root / "embedded.mobileprovision")
        framework = build_host(root / "Frameworks", args.target, host, module)
        sign(framework, args.identity)
        sign(app, args.identity, args.entitlements)
        app.rename(destination)
        if args.target == "device" and args.identity == "-":
            print("Ad hoc device build only. Provision and sign before installing.")


def options(description, identifier):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--engine", type=Path, help="reuse a matching compiled entry")
    parser.set_defaults(program=None)
    parser.add_argument("--identifier", default=identifier)
    parser.add_argument("--url-scheme", action="append", default=[], help="custom URL scheme")
    parser.add_argument("--document-type", action="append", default=[], help="accepted document UTI")
    parser.add_argument("--identity", default="-")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--entitlements", type=Path)
    parser.add_argument("--xcframework", action="store_true")
    return parser


if __name__ == "__main__":
    parser = options(__doc__, "org.allstoalls.pcc.form")
    parser.add_argument("--entry", type=Path, default=ROOT / "examples/kernel_surfaces/focus_form.py")
    args = parser.parse_args()
    package(args, host=HOST, module="PCCSurface", callback="pcc_form_receive", entry=args.entry)

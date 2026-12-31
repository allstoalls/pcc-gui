from pathlib import Path
import plistlib
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_apple_platforms_do_not_share_a_bundle_identity():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        from package_apple import metadata
    finally:
        sys.path.pop(0)
    for target, platform in (("device", "iPhoneOS"), ("simulator", "iPhoneSimulator"), ("mac", "MacOSX")):
        info = metadata("Studio", "Studio", "example.studio", target, "APPL")
        assert plistlib.loads(plistlib.dumps(info))["CFBundleSupportedPlatforms"] == [platform]
        assert ("UILaunchScreen" in info) == (target != "mac")

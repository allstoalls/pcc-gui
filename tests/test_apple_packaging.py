from pathlib import Path
import plistlib
import sys
from unittest.mock import patch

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
        assert info.get("UILaunchStoryboardName") == (None if target == "mac" else "LaunchScreen")


def test_stamping_checks_target_before_writing_and_keeps_minimum_version():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import package_apple as host
    finally:
        sys.path.pop(0)
    source = Path("engine")
    destination = Path("app") / "executable"
    info = "    platform IOSSIMULATOR\n       minos 16.4.1\n"
    with patch.object(host.subprocess, "check_output", side_effect=[info, "engine:\n", "T _pcc_form_receive\n", "27.2\n"]), \
         patch.object(host, "run") as command:
        host.stamp_host_sdk(source, destination, "simulator", "pcc_form_receive")
        command.assert_called_with("xcrun", "vtool", "-set-build-version", "7", "16.4.1", "27.2",
                                   "-replace", "-output", destination, source)
    with patch.object(host.subprocess, "check_output", return_value=info), patch.object(host, "run") as command:
        try:
            host.stamp_host_sdk(source, destination, "device", "pcc_form_receive")
        except ValueError as exc:
            assert "target differ" in str(exc)
        else:
            raise AssertionError("simulator engine accepted for device")
        command.assert_not_called()

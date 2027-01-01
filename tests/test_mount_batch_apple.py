"""Check the native consumer with bytes produced by the real kernel."""

from pathlib import Path
import os
import shutil
import subprocess
import sys

import pytest

from test_pcc_gui_kit_text_copy_host import load_kernel

ROOT = Path(__file__).resolve().parents[1]
SWIFT = ROOT / "pcc_gui" / "native" / "apple"


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin" or not os.getenv("PCC_READING_ROOM_ENGINE"),
                    reason="set PCC_READING_ROOM_ENGINE to the compiled macOS Reading Room engine")
def test_scene_callback_with_native_item_providers(tmp_path):
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        from package_apple import options, package
    finally:
        sys.path.pop(0)
    host = tmp_path / "host"
    host.mkdir()
    for source in SWIFT.glob("*.swift"):
        if source.name not in ("AppleApplication.swift", "MountBatch.swift", "FormWindow.swift"):
            shutil.copy(source, host)
    shutil.copy(ROOT / "tests/apple/CheckScene.swift", host)
    bundle = tmp_path / "Check.app"
    args = options("Reading Room check", "org.example.scene").parse_args([
        "--engine", os.environ["PCC_READING_ROOM_ENGINE"], "--target", "mac", "--out", str(bundle)])
    package(args, host=host, module="PCCSurface", callback="pcc_form_receive", entry=None)
    result = subprocess.run([bundle / "Contents/MacOS/PCCSurface"], timeout=15, check=True,
                            text=True, stdout=subprocess.PIPE)
    assert "Reading Room scene and item providers passed" in result.stdout


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xcrun"), reason="requires AppKit")
def test_first_menu_key_scope_composition_and_reopen(tmp_path):
    binary = tmp_path / "check-application"
    subprocess.run(["xcrun", "swiftc", "-parse-as-library", *sorted(SWIFT.glob("*.swift")),
                    ROOT / "tests/apple/CheckApplication.swift",
                    "-o", binary], check=True, timeout=60)
    subprocess.run([binary], check=True, timeout=15)


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xcrun"), reason="requires Xcode")
def test_swift_receives_owned_batches_after_surface_destruction(tmp_path):
    kit, memory, _ = load_kernel()
    surface = kit.pcc_kit_surface_create(8)
    buffer = memory.allocate(1024)

    def snapshot(out):
        root = kit.pcc_kit_create(-1)
        label = kit.pcc_kit_create(root)
        for index, text in enumerate(["Hello", "你好\0🌎", "你好\0🌎", ""]):
            data = text.encode()
            if data:
                assert kit.pcc_kit_text_copy(label, 3, 4, memory.source(data), len(data), 14, 0) == 0
            size = kit.pcc_kit_surface_commit(root if data else -1, out, 1024)
            assert size > 0
            (tmp_path / str(index)).write_bytes(memory.read(out, size))
        return 0

    memory.callbacks[1] = snapshot
    assert kit.pcc_kit_surface_run(surface, 1, buffer) == 0
    assert kit.pcc_kit_surface_destroy(surface) == 0
    main = tmp_path / "main.swift"
    main.write_text(r'''
import Foundation
let batches = try (0..<4).map { try Data(contentsOf: URL(fileURLWithPath: String($0))) }
var tree = MountedSurface()
try tree.apply(batches[0])
precondition(tree.consoleText == "Hello")
for candidate in [batches[0], batches[2], batches[1].dropLast(), batches[1] + [0]] {
    do { try tree.apply(candidate); fatalError("invalid delta committed") }
    catch { precondition(tree.revision == 1 && tree.consoleText == "Hello") }
}
var wrong = batches[1]
wrong[8] ^= 4
do { try tree.apply(wrong); fatalError("foreign surface") } catch {}
var cycle = batches[1]
cycle.replaceSubrange(56..<64, with: cycle[48..<56])
do { try tree.apply(cycle); fatalError("self parent") } catch {}
try tree.apply(batches[1])
try tree.apply(batches[2])
precondition(tree.consoleText == "你好\0🌎" && tree.rows.count == 2)
try tree.apply(batches[3])
precondition(tree.rows.isEmpty && tree.revision == 4)
''')
    subprocess.run(["xcrun", "swiftc", SWIFT / "MountBatch.swift",
                    main, "-o", tmp_path / "consumer"], check=True, timeout=60)
    subprocess.run([tmp_path / "consumer"], cwd=tmp_path, check=True, timeout=10)


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xcrun"), reason="requires Xcode")
def test_apple_shutdown_can_veto_unsaved_work_and_finishes_once(tmp_path):
    main = tmp_path / "Check.swift"
    main.write_text("""
import SwiftUI
@main struct Check {
    @MainActor static func main() {
        var saves = 0
        var closed = 0
        let app = AppleApplication(EmptyView(), size: .zero, minimum: .zero, save: {
            saves += 1
            return saves > 1
        }, shutdown: { closed += 1 })
        precondition(!app.permitClose() && !app.finished && closed == 0)
        precondition(app.permitClose())
        app.finish()
        app.finish()
        precondition(app.permitClose() && saves == 2 && closed == 1)
    }
}
""")
    subprocess.run(["xcrun", "swiftc", "-parse-as-library", SWIFT / "AppleApplication.swift", main,
                    "-o", tmp_path / "lifecycle"], check=True, timeout=60)
    subprocess.run([tmp_path / "lifecycle"], check=True, timeout=10)

"""Exercise the Android reader on the JVM with actual kernel wire data."""

from pathlib import Path
import shutil
import subprocess

import pytest

from test_pcc_gui_kit_text_copy_host import load_kernel


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("java") or not shutil.which("javac"), reason="requires JDK")
def test_android_form_receives_stable_control_ids_and_rejects_stale_edits(tmp_path):
    kit, mem, _ = load_kernel()
    surface = kit.pcc_kit_surface_create(16)
    buffer = mem.allocate(4096)

    def render(out):
        root = kit.pcc_kit_create(-1)
        field = kit.pcc_kit_create(root)
        button = kit.pcc_kit_create(root)
        for index, text in enumerate(["Learn", "学习\0🌏", "学习\0🌏", ""]):
            data = text.encode()
            assert kit.pcc_kit_text_copy(field, 0, 0, mem.source(data), len(data), 14, 0) == 0
            kit.pcc_kit_key_handler(field, 1)
            assert kit.pcc_kit_control_role(field, 3) == 0
            if index == 0:
                assert kit.pcc_kit_text_copy(button, 0, 50, mem.source(b"Add"), 3, 14, 0) == 0
                kit.pcc_kit_handler(button, 1)
                assert kit.pcc_kit_control_role(button, 4) == 0
            length = kit.pcc_kit_surface_commit(root if text else -1, out, 4096)
            assert length > 0
            (tmp_path / str(index)).write_bytes(mem.read(out, length))
        return 0

    mem.callbacks[1] = render
    assert kit.pcc_kit_surface_run(surface, 1, buffer) == 0
    assert kit.pcc_kit_surface_destroy(surface) == 0
    source = tmp_path / "Probe.java"
    source.write_text(r'''
import org.allstoalls.pcc.gui.FormTree;
import java.nio.file.*;
import java.util.Arrays;

class Probe {
    static void reject(FormTree tree, byte[] data) {
        try {
            tree.apply(data);
            throw new AssertionError("invalid batch accepted");
        } catch (IllegalArgumentException expected) { assert tree.revision() == 1; }
    }

    public static void main(String[] args) throws Exception {
        FormTree tree = new FormTree(Long.parseLong(args[0]));
        byte[] initial = Files.readAllBytes(Paths.get("0"));
        tree.apply(initial);
        assert tree.controls().size() == 2;
        FormTree.Row input = tree.controls().get(0);
        FormTree.Row button = tree.controls().get(1);
        assert input.role == 3 && button.role == 4;
        reject(tree, initial);
        reject(tree, Files.readAllBytes(Paths.get("2")));
        byte[] edit = Files.readAllBytes(Paths.get("1"));
        reject(tree, Arrays.copyOf(edit, edit.length - 1));
        byte[] foreign = edit.clone();
        foreign[8] ^= 1;
        reject(tree, foreign);
        byte[] malformed = edit.clone();
        malformed[160] = (byte) 0xff;
        reject(tree, malformed);
        tree.apply(edit);
        assert tree.lookup(input.id).text.equals("学习\0🌏");
        assert tree.lookup(button.id) == button;
        FormTree.Row updated = tree.lookup(input.id);
        tree.apply(Files.readAllBytes(Paths.get("2")));
        assert tree.lookup(input.id) == updated;
        tree.apply(Files.readAllBytes(Paths.get("3")));
        assert tree.controls().isEmpty() && tree.revision() == 4;
    }
}
''', encoding="utf-8")
    android = Path(__file__).resolve().parents[1] / "pcc_gui/native/android"
    subprocess.run(["javac", "-encoding", "UTF-8", "-d", tmp_path, android / "FormTree.java", source],
                   cwd=tmp_path, check=True, timeout=30)
    subprocess.run(["java", "-ea", "-cp", tmp_path, "Probe", str(surface)],
                   cwd=tmp_path, check=True, timeout=15)

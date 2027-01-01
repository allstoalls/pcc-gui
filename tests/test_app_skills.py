"""Install-like use of the bundled generator, without a package manager or a compiler."""

from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_starter_survives_installation_and_preserves_existing_project(tmp_path):
    installed = tmp_path / ".agents/skills/pcc-app"
    shutil.copytree(ROOT / "skills/pcc-app", installed)
    workspaces = (installed / "references/workspaces.md").read_text()
    assert "open_document" in workspaces and "on_open_url" in workspaces
    generator = installed / "scripts/new_app.py"
    project = tmp_path / "Book tasks"
    title = "Read '书'\nNext"
    command = [sys.executable, "-I", "-B", str(generator), str(project), "--title", title]
    subprocess.run(command, cwd=tmp_path, check=True, timeout=10)
    source = (project / "task_scene.py").read_text()
    assert repr(title) in source
    result = subprocess.run([sys.executable, "-I", "-B", str(project / "check.py"),
                             "--gui-root", str(ROOT)], cwd=tmp_path, check=True,
                            capture_output=True, text=True, timeout=15)
    assert "two independent windows" in result.stdout
    (project / "main.py").write_text("keep me")
    duplicate = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=10)
    assert duplicate.returncode != 0 and "already exists" in duplicate.stderr
    assert (project / "main.py").read_text() == "keep me"
    assert (project / "task_scene.py").read_text() == source

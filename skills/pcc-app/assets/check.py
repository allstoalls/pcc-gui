"""Check the real scene and its rendered state with no native window."""

import argparse
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gui-root", type=Path, required=True)
    args = parser.parse_args()
    gui = args.gui_root.resolve() / "pcc_gui"
    if not (gui / "pcc_gui_application.py").is_file():
        parser.error("expected pcc-gui with the application API")
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(gui)]
    from pcc_gui_form import Form
    from task_scene import application

    app = application()
    first = Form(1, app.mount)
    second = Form(2, app.mount)
    try:
        def row(key):
            return next(entry for entry in first.staged if entry.key == key)

        assert row("empty").text
        assert not first.event(0, -1, 5, "add")
        first.session.dispatch(row("draft").action, "  读书  ")
        assert first.event(0, -1, 5, "add")
        assert row("tasks").items[0]["cells"] == ["读书"]
        assert row("progress").text == "0"
        first.session.dispatch(row("tasks").action, "task-1")
        assert row("progress").text == "100"
        assert any(entry.key == "empty" for entry in second.staged)
    finally:
        first.close()
        second.close()
    assert not app.windows
    print("Scene passed for two independent windows")


if __name__ == "__main__":
    main()

"""The public app -> native surface event -> render contract, without a host loop."""

import json
from pathlib import Path
import sys
import threading

import pytest

from test_python_form import Adapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pcc_gui"))
try:
    from pcc_gui_application import Application, Command, Scene
    from pcc_gui_form import Form, collection, field, label
finally:
    sys.path.pop(0)


def open_form(app, surface):
    form = Form(surface, app.mount)
    form.reconcile(Adapter())
    form.revision = 1
    return form


def test_scoped_commands_shadow_by_id_or_shortcut_and_retire_once():
    events = []

    def setup(window):
        title = window.session.signal("Initial")
        window.on_close = lambda: events.append(("closed", window.session.surface))
        if window.session.surface == 1:
            window.command(Command("local", "Here", lambda w: setattr(title, "value", "Changed"),
                                   "cmd+shift+k", toolbar=True, context=True))
            window.command(Command("run", "Disabled", lambda w: events.append("never"),
                                   enabled=lambda w: False))
        return lambda: [label("title", title.value)]

    app = Application(Scene(setup, "Demo"), multiple=True, keep_alive=True)
    app.command(Command("run", "Run", lambda w: events.append(w.session.surface)))
    app.command(Command("app", "App", lambda w: events.append("app"), "shift+cmd+k"))
    left = open_form(app, 1)
    right = open_form(app, 2)
    assert not left.event(1, -1, 5, "app")
    assert not left.event(1, -1, 5, "run")
    assert not left.event(0, -1, 5, "local")
    assert left.event(1, -1, 5, "local")
    assert right.event(1, -1, 5, "run")
    left.reconcile(Adapter())
    assert left.controls["title"].text == "Changed"
    assert right.controls["title"].text == "Initial"
    left.close()
    left.close()
    assert not left.event(1, -1, 5, "local")
    assert list(app.windows) == [2]
    right.close()
    assert events == [2, ("closed", 1), ("closed", 2)]


def test_bad_scene_or_setup_leaves_no_live_window():
    def fail(window):
        window.command(Command("open", "Open", lambda w: None, "cmd+q"))

    app = Application(Scene(fail, "Demo"))
    with pytest.raises(ValueError, match="standard"):
        open_form(app, 11)
    assert not app.windows
    app.command(Command("test", "Test", lambda w: None, "shift+cmd+k"))
    with pytest.raises(ValueError, match="duplicate shortcut"):
        app.command(Command("other", "Other", lambda w: None, "cmd+shift+k"))
    with pytest.raises(ValueError, match="resident"):
        Application(app.scene, keep_alive=True)


def test_surface_requests_are_owned_consumed_once_and_cancelled_on_close():
    outputs = []

    def setup(w):
        w.on_save = lambda: False
        w.on_drop = outputs.append
        return lambda: [field("editor", "你好", outputs.append, "Book title")]

    app = Application(Scene(setup, "Notes", theme="dark"))
    form = open_form(app, 3)
    window = app.windows[3]
    assert not window.permit_close()
    tokens = [window.open_text(outputs.append), window.paste(outputs.append),
              window.after(50, outputs.append), window.confirm("Delete?", outputs.append)]
    window.copy("a\0b")
    window.focus("editor")
    window.save_text("Example")
    metadata = json.loads(json.dumps(window.describe(form.controls)))
    assert [request["op"] for request in metadata["requests"]] == [
        "open", "paste", "timer", "confirm", "copy", "focus", "save"]
    assert metadata["rows"]["2"]["label"] == "Book title"
    assert form.event(1, tokens[1], 7, "你好")
    assert not form.event(1, tokens[1], 7, "twice")
    assert form.event(1, tokens[0], 8, "")
    window.cancel(tokens[2])
    assert not form.event(1, tokens[2], 7, "")
    assert form.event(1, -1, 11, "🌍")
    form.close()
    assert not window.pending and not form.event(1, tokens[3], 7, "yes")
    assert outputs == ["你好", None, "🌍"]


def test_named_scene_reuses_identity_and_stale_window_cannot_close_a_replacement():
    app = Application(Scene(lambda w: lambda: [], "Editor", identifier="editor"))
    app.register(Scene(lambda w: lambda: [label("text", "Notes")], "Notes", identifier="note"))
    with pytest.raises(ValueError, match="unique"):
        app.register(Scene(lambda w: lambda: [], "Duplicate", identifier="note"))
    app.command(Command("open", "Open notes", lambda w: w.open_scene("note"),
                        keywords=["journal"]))
    main = open_form(app, 1)
    editor = app.windows[1]
    assert main.event(1, -1, 5, "open")
    payload = editor.describe(main.controls)
    assert payload["commands"][0]["keywords"] == ["journal"]
    assert payload["requests"][0]["text"] == "note"
    assert payload["requests"][0]["op"] == "openWindow"
    first = Form(2, lambda session: app.mount_named(session, "note"))
    previous = app.named["note"]
    assert previous.title == "Notes"
    with pytest.raises(RuntimeError, match="already open"):
        Form(3, lambda session: app.mount_named(session, "note"))
    assert list(app.windows) == [1, 2]
    first.close()
    new = Form(4, lambda session: app.mount_named(session, "note"))
    with pytest.raises(RuntimeError, match="no longer belongs"):
        editor.close_window(previous)
    assert app.named["note"] is app.windows[4]
    editor.close_window(app.named["note"])
    assert editor.describe(main.controls)["requests"][-1]["text"] == "4"
    new.close()
    main.close()
    assert not app.windows and not app.named


def test_background_completion_returns_to_ui_and_shutdown_cancels_pending_work():
    received = []
    app = Application(Scene(lambda w: lambda: [], "Workers"))
    form = open_form(app, 7)
    owner = threading.get_ident()
    window = app.windows[7]
    task = window.spawn(lambda stop: threading.get_ident(),
                        lambda value: received.append((value, threading.get_ident())))
    task.thread.join(2)
    assert not received
    assert form.event(1, -1, 10, "")
    assert len(received) == 1 and received[0][0] != owner and received[0][1] == owner
    failed = window.spawn(lambda stop: 1 / 0, received.append, lambda e: received.append(type(e)))
    failed.thread.join(2)
    assert form.event(1, -1, 10, "") and received[-1] is ZeroDivisionError
    other = window.spawn(lambda stop: stop.wait(2), received.append)
    form.close()
    other.thread.join(2)
    assert other.cancelled.is_set() and len(received) == 2


@pytest.mark.parametrize("layout", ["sidebar", "tree", "table", "list"])
def test_collection_sends_stable_item_id_and_validates_shape(layout):
    selected = []
    columns = ["Name", "Count"] if layout == "table" else []
    values = [("a", 0, ["Books", "2"] if columns else ["Books"]),
              ("b", int(layout == "tree"), ["Poetry", "1"] if columns else ["Poetry"])]
    row = collection("library", "Library", values, selected.append, columns=columns,
                     layout=layout, selection="b")
    app = Application(Scene(lambda w: lambda: [row], "Library"))
    form = open_form(app, 1)
    assert form.event(1, row.node, 1, "b")
    assert not form.event(1, row.node, 1, "gone")
    assert selected == ["b"]
    assert app.windows[1].describe(form.controls)["rows"][str(row.node)]["selection"] == "b"
    with pytest.raises(ValueError, match="selection"):
        collection("bad", "List", [], selected.append, selection="missing")
    with pytest.raises(ValueError, match="unique"):
        collection("bad", "List", values + values, selected.append, columns=columns, layout=layout)
    with pytest.raises(ValueError, match="depth"):
        collection("bad", "Tree", [("orphan", 1, ["Lost"])], selected.append, layout="tree")
    form.close()

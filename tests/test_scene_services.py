"""Scene state at the Python boundary of the v3 host."""

import json

import pytest

from test_application_scene import Application, Scene, open_form
from test_python_form import Adapter, Form, button, field, label


def test_disabled_controls_keep_identity_and_block_late_input():
    received = []

    def setup(w):
        enabled = w.session.signal(False)
        return lambda: [
            field("title", "", received.append, autofocus=True, enabled=enabled.value,
                  on_submit=received.append).accessibility("Title", "Press Return"),
            button("add", "Add", lambda: received.append("add"), enabled=enabled.value),
            button("toggle", "Toggle", lambda: setattr(enabled, "value", not enabled.value)),
        ]

    app = Application(Scene(setup, "Test"))
    form = open_form(app, 2)
    window = app.windows[2]
    entry, add, toggle = (row.node for row in form.staged)
    info = window.describe(form.controls)["rows"][str(entry)]
    assert info["autofocus"] and info["submit"] and not info["enabled"]
    assert info["hint"] == "Press Return" and info["label"] == "Title"
    assert not form.event(1, entry, 2, "ignored")
    assert not form.event(1, entry, 21, "ignored")
    assert not form.event(1, add, 1, "")
    assert form.event(1, toggle, 1, "")
    adapter = Adapter()
    form.reconcile(adapter)
    assert adapter.nodes == [entry, add, toggle]
    assert adapter.updates == [(entry, ""), (add, "Add")]
    assert not form.event(0, entry, 21, "stale")
    assert not form.event(1, add, 21, "wrong")
    assert form.event(1, entry, 21, "你好")
    assert form.event(1, add, 1, "")
    assert received == ["你好", "add"]
    with pytest.raises(ValueError):
        window.announce(" ")
    window.announce("Saved")
    window.quit()
    assert [r["op"] for r in window.describe(form.controls)["requests"]] == ["announce", "quit"]
    form.close()


def test_initial_focus_needs_one_field_in_an_application():
    def fields(_):
        return lambda: [field(k, "", print, autofocus=True) for k in ("a", "b")]

    app = Application(Scene(fields, "Test"))
    with pytest.raises(ValueError, match="autofocus"):
        open_form(app, 1)
    assert not app.windows
    with pytest.raises(ValueError, match="Application"):
        Form(2, fields)


def test_file_drop_validates_whole_batch_and_routes_by_live_target():
    deliveries, drags = [], []

    def setup(w):
        w.on_files = lambda event: deliveries.append(("window", event))
        w.on_file_drag = lambda key, phase: drags.append((key, phase))
        return lambda: [
            label("files", "Drop here").drop_files(lambda event: deliveries.append(("files", event))),
            button("disabled", "Disabled", print, enabled=False).drop_files(print),
        ]

    form = open_form(Application(Scene(setup, "Test")), 1)
    target = form.controls["files"].node
    entries = [
        {"uri": "file:///tmp/%E4%B9%A6.txt", "name": "书.txt", "mime": "text/plain"},
        {"uri": "file:///tmp/Old%20books/", "name": "Old books", "mime": "inode/directory"},
    ]
    data = {"files": entries, "x": 4.5, "y": 30, "modifiers": ["alt", "shift"]}
    message = json.dumps(data)
    for invalid in ("{}", "", "bad", "[]"):
        assert not form.event(1, target, 17, invalid)
    for invalid in ({"x": True}, {"x": float("nan")}, {"y": None}, {"files": []},
                    {"files": entries * 65}, {"modifiers": ["ctrl", "ctrl"]}, {"modifiers": ["X"]}):
        assert not form.event(1, target, 17, json.dumps({**data, **invalid}))
    for bad in ({"uri": "https://example.org/file"}, {"uri": "file://server/path"},
                {"uri": "file:////remote/path"}, {"name": "../file"}, {"name": "\0"}, {"mime": 1}):
        invalid = [entries[0], {**entries[1], **bad}]
        assert not form.event(1, target, 17, json.dumps({**data, "files": invalid}))
    assert not form.event(1, target, 18, "drop")
    assert not form.event(1, form.controls["disabled"].node, 17, message)
    assert not form.event(1, 9999, 17, message)
    assert not deliveries and not drags
    assert form.event(1, target, 18, "enter")
    assert form.event(1, target, 18, "leave")
    assert drags == [("files", "enter"), ("files", "leave")] and not deliveries
    assert form.event(1, target, 17, message)
    assert form.event(1, -1, 17, message)
    assert [key for key, _ in deliveries] == ["files", "window"]
    event = deliveries[0][1]
    assert [f.name for f in event.files] == ["书.txt", "Old books"]
    assert event.files[0].mime_type == "text/plain" and event.files[1].uri == entries[1]["uri"]
    assert (event.x, event.y, event.modifiers) == (4.5, 30, ["alt", "shift"])
    form.close()
    assert not form.event(1, target, 17, message)


def test_owned_panels_close_before_parent_and_do_not_alias_global_scenes():
    closed = []

    def setup(w):
        w.on_close = lambda: closed.append(w.session.surface)
        return lambda: [label("label", w.title)]

    app = Application(Scene(setup, "Root"), multiple=True)
    app.register(Scene(setup, "Info", identifier="info"))
    first, second = open_form(app, 1), open_form(app, 2)
    a, b = app.windows[1], app.windows[2]
    shared = Form(3, lambda s: app.mount_named(s, "info"))
    child = Form(4, lambda s: app.mount_panel(s, a, "info"))
    other = Form(5, lambda s: app.mount_panel(s, b, "info"))
    assert a.panels["info"].parent is a and b.panels["info"].parent is b
    assert app.named["info"] is app.windows[3]
    with pytest.raises(RuntimeError, match="already"):
        Form(6, lambda s: app.mount_panel(s, a, "info"))
    with pytest.raises(KeyError):
        a.open_panel("unknown")
    first.close()
    assert closed == [4, 1] and not a.panels and child.session.closed
    assert app.windows[5] is b.panels["info"] and set(app.windows) == {2, 3, 5}
    with pytest.raises(RuntimeError, match="closed"):
        Form(7, lambda s: app.mount_panel(s, a, "info"))
    child.close()
    other.close()
    second.close()
    shared.close()
    assert closed == [4, 1, 5, 2, 3] and not app.windows

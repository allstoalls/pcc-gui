"""Tab ownership, reactive presentation, keyboard choices and close semantics."""

from pathlib import Path
import sys

import pytest

from test_application_scene import Application, Command, Scene
from test_python_form import Adapter, Form, field

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pcc_gui"))
try:
    from pcc_gui_form import tabs
    from pcc_gui_session import AppSession
    from pcc_gui_tabs import Tab, TabGroup
finally:
    sys.path.pop(0)


def test_cycle_wraps_and_active_close_prefers_the_next_enabled_neighbor():
    session = AppSession(4)
    closed = []
    group = TabGroup(session, [Tab("a", "Same name"), Tab("b", "Same name"),
                               Tab("c", "Offline", enabled=False), Tab("d", "Last")],
                     on_close=closed.append)
    assert group.selected == "a"
    assert group.cycle(-1) and group.selected == "d"
    assert group.cycle() and group.selected == "a"
    assert not group.select("c") and not group.close("c")
    assert group.select("b") and group.close() and group.selected == "d"
    assert group.close() and group.selected == "a"
    assert group.close() and group.selected is None
    assert not group.close() and not group.cycle()
    assert closed == ["b", "d", "a"]
    assert group.open(Tab("new", "Untitled")) and group.selected == "new"
    assert group.open(Tab("new", "Replacement")) and group.items[-1].title == "Untitled"
    assert group.open(Tab("more", "One more")) and group.selected == "more"
    assert group.close("new") and group.selected == "more"
    assert not group.close("new") and closed == ["b", "d", "a", "new"]
    session.close()
    with pytest.raises(RuntimeError, match="closed"):
        group.select("more")


def test_drop_and_document_handoff_require_live_tabs_and_preserve_the_source():
    opened = []

    def setup(w):
        group = TabGroup(w.session, [Tab("one", "One"), Tab("two", "Two"), Tab("off", "Off", enabled=False)],
                         on_detach=lambda key: w.open_document("note", key, opened.append))
        w.on_open_url = opened.append
        return lambda: [tabs("bar", "Pages", group)]

    app = Application(Scene(setup, "Viewer"))
    app.register(Scene(lambda w: lambda: [], "Note", identifier="note"))
    form = Form(1, app.mount)
    host = Adapter()
    form.reconcile(host)
    node = host.nodes[0]
    for invalid in ("not json", "null", "[1,2]", '["one","missing"]', '["off","one"]'):
        assert not form.event(0, node, 23, invalid)
    assert form.event(0, node, 23, '["one","two"]')
    form.reconcile(host)
    assert [item["id"] for item in form.controls["bar"].items] == ["two", "one", "off"]
    assert not form.event(0, node, 26, "off")
    assert form.event(0, node, 26, "one")
    w = app.windows[1]
    assert w.pending[1][0]["op"] == "openDocument"
    assert form.event(0, 1, 8, "") and opened == [None]
    assert form.controls["bar"].selection == "one"
    assert not form.event(0, node, 24, "notes://open")
    assert form.event(0, -1, 24, "notes://open") and opened[-1] == "notes://open"
    doc = Form(2, lambda s: app.mount_document(s, "note", "two"))
    assert app.windows[2].document == "two" and not app.named
    form.close()
    assert not doc.session.closed
    doc.close()


def test_invalid_selection_duplicate_keys_and_wrong_owner_are_rejected():
    session = AppSession(1)
    with pytest.raises(ValueError, match="unique"):
        TabGroup(session, [Tab("x", "First"), Tab("x", "Second")])
    with pytest.raises(ValueError, match="enabled"):
        TabGroup(session, [Tab("x", "Disabled", enabled=False)], selected="x")
    with pytest.raises(ValueError, match="id"):
        Tab("", "Blank")
    group = TabGroup(session)
    app = Application(Scene(lambda w: lambda: [tabs("bar", "Documents", group)], "Demo"))
    with pytest.raises(ValueError, match="this window"):
        Form(2, app.mount)
    assert not app.windows
    session.close()


def test_callbacks_keep_drafts_per_id_and_per_window_and_drop_stale_events():
    groups = {}
    released = []

    def setup(window):
        session = window.session
        drafts = {key: session.signal("") for key in ("a", "b")}

        def can_close(key):
            if drafts[key].value:
                window.announce("Save first")
                return False
            return True

        group = TabGroup(session, [Tab("a", "One", closable=False), Tab("b", "Two"),
                                   Tab("c", "Three", enabled=False)],
                         can_close=can_close, on_close=released.append)
        groups[session.surface] = group
        window.command(Command("previous", "Previous", lambda w: group.cycle(-1), "cmd+shift+["))

        def render():
            draft = drafts[group.selected]
            return [tabs("bar", "Notes", group),
                    field(group.selected, draft.value, lambda text: setattr(draft, "value", text))]

        return render

    app = Application(Scene(setup, "Demo"), multiple=True)
    left, right = Form(1, app.mount), Form(2, app.mount)
    host = Adapter()
    left.reconcile(host)
    right.reconcile(Adapter())
    bar, original = host.nodes
    left.revision = 1

    def send(node, kind, value):
        accepted = left.event(left.revision, node, kind, value)
        if accepted:
            left.reconcile(host)
            left.revision += 1
        return accepted

    assert not send(bar, 22, "a") and not send(bar, 22, "c")
    assert not send(bar, 1, "invalid") and not send(bar, 1, "c")
    assert not send(original, 22, "b")
    assert send(original, 2, "你好") and send(bar, 1, "b")
    assert not send(original, 2, "late edit")
    assert not left.event(1, bar, 22, "b")
    assert send(host.nodes[1], 2, "second") and send(bar, 22, "b")
    assert not released and groups[1].selected == "b"
    assert app.windows[1].describe(left.controls)["requests"][0]["text"] == "Save first"
    assert send(-1, 5, "previous") and left.controls["a"].text == "你好"
    assert right.controls["a"].text == "" and groups[2].selected == "a"
    assert send(bar, 1, "b") and left.controls["b"].text == "second"
    assert send(host.nodes[1], 2, "") and send(bar, 22, "b")
    assert not send(bar, 22, "b") and released == ["b"]
    assert left.controls["bar"].selection == "a" and left.controls["a"].text == "你好"
    assert len(right.controls["bar"].items) == 3
    left.close()
    right.close()

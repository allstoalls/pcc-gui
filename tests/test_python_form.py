from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pcc_gui"))
try:
    from pcc_gui_form import Form, field, button, label
finally:
    sys.path.pop(0)


class Adapter:
    def __init__(self):
        self.serial = 0
        self.updates = []
        self.removed = []

    def create(self, parent):
        self.serial += 1
        return self.serial

    def remove(self, node):
        self.removed.append(node)

    def update(self, row):
        self.updates.append((row.node, row.text))

    def order(self, root, nodes):
        self.nodes = nodes


def test_keyed_controls_dispatch_only_live_events():
    def setup(app):
        value = app.signal("name")
        editing = app.signal(True)

        def render():
            text = field("text", value.value, lambda text: setattr(value, "value", text))
            done = button("done", "Done", lambda: setattr(editing, "value", False))
            summary = label("summary", value.value)
            if editing.value:
                return [text, done, summary]
            return [summary, label("text", value.value)]

        return render

    bridge = Adapter()
    form = Form(5, setup)
    form.reconcile(bridge)
    entry, action, summary = bridge.nodes
    form.revision = 1
    assert not form.event(0, action, 1, "")
    assert not form.event(1, entry, 1, "")
    assert form.event(1, entry, 2, "你好")
    bridge.updates.clear()
    form.reconcile(bridge)
    assert bridge.updates == [(entry, "你好"), (summary, "你好")]
    assert form.event(1, action, 1, "")
    form.reconcile(bridge)
    assert bridge.removed == [entry, action]
    assert bridge.nodes[0] == summary and bridge.nodes[1] > summary
    assert not form.event(1, entry, 2, "stale")
    form.close()
    assert not form.event(1, action, 1, "")


def test_conflicting_keys_fail_before_native_mutation():
    with pytest.raises(ValueError, match="unique"):
        Form(7, lambda app: lambda: [label("same", "one"), label("same", "two")])

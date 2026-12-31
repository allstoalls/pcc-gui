"""Declarative controls for a single adaptive form on an engine surface."""

from pcc_gui_session import AppSession


class Control:
    def __init__(self, key, role, text, action=None):
        self.key = key
        self.role = role
        self.text = text
        self.action = action
        self.node = -1


def heading(key, text):
    return Control(key, 1, text)


def label(key, text):
    return Control(key, 2, text)


def field(key, value, changed):
    return Control(key, 3, value, changed)


def button(key, text, clicked, primary=True):
    return Control(key, 4 if primary else 5, text, clicked)


def progress(key, percent):
    if percent < 0 or percent > 100:
        raise ValueError("progress must be between 0 and 100")
    return Control(key, 6, str(percent))


def caption(key, text):
    return Control(key, 7, text)


class Form:
    """Run an event and reconcile its final view once, retaining keyed identity."""

    def __init__(self, handle, setup):
        self.session = AppSession(handle)
        self.render = setup(self.session)
        self.controls = {}
        self.root = -1
        self.revision = 0
        self.dirty = True
        self.staged = []
        self.session.effect(self.describe)

    def describe(self):
        rows = self.render()
        keys = set()
        for row in rows:
            if not isinstance(row.key, str) or not row.key or row.key in keys:
                raise ValueError("controls require unique nonempty string keys")
            if not isinstance(row.text, str) or not 1 <= row.role <= 7:
                raise ValueError("invalid control role or text")
            keys.add(row.key)
        self.staged = rows
        self.dirty = True

    def event(self, revision, node, kind, value):
        if self.session.closed or revision != self.revision:
            return False
        if kind == 0:
            return self.revision == 0 and node == -1
        for row in self.controls.values():
            if row.node != node:
                continue
            if kind == 1 and row.role in (4, 5):
                self.session.dispatch(row.action)
                return True
            if kind == 2 and row.role == 3:
                self.session.dispatch(row.action, value)
                return True
        return False

    def reconcile(self, adapter):
        if not self.dirty:
            return
        if self.root < 0:
            self.root = adapter.create(-1)
        keys = {row.key: row.role for row in self.staged}
        for old in self.controls.values():
            if keys.get(old.key) != old.role:
                adapter.remove(old.node)
        updated = {}
        nodes = []
        for row in self.staged:
            old = self.controls.get(row.key)
            if old is not None and old.role == row.role:
                row.node = old.node
                if row.text != old.text:
                    adapter.update(row)
            else:
                row.node = adapter.create(self.root)
                adapter.update(row)
            nodes.append(row.node)
            updated[row.key] = row
        adapter.order(self.root, nodes)
        self.controls = updated
        self.dirty = False

    def close(self):
        try:
            self.session.close()
        finally:
            self.controls.clear()
            self.staged.clear()
            self.render = None

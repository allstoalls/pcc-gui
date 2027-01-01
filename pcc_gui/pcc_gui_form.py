"""Declarative controls for a single adaptive form on an engine surface."""

import json

from pcc_gui_session import AppSession
from pcc_gui_drop import decode_file_drop


class Control:
    def __init__(self, key, role, text, action=None):
        self.key = key
        self.role = role
        self.text = text
        self.action = action
        self.node = -1
        self.accessible = ""
        self.columns = []
        self.items = []
        self.choices = set()
        self.selection = None
        self.enabled = True
        self.hint = ""
        self.accessible_value = ""
        self.autofocus = False
        self.on_submit = None
        self.on_files = None
        self.tab_group = None

    def accessibility(self, label, hint="", value=""):
        if not all(isinstance(s, str) for s in (label, hint, value)) or not label.strip():
            raise ValueError("accessibility needs a nonempty label and string hint and value")
        self.accessible = label
        self.hint = hint
        self.accessible_value = value
        return self

    def drop_files(self, callback):
        if not callable(callback):
            raise TypeError("a file drop needs a callback")
        self.on_files = callback
        return self


def heading(key, text):
    return Control(key, 1, text)


def label(key, text):
    return Control(key, 2, text)


def field(key, value, changed, accessible="Text input", *, enabled=True, autofocus=False, on_submit=None):
    row = Control(key, 3, value, changed)
    row.accessible = accessible
    row.enabled = enabled
    row.autofocus = autofocus
    row.on_submit = on_submit
    return row


def collection(key, title, items, selected, *, columns=(), layout="list", selection=None, enabled=True):
    """Ordered (id, depth, cells) records. Only a tree may contain child rows."""
    roles = {"list": 8, "tree": 9, "table": 10, "sidebar": 11}
    if layout not in roles or (layout == "table") != bool(columns):
        raise ValueError("only a table needs column headings")
    if not all(isinstance(name, str) and name for name in columns):
        raise ValueError("table headings must be nonempty strings")
    row = Control(key, roles[layout], title, selected)
    row.enabled = enabled
    row.columns = list(columns)
    previous = -1
    for name, depth, cells in items:
        if not isinstance(name, str) or not name or name in row.choices:
            raise ValueError("collection ids must be unique nonempty strings")
        if (not isinstance(depth, int) or depth < 0 or depth > min(32, previous + 1)
                or (layout != "tree" and depth != 0)):
            raise ValueError("invalid tree depth")
        if (isinstance(cells, str) or len(cells) != max(1, len(columns))
                or not all(isinstance(cell, str) for cell in cells)):
            raise ValueError("invalid collection cells")
        previous = depth
        row.choices.add(name)
        row.items.append({"id": name, "depth": depth, "cells": list(cells)})
    if selection is not None and selection not in row.choices:
        raise ValueError("selection must identify a collection item")
    row.selection = selection
    return row


def tabs(key, title, group, *, enabled=True):
    """Render one session-owned group. The app renders the selected document."""
    row = Control(key, 12, title, group.select)
    row.enabled = enabled
    row.tab_group = group
    row.selection = group.selected
    for tab in group.items:
        if tab.enabled:
            row.choices.add(tab.key)
        row.items.append({"id": tab.key, "depth": 0, "cells": [tab.title],
                          "enabled": tab.enabled, "closable": tab.closable})
    return row


def button(key, text, clicked, primary=True, *, enabled=True):
    row = Control(key, 4 if primary else 5, text, clicked)
    row.enabled = enabled
    return row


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
        self.render = None
        self.controls = {}
        self.root = -1
        self.revision = 0
        self.dirty = True
        self.staged = []
        try:
            self.render = setup(self.session)
            self.session.effect(self.describe)
        except BaseException:
            self.close()
            raise

    def describe(self):
        rows = self.render()
        keys = set()
        initial = False
        for row in rows:
            if not isinstance(row.key, str) or not row.key or row.key in keys:
                raise ValueError("controls require unique nonempty string keys")
            if not isinstance(row.text, str) or not 1 <= row.role <= 12:
                raise ValueError("invalid control role or text")
            if row.role >= 8 and self.session.window is None:
                raise ValueError("collections require an Application scene")
            if row.role == 12 and (row.tab_group is None or row.tab_group.session is not self.session):
                raise ValueError("tabs must belong to this window")
            if type(row.enabled) is not bool or type(row.autofocus) is not bool:
                raise TypeError("enabled and autofocus must be booleans")
            if row.on_submit is not None and (row.role != 3 or not callable(row.on_submit)):
                raise TypeError("on_submit needs a field callback")
            if row.autofocus:
                if row.role != 3 or initial:
                    raise ValueError("autofocus must identify at most one field")
                initial = True
            if self.session.window is None and (not row.enabled or row.autofocus or row.on_files is not None
                                                or row.on_submit is not None or row.hint or row.accessible_value):
                raise ValueError("interactive control options require an Application scene")
            if row.role == 11 and keys:
                raise ValueError("a sidebar must be the first control")
            keys.add(row.key)
        self.staged = rows
        self.dirty = True

    def event(self, revision, node, kind, value):
        if self.session.closed or revision != self.revision:
            return False
        if kind == 0:
            return self.revision == 0 and node == -1
        if kind in (17, 18, 21, 22, 23, 26):
            return self._scene_event(node, kind, value)
        if kind >= 5 and self.session.window is not None:
            return self.session.window.event(node, kind, value)
        for row in self.controls.values():
            if row.node != node:
                continue
            if not row.enabled:
                return False
            if kind == 1 and row.role in (4, 5):
                self.session.dispatch(row.action)
                return True
            if kind == 2 and row.role == 3:
                self.session.dispatch(row.action, value)
                return True
            if kind == 1 and row.role >= 8 and value in row.choices:
                self.session.dispatch(row.action, value)
                return True
        return False

    def _scene_event(self, node, kind, value):
        window = self.session.window
        if window is None:
            return False
        target = None
        if node != -1:
            for control in self.controls.values():
                if control.node == node:
                    target = control
                    break
            if target is None or not target.enabled:
                return False
        if kind == 23:
            if target is None or target.role != 12:
                return False
            try:
                move = json.loads(value)
            except (ValueError, RecursionError):
                return False
            if not isinstance(move, list) or len(move) != 2 or not all(isinstance(k, str) for k in move):
                return False
            return self.session.dispatch(target.tab_group.move, move[0], move[1])
        if kind in (22, 26):
            if target is None or target.role != 12 or value not in target.choices:
                return False
            if not any(item["id"] == value and item["closable"] for item in target.items):
                return False
            if kind == 26:
                if target.tab_group.on_detach is None:
                    return False
                self.session.dispatch(target.tab_group.on_detach, value)
                return True
            # Even a veto can issue a confirmation dialog and needs a commit.
            self.session.dispatch(target.tab_group.close, value)
            return True
        if kind == 21:
            if target is None or target.role != 3 or target.on_submit is None:
                return False
            self.session.dispatch(target.on_submit, value)
            return True
        receive = target.on_files if target is not None else window.on_files
        if receive is None:
            return False
        if kind == 18:
            if window.on_file_drag is None or value not in ("enter", "leave"):
                return False
            self.session.dispatch(window.on_file_drag, target.key if target is not None else None, value)
            return True
        drop = decode_file_drop(value)
        if drop is None:
            return False
        self.session.dispatch(receive, drop)
        return True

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
                if row.text != old.text or row.enabled != old.enabled:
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

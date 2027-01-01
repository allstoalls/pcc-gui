"""Declarative controls for a single adaptive form on an engine surface."""

from pcc_gui_session import AppSession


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


def heading(key, text):
    return Control(key, 1, text)


def label(key, text):
    return Control(key, 2, text)


def field(key, value, changed, accessible="Text input"):
    row = Control(key, 3, value, changed)
    row.accessible = accessible
    return row


def collection(key, title, items, selected, *, columns=(), layout="list", selection=None):
    """Ordered (id, depth, cells) records. Only a tree may contain child rows."""
    roles = {"list": 8, "tree": 9, "table": 10, "sidebar": 11}
    if layout not in roles or (layout == "table") != bool(columns):
        raise ValueError("only a table needs column headings")
    if not all(isinstance(name, str) and name for name in columns):
        raise ValueError("table headings must be nonempty strings")
    row = Control(key, roles[layout], title, selected)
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
        for row in rows:
            if not isinstance(row.key, str) or not row.key or row.key in keys:
                raise ValueError("controls require unique nonempty string keys")
            if not isinstance(row.text, str) or not 1 <= row.role <= 11:
                raise ValueError("invalid control role or text")
            if row.role >= 8 and self.session.window is None:
                raise ValueError("collections require an Application scene")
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
        if kind >= 5 and self.session.window is not None:
            return self.session.window.event(node, kind, value)
        for row in self.controls.values():
            if row.node != node:
                continue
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

"""Python window policy and UI-thread actions for native application scenes."""

import json
import threading


def _shortcut(value):
    if not value:
        return ""
    parts = value.lower().split("+")
    key = parts.pop()
    allowed = ("cmd", "ctrl", "alt", "shift")
    if (len(key) != 1 or key not in "abcdefghijklmnopqrstuvwxyz0123456789[]"
            or not ("cmd" in parts or "ctrl" in parts)
            or len(set(parts)) != len(parts) or any(part not in allowed for part in parts)):
        raise ValueError("expected a modified letter or digit such as cmd+shift+d")
    result = "+".join([part for part in allowed if part in parts] + [key])
    if result in ("cmd+q", "cmd+w", "cmd+n", "cmd+h", "cmd+m", "cmd+a", "cmd+c",
                  "cmd+x", "cmd+v", "cmd+z", "cmd+shift+z"):
        raise ValueError("shortcut belongs to a standard application command")
    return result


class Command:
    """An action invoked with the active Window, regardless of its presentation."""

    def __init__(self, name, title, action, shortcut="", menu="Actions",
                 toolbar=False, context=False, enabled=None, keywords=()):
        if not name or not title or not menu or not callable(action):
            raise ValueError("a command needs an id, title, menu and action")
        self.name = name
        self.title = title
        self.action = action
        self.shortcut = _shortcut(shortcut)
        self.menu = menu
        self.toolbar = toolbar
        self.context = context
        self.enabled = enabled
        if isinstance(keywords, str) or not all(isinstance(word, str) for word in keywords):
            raise ValueError("keywords must be a sequence of strings")
        self.keywords = list(keywords)

    def available(self, window):
        return self.enabled is None or bool(self.enabled(window))

    def describe(self, window):
        return {"id": self.name, "title": self.title, "menu": self.menu,
                "shortcut": self.shortcut, "toolbar": self.toolbar,
                "context": self.context, "enabled": self.available(window), "keywords": self.keywords}


def _register(commands, item):
    if item.name in commands:
        raise ValueError("duplicate command id")
    for prior in commands.values():
        if item.shortcut and prior.shortcut == item.shortcut:
            raise ValueError("duplicate shortcut")
    commands[item.name] = item
    return item


class Scene:
    """A window factory. Each invocation gets independent signals and effects."""

    def __init__(self, setup, title, size=(760, 580), identifier="", theme="system", font_size=16):
        if not callable(setup) or not title or theme not in ("system", "light", "dark"):
            raise ValueError("invalid scene setup, title or theme")
        if not 320 <= size[0] <= 8192 or not 300 <= size[1] <= 8192 or not 10 <= font_size <= 48:
            raise ValueError("invalid window or font size")
        self.setup = setup
        self.title = title
        self.width, self.height = size
        self.identifier = identifier
        self.theme = theme
        self.font_size = font_size


class Application:
    def __init__(self, scene, *, multiple=False, keep_alive=False):
        if keep_alive and not multiple:
            raise ValueError("a resident app needs a window factory")
        self.scene = scene
        self.multiple = multiple
        self.keep_alive = keep_alive
        self.commands = {}
        self.windows = {}
        self.scenes = {}
        self.named = {}
        self.focused = None
        self.on_last_window_closed = None
        self.on_reopen = None
        self.on_quit_request = None

    def command(self, item):
        if self.windows:
            raise RuntimeError("register application commands before opening windows")
        return _register(self.commands, item)

    def mount(self, session):
        return self._mount(session, self.scene, "")

    def register(self, scene):
        """Register an opt-in singleton scene beside the ordinary window factory."""
        key = scene.identifier
        if not key or key in self.scenes or key == self.scene.identifier:
            raise ValueError("a named scene needs a unique identifier")
        if self.windows:
            raise RuntimeError("register scenes before opening windows")
        self.scenes[key] = scene

    def mount_named(self, session, key):
        if key in self.named:
            raise RuntimeError("named window is already open")
        return self._mount(session, self.scenes[key], key)

    def mount_panel(self, session, parent, key):
        if self.windows.get(parent.session.surface) is not parent:
            raise RuntimeError("parent window is closed")
        if key in parent.panels:
            raise RuntimeError("panel is already open for this parent")
        return self._mount(session, self.scenes[key], key, parent)

    def mount_document(self, session, key, payload):
        return self._mount(session, self.scenes[key], "", document=payload)

    def _mount(self, session, scene, key, parent=None, document=None):
        if session.surface in self.windows:
            raise RuntimeError("surface already has a window")
        window = Window(self, session, scene, key, parent)
        window.document = document
        self.windows[session.surface] = window
        if parent is not None:
            parent.panels[key] = window
        elif key:
            self.named[key] = window
        session.window = window
        return scene.setup(window)

    def run(self, host):
        """The executable selects its native host. The scene stays portable."""
        return host(self.mount, multiple=self.multiple, keep_alive=self.keep_alive,
                    application=self)


class Task:
    """A worker publishes one result. Only the UI thread delivers the callback."""

    def __init__(self, work, done, failed):
        self.cancelled = threading.Event()
        self.result = None
        self.done = done
        self.failed = failed

        def execute():
            try:
                self.result = (True, work(self.cancelled))
            except Exception as error:
                self.result = (False, error)

        self.thread = threading.Thread(target=execute, daemon=True)
        self.thread.start()

    def cancel(self):
        self.cancelled.set()

    def deliver(self):
        if self.cancelled.is_set():
            return True
        if self.thread.is_alive():
            return False
        self.thread.join()
        success, value = self.result
        if success:
            self.done(value)
        elif self.failed is not None:
            self.failed(value)
        else:
            raise value
        return True


class Window:
    def __init__(self, application, session, scene, key, parent=None):
        self.application = application
        self.session = session
        self.scene = scene
        self.key = key
        self.parent = parent
        self.panels = {}
        self.commands = {}
        self.pending = {}
        self.serial = 0
        self.tasks = []
        self.on_drop = None
        self.on_open_url = None
        self.on_files = None
        self.on_file_drag = None
        self.on_save = None
        self.on_close = None
        self.title = scene.title
        self.theme = scene.theme

    def command(self, item):
        self.session.check_open()
        return _register(self.commands, item)

    def actions(self):
        # A local binding shadows a global one by id or shortcut, even when disabled.
        local = {item.shortcut for item in self.commands.values() if item.shortcut}
        actions = {}
        for key, item in self.application.commands.items():
            if key not in self.commands and item.shortcut not in local:
                actions[key] = item
        actions.update(self.commands)
        return actions

    def describe(self, controls):
        self.session.check_open()
        scene = self.scene
        rows = {}
        for key, row in controls.items():
            rows[str(row.node)] = {"key": key, "label": row.accessible,
                                   "hint": row.hint, "accessibilityValue": row.accessible_value,
                                   "enabled": row.enabled, "autofocus": row.autofocus,
                                   "detach": row.tab_group is not None and row.tab_group.on_detach is not None,
                                   "submit": row.on_submit is not None, "files": row.on_files is not None,
                                   "columns": row.columns, "items": row.items,
                                   "selection": row.selection}
        return {"title": self.title, "width": scene.width, "height": scene.height,
                "identifier": scene.identifier, "theme": self.theme, "fontSize": scene.font_size,
                "commands": [item.describe(self) for item in self.actions().values()],
                "rows": rows, "drop": self.on_drop is not None,
                "files": self.on_files is not None, "dragEvents": self.on_file_drag is not None,
                "quitRequest": self.application.on_quit_request is not None,
                "openURL": self.on_open_url is not None,
                "requests": [pair[0] for pair in self.pending.values()],
                "working": bool(self.tasks)}

    def _request(self, operation, text, done, delay=0):
        self.session.check_open()
        self.serial += 1
        request = {"id": self.serial, "op": operation, "text": text, "delay": delay}
        self.pending[self.serial] = (request, done)
        return self.serial

    def cancel(self, token):
        self.pending.pop(token, None)

    def focus(self, key):
        return self._request("focus", key, None)

    def announce(self, message):
        if not isinstance(message, str) or not message.strip():
            raise ValueError("announcement needs text")
        return self._request("announce", message, None)

    def open_scene(self, key, done=None):
        """Focus the existing window or create it on a desktop host."""
        if key not in self.application.scenes:
            raise KeyError(key)
        return self._request("openWindow", key, done)

    def open_document(self, key, payload, done=None):
        """Create an independent scene instance and report whether it opened."""
        if key not in self.application.scenes:
            raise KeyError(key)
        if not isinstance(payload, str):
            raise TypeError("a document payload must be text")
        message = json.dumps([key, payload], ensure_ascii=False)
        if len(message.encode("utf-8")) > 262144:
            raise ValueError("a document handoff must fit within 256 KiB")
        return self._request("openDocument", message, done)

    def open_panel(self, key, done=None):
        """Open one child per live parent and scene id on the desktop."""
        if key not in self.application.scenes:
            raise KeyError(key)
        return self._request("openPanel", key, done)

    def quit(self):
        """Ask the desktop host to save and close every window."""
        return self._request("quit", "", None)

    def close_window(self, target=None):
        """Address an instance by its lifetime handle, never by a reusable name."""
        if target is None:
            target = self
        handle = target.session.surface
        if self.application.windows.get(handle) is not target:
            raise RuntimeError("window no longer belongs to this application")
        return self._request("closeWindow", str(handle), None)

    def copy(self, text):
        return self._request("copy", text, None)

    def paste(self, done):
        return self._request("paste", "", done)

    def confirm(self, question, done):
        return self._request("confirm", question, done)

    def open_text(self, done):
        return self._request("open", "", done)

    def save_text(self, text, done=None):
        return self._request("save", text, done)

    def after(self, milliseconds, done):
        if not isinstance(milliseconds, int) or not 0 <= milliseconds <= 86400000:
            raise ValueError("invalid timer interval")
        return self._request("timer", "", done, milliseconds)

    def spawn(self, work, done, failed=None):
        self.session.check_open()
        task = Task(work, done, failed)
        self.tasks.append(task)
        return task

    def _deliver(self):
        for task in list(self.tasks):
            if task.deliver():
                self.tasks.remove(task)

    def event(self, node, kind, value):
        if kind == 5:
            item = self.actions().get(value)
            if item is None or not item.available(self):
                return False
            self.session.dispatch(item.action, self)
        elif kind == 7 or kind == 8:
            pair = self.pending.pop(node, None)
            if pair is None:
                return False
            if pair[1] is not None:
                self.session.dispatch(pair[1], value if kind == 7 else None)
        elif kind == 10:
            self.session.dispatch(self._deliver)
        elif kind == 11 and self.on_drop is not None:
            self.session.dispatch(self.on_drop, value)
        elif kind == 24 and node == -1 and self.on_open_url is not None:
            if ":" not in value or not value.split(":", 1)[0] or "\0" in value or len(value.encode("utf-8")) > 65536:
                return False
            self.session.dispatch(self.on_open_url, value)
        else:
            return False
        return True

    def permit_close(self):
        return self.on_save is None or self.session.dispatch(self.on_save) is not False

    def retire(self):
        if self.application.windows.pop(self.session.surface, None) is None:
            return
        error = None
        for panel in list(self.panels.values()):
            try:
                panel.session.close()
            except BaseException as exc:
                if error is None:
                    error = exc
        if self.parent is not None:
            if self.parent.panels.get(self.key) is self:
                del self.parent.panels[self.key]
            self.parent = None
        elif self.key and self.application.named.get(self.key) is self:
            del self.application.named[self.key]
        if self.application.focused is self:
            self.application.focused = None
        for task in self.tasks:
            task.cancel()
        self.tasks.clear()
        self.pending.clear()
        self.commands.clear()
        if self.on_close is not None:
            self.on_close()
        if error is not None:
            raise error

"""AppKit controls owned by a PCC program on the main thread.

The process supplies AppKit and the Objective-C runtime. A Window owns its
target, selectors, menu, and action routes until its event loop closes.
Native text views keep their own undo, selection, composition and scrolling.
"""

import ctypes as c

P, S, I, U, F, B = c.c_void_p, c.c_char_p, c.c_int64, c.c_uint64, c.c_double, c.c_bool


class Rect(c.Structure):
    _fields_ = [("x", F), ("y", F), ("w", F), ("h", F)]


class Size(c.Structure):
    _fields_ = [("w", F), ("h", F)]


class Range(c.Structure):
    _fields_ = [("start", U), ("length", U)]


def function(lib, name, result, args):
    fn = lib[name]
    fn.restype = result
    fn.argtypes = list(args)
    return fn


class Cocoa:
    def __init__(self):
        self.framework = c.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
        self.objc = c.CDLL("/usr/lib/libobjc.A.dylib")
        self.lookup = function(self.objc, "objc_getClass", P, [S])
        self.register = function(self.objc, "sel_registerName", P, [S])
        self.classes = {}
        self.selectors = {}
        self.signatures = {}
        self.dark = False

    def cls(self, name):
        if name not in self.classes:
            value = self.lookup(name.encode())
            if not value:
                raise RuntimeError("AppKit class unavailable: " + name)
            self.classes[name] = value
        return self.classes[name]

    def sel(self, name):
        if name not in self.selectors:
            self.selectors[name] = self.register(name.encode())
        return self.selectors[name]

    def call(self, target, name, result=P, types=(), *args):
        key = (result, types)
        if key not in self.signatures:
            self.signatures[key] = function(self.objc, "objc_msgSend", result, (P, P) + types)
        return self.signatures[key](target, self.sel(name), *args)

    def get(self, target, name):
        return self.call(target, name)

    def put(self, target, name, value, kind=P):
        self.call(target, name, None, (kind,), value)

    def alloc(self, name):
        return self.get(self.cls(name), "alloc")

    def new(self, name):
        return self.get(self.alloc(name), "init")

    def text(self, value):
        data = value.encode("utf-8")
        return self.call(self.cls("NSString"), "stringWithUTF8String:", P, (S,), data)

    def string(self, obj):
        if not obj:
            return ""
        raw = self.call(obj, "UTF8String", S)
        return raw.decode("utf-8") if raw else ""

    def color(self, hexvalue):
        if isinstance(hexvalue, tuple):
            hexvalue = hexvalue[1 if self.dark else 0]
        return self.call(self.cls("NSColor"), "colorWithSRGBRed:green:blue:alpha:", P,
                         (F, F, F, F), int(hexvalue[:2], 16) / 255.0,
                         int(hexvalue[2:4], 16) / 255.0, int(hexvalue[4:6], 16) / 255.0, 1.0)

    def font(self, size, weight=0.0, mono=False):
        kind = "monospacedSystemFontOfSize:weight:" if mono else "systemFontOfSize:weight:"
        return self.call(self.cls("NSFont"), kind, P, (F, F), float(size), float(weight))

    def rect(self, view):
        return self.call(view, "bounds", Rect)

    def frame(self, view, x, y, w, h):
        self.put(view, "setFrame:", Rect(x, y, max(0, w), max(0, h)), Rect)

    def release(self, target):
        self.call(target, "release", None)

    def background(self, view, color, radius=0):
        self.put(view, "setWantsLayer:", True, B)
        layer = self.get(view, "layer")
        self.put(layer, "setBackgroundColor:", self.get(self.color(color), "CGColor"))
        self.put(layer, "setCornerRadius:", float(radius), F)


def _target(api, callback, undo_managers):
    # Only a numeric token crosses the callback. Dispatch after sendEvent:
    # returns, so actions can replace their own views or open modal panels.
    typ = c.CFUNCTYPE(None, P, P, P)
    def route(receiver, action, sender):
        callback(sender)
    thunk = typ(route)
    allocate = function(api.objc, "objc_allocateClassPair", P, [P, S, U])
    add = function(api.objc, "class_addMethod", B, [P, P, typ, S])
    register = function(api.objc, "objc_registerClassPair", None, [P])
    name = ("PCCWindowTarget" + str(id(callback))).encode()
    cls = allocate(api.cls("NSObject"), name, 0)
    if not cls or not add(cls, api.sel("pccPerform:"), thunk, b"v@:@"):
        raise RuntimeError("Cannot install the native action target")
    manager_type = c.CFUNCTYPE(P, P, P, P)
    def manager(receiver, action, editor):
        return undo_managers.get(editor, 0)
    undo = manager_type(manager)
    install = function(api.objc, "class_addMethod", B, [P, P, manager_type, S])
    if not install(cls, api.sel("undoManagerForTextView:"), undo, b"@@:@"):
        raise RuntimeError("Cannot install the editor undo manager")
    register(cls)
    return api.get(api.get(cls, "alloc"), "init"), (thunk, undo), cls


class Window:
    def __init__(self, title, width=1120, height=760, minimum=(780, 540)):
        a = self.api = Cocoa()
        self.pool = a.new("NSAutoreleasePool")
        self.app = a.get(a.cls("NSApplication"), "sharedApplication")
        a.call(self.app, "setActivationPolicy:", B, (I,), 0)
        self.events = []
        self.actions = {}
        self.undo = {}
        self.target, self.thunk, self.target_class = _target(a, self.events.append, self.undo)
        self.window = a.call(a.alloc("NSWindow"), "initWithContentRect:styleMask:backing:defer:", P,
                             (Rect, U, U, B), Rect(0, 0, width, height), 15, 2, False)
        w = self.window
        a.put(w, "setReleasedWhenClosed:", False, B)
        a.put(w, "setTitle:", a.text(title))
        a.put(w, "setContentMinSize:", Size(*minimum), Size)
        a.put(w, "setTabbingMode:", 2, I)
        self.styles = {}
        self.update_appearance()
        self.content = a.get(w, "contentView")
        self.menu = a.new("NSMenu")
        a.put(self.app, "setMainMenu:", self.menu)
        self.mode = a.call(a.text("kCFRunLoopDefaultMode"), "retain")
        self.running = False
        self.size = None
        self.closed = False
        self.views = {}
        self.editors = {}
        self.last_sender = 0

    def update_appearance(self):
        a = self.api
        appearance = a.get(self.window, "effectiveAppearance")
        dark = "Dark" in a.string(a.get(appearance, "name"))
        changed = dark != a.dark
        a.dark = dark
        if changed:
            for key, style in self.styles.items():
                self.paint(key, *style)
        return changed

    def paint(self, key, role, colors, radius=0):
        a = self.api
        v = self.views[key]
        self.styles[key] = (role, colors, radius)
        if role == "panel":
            a.background(v, colors, radius)
        elif role == "label":
            a.put(v, "setTextColor:", a.color(colors))
        elif role == "scroll":
            a.put(v, "setBackgroundColor:", a.color(colors))
        elif role == "editor":
            bg, fg = colors
            a.put(v, "setBackgroundColor:", a.color(bg))
            a.put(self.editors[key], "setBackgroundColor:", a.color(bg))
            a.put(self.editors[key], "setTextColor:", a.color(fg))
            a.put(self.editors[key], "setInsertionPointColor:", a.color(fg))

    def bind(self, sender, key):
        a = self.api
        self.actions[sender] = key
        a.put(sender, "setTarget:", self.target)
        a.put(sender, "setAction:", a.sel("pccPerform:"))

    def add_menu(self, title, items):
        a = self.api
        root = a.new("NSMenuItem")
        menu = a.call(a.alloc("NSMenu"), "initWithTitle:", P, (P,), a.text(title))
        a.put(self.menu, "addItem:", root)
        a.put(root, "setSubmenu:", menu)
        for item in items:
            if not item:
                a.put(menu, "addItem:", a.get(a.cls("NSMenuItem"), "separatorItem"))
                continue
            label, action, key = item
            shifted = key.startswith("+")
            key = key[1:] if shifted else key
            responder = action.endswith(":")
            selector = a.sel(action if responder else "pccPerform:")
            entry = a.call(menu, "addItemWithTitle:action:keyEquivalent:", P, (P, P, P),
                           a.text(label), selector, a.text(key))
            if shifted:
                a.put(entry, "setKeyEquivalentModifierMask:", (1 << 20) | (1 << 17), U)
            if not responder:
                self.bind(entry, action)
        a.release(root)
        a.release(menu)

    def add(self, key, kind, parent=None):
        a = self.api
        if key in self.views:
            raise ValueError("duplicate view " + key)
        v = a.call(a.alloc(kind), "initWithFrame:", P, (Rect,), Rect(0, 0, 10, 10))
        if not v:
            raise RuntimeError("Cannot allocate " + kind)
        a.put(parent or self.content, "addSubview:", v)
        self.views[key] = v
        a.release(v)
        return v

    def box(self, key, color, radius=0, parent=None):
        v = self.add(key, "NSView", parent)
        self.paint(key, "panel", color, radius)
        return v

    def label(self, key, title="", size=13, color=("242833", "DDDFE4"), weight=0.0, mono=False, parent=None):
        a = self.api
        v = self.add(key, "NSTextField", parent)
        for field in ("Editable", "Selectable", "Bordered", "DrawsBackground"):
            a.put(v, "set" + field + ":", False, B)
        a.put(v, "setLineBreakMode:", 4, U)
        a.put(v, "setStringValue:", a.text(title))
        a.put(v, "setFont:", a.font(size, weight, mono))
        self.paint(key, "label", color)
        return v

    def button(self, key, title, symbol="", help_text="", parent=None, size=13, weight=0.0):
        a = self.api
        v = self.add(key, "NSButton", parent)
        a.put(v, "setButtonType:", 7, U)
        a.put(v, "setBezelStyle:", 1, U)
        a.put(v, "setBordered:", False, B)
        a.put(v, "setFont:", a.font(size, weight))
        a.put(v, "setTitle:", a.text(title))
        if symbol:
            icon = a.call(a.cls("NSImage"), "imageWithSystemSymbolName:accessibilityDescription:",
                          P, (P, P), a.text(symbol), a.text(help_text or title or key))
            if icon:
                a.put(v, "setImage:", icon)
                a.put(v, "setImagePosition:", 2 if title else 1, U)
                if title:
                    a.put(v, "setImageHugsTitle:", True, B)
        if help_text:
            a.put(v, "setToolTip:", a.text(help_text))
            a.put(v, "setAccessibilityLabel:", a.text(help_text))
        self.bind(v, key)
        return v

    def field(self, key, placeholder, search=False):
        a = self.api
        v = self.add(key, "NSSearchField" if search else "NSTextField")
        a.put(v, "setPlaceholderString:", a.text(placeholder))
        a.put(v, "setFont:", a.font(12 if search else 13, 0, not search))
        if not search:
            a.put(v, "setBordered:", False, B)
            a.put(v, "setDrawsBackground:", False, B)
            a.put(v, "setFocusRingType:", 1, U)
        self.bind(v, key)
        return v

    def scroll(self, key, color, parent=None):
        a = self.api
        v = self.add(key, "NSScrollView", parent)
        a.put(v, "setHasVerticalScroller:", True, B)
        a.put(v, "setAutohidesScrollers:", True, B)
        self.paint(key, "scroll", color)
        return v

    def editor(self, key, color, size=14, editable=True, inset=(14, 14), ink=("242833", "E4E7EB")):
        a = self.api
        scroll = self.scroll(key, color)
        view = a.call(a.alloc("NSTextView"), "initWithFrame:", P, (Rect,), Rect(0, 0, 500, 200))
        for attr, value in (("RichText", False), ("ImportsGraphics", False), ("Editable", editable),
                            ("Selectable", True), ("AllowsUndo", editable), ("VerticallyResizable", True),
                            ("HorizontallyResizable", False), ("AutomaticQuoteSubstitutionEnabled", False),
                            ("AutomaticDashSubstitutionEnabled", False), ("AutomaticTextReplacementEnabled", False),
                            ("AutomaticTextCompletionEnabled", False),
                            ("AutomaticSpellingCorrectionEnabled", False), ("ContinuousSpellCheckingEnabled", False),
                            ("GrammarCheckingEnabled", False), ("SmartInsertDeleteEnabled", False)):
            a.put(view, "set" + attr + ":", value, B)
        if a.call(view, "respondsToSelector:", B, (P,), a.sel("setWritingToolsBehavior:")):
            a.put(view, "setWritingToolsBehavior:", -1, I)
        if editable:
            self.undo[view] = a.new("NSUndoManager")
            a.put(view, "setDelegate:", self.target)
        a.put(view, "setMinSize:", Size(0, 0), Size)
        a.put(view, "setMaxSize:", Size(10000000, 10000000), Size)
        a.put(view, "setAutoresizingMask:", 2, U)
        a.put(view, "setTextContainerInset:", Size(*inset), Size)
        tc = a.get(view, "textContainer")
        a.put(tc, "setContainerSize:", Size(500, 10000000), Size)
        a.put(tc, "setWidthTracksTextView:", True, B)
        a.put(view, "setBackgroundColor:", a.color(color))
        a.put(view, "setTextColor:", a.color(ink))
        a.put(view, "setFont:", a.font(size, 0, True))
        a.put(view, "setInsertionPointColor:", a.color(ink))
        a.put(scroll, "setDocumentView:", view)
        self.editors[key] = view
        self.styles[key] = ("editor", (color, ink), 0)
        a.release(view)
        return view

    def read(self, key):
        a = self.api
        if key in self.editors:
            return a.string(a.get(self.editors[key], "string"))
        return a.string(a.get(self.views[key], "stringValue"))

    def write(self, key, text):
        a = self.api
        if key in self.editors:
            a.put(self.editors[key], "setString:", a.text(text))
        else:
            a.put(self.views[key], "setStringValue:", a.text(text))

    def focus(self, key):
        a = self.api
        a.call(self.window, "makeFirstResponder:", B, (P,), self.editors.get(key, self.views[key]))

    def select(self, key, start, length=0):
        a = self.api
        view = self.editors[key]
        a.put(view, "setSelectedRange:", Range(start, length), Range)
        a.put(view, "scrollRangeToVisible:", Range(start, length), Range)

    def remove(self, key):
        v = self.views.pop(key)
        self.styles.pop(key, None)
        self.actions.pop(v, None)
        editor = self.editors.pop(key, None)
        if editor in self.undo:
            self.api.put(editor, "setDelegate:", None)
            self.api.release(self.undo.pop(editor))
        self.api.call(v, "removeFromSuperview", None)

    def hidden(self, key, value):
        self.api.put(self.views[key], "setHidden:", value, B)

    def place(self, key, x, y, width, height):
        self.api.frame(self.views[key], x, self.size[1] - y - height, width, height)

    def choose(self, directory=False, save_as=None):
        a = self.api
        if save_as is not None:
            panel = a.get(a.cls("NSSavePanel"), "savePanel")
            a.put(panel, "setNameFieldStringValue:", a.text(save_as))
        else:
            panel = a.get(a.cls("NSOpenPanel"), "openPanel")
            a.put(panel, "setCanChooseFiles:", not directory, B)
            a.put(panel, "setCanChooseDirectories:", directory, B)
            a.put(panel, "setAllowsMultipleSelection:", False, B)
        if a.call(panel, "runModal", I) != 1:
            return None
        return a.string(a.get(a.get(panel, "URL"), "path"))

    def show(self, layout):
        a = self.api
        a.call(self.window, "center", None)
        a.call(self.app, "finishLaunching", None)
        self.resize(layout)
        a.put(self.window, "makeKeyAndOrderFront:", None)
        a.put(self.app, "activateIgnoringOtherApps:", True, B)
        self.running = True

    def resize(self, layout):
        bounds = self.api.rect(self.content)
        size = (int(bounds.w), int(bounds.h))
        if self.size != size:
            self.size = size
            layout(*size)

    def step(self, dispatch, layout, tick, timeout=0.04):
        a = self.api
        pool = a.new("NSAutoreleasePool")
        try:
            until = a.call(a.cls("NSDate"), "dateWithTimeIntervalSinceNow:", P, (F,), timeout)
            event = a.call(self.app, "nextEventMatchingMask:untilDate:inMode:dequeue:", P,
                           (U, P, P, B), 0xffffffffffffffff, until, self.mode, True)
            if event:
                a.put(self.app, "sendEvent:", event)
            self.resize(layout)
            while self.events:
                sender = self.events.pop(0)
                if sender in self.actions:
                    self.last_sender = sender
                    dispatch(self.actions[sender])
            tick()
            a.call(self.app, "updateWindows", None)
            visible = a.call(self.window, "isVisible", B) or a.call(self.window, "isMiniaturized", B)
            return self.running and visible
        finally:
            a.call(pool, "drain", None)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.running = False
        a = self.api
        for editor, manager in self.undo.items():
            a.put(editor, "setDelegate:", None)
            a.release(manager)
        self.undo.clear()
        a.call(self.window, "close", None)
        a.release(self.window)
        a.put(self.app, "setMainMenu:", None)
        a.release(self.menu)
        a.release(self.mode)
        a.release(self.target)
        self.actions.clear()
        self.events.clear()
        a.call(self.pool, "drain", None)
        dispose = function(a.objc, "objc_disposeClassPair", None, [P])
        dispose(self.target_class)
        self.thunk = None

"""Headless contracts for the AppKit controls. Exercise the example on Mac separately."""
import ctypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pcc_gui"))
try:
    from pcc_gui_appkit import P, Range, Rect, Size, Window
finally:
    sys.path.pop(0)


class Record:
    def __init__(self):
        self.names = []

    def put(self, view, name, value, kind=P):
        self.names.append((name, value))

    def get(self, view, name):
        return name

    def string(self, value):
        return self.appearance

    def font(self, size, weight):
        return "font"

    def text(self, text):
        return text

    def cls(self, name):
        return name

    def call(self, *args):
        return "image"

    def sel(self, name):
        return name

    def color(self, colors):
        return colors[self.dark]


def test_control_layouts():
    assert [ctypes.sizeof(t) for t in (Rect, Range, Size)] == [32, 16, 16]


def test_icon_and_title_have_one_alignment():
    w = Window.__new__(Window)
    w.api = Record()
    w.actions, w.target = {}, "target"
    w.add = lambda *args: "button"
    w.button("run", " Run", "play.fill")
    assert ("setImageHugsTitle:", True) in w.api.names
    assert w.actions == {"button": "run"}


def test_editor_repaints_foreground_caret_and_background_together():
    w = Window.__new__(Window)
    w.api = Record()
    w.api.dark = True
    w.window = "window"
    w.api.appearance = "NSAppearanceNameAqua"
    w.views = {"source": "scroll"}
    w.editors = {"source": "editor"}
    w.styles = {"source": ("editor", (("white", "black"), ("ink", "paper")), 0)}
    assert w.update_appearance()
    assert ("setTextColor:", "ink") in w.api.names
    assert ("setBackgroundColor:", "white") in w.api.names
    assert ("setInsertionPointColor:", "ink") in w.api.names
    assert not w.update_appearance()
    w.api.appearance = "NSAppearanceNameDarkAqua"
    assert w.update_appearance()
    assert ("setTextColor:", "paper") in w.api.names
    assert ("setBackgroundColor:", "black") in w.api.names
    assert ("setInsertionPointColor:", "paper") in w.api.names

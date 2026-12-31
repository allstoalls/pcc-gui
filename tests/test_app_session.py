"""Reactive sessions on independent engine surfaces."""

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pcc_gui"))
try:
    from pcc_gui_session import AppSession
finally:
    sys.path.pop(0)


def test_dynamic_dependencies_coalesce_and_clean_up_once():
    events = []
    session = AppSession(7)
    other = AppSession(8)
    left = session.signal("editor")
    right = session.signal("preview")
    show_left = session.signal(True)

    def render():
        text = left.value if show_left.value else right.value
        events.append(text)
        return lambda: events.append("-" + text)

    def change():
        left.value = "pending"
        show_left.value = False
        right.value = "result"

    session.effect(render)
    session.dispatch(change)
    left.value = "stale"
    other.close()
    assert events == ["editor", "-editor", "result"]
    session.close()
    session.close()
    assert events == ["editor", "-editor", "result", "-result"]
    with pytest.raises(RuntimeError, match="closed"):
        left.value = ""


def test_effect_failure_and_recursive_scheduling_do_not_leak_subscriptions():
    app = AppSession(5)
    count = app.signal(0)

    def cycle():
        count.value = count.value + 1

    with pytest.raises(RuntimeError, match="cyclic"):
        app.effect(cycle)
    assert not count.subscribers
    assert not app.effects
    calls = []
    app.effect(lambda: lambda: calls.append(1))

    def fail():
        raise ValueError("cleanup failed")

    app.effect(lambda: fail)
    with pytest.raises(ValueError, match="cleanup failed"):
        app.close()
    assert calls == [1]
    assert not app.effects

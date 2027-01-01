"""Document tabs. Each group belongs to one reactive window session."""


class Tab:
    def __init__(self, key, title, *, enabled=True, closable=True):
        if not isinstance(key, str) or not key or not isinstance(title, str) or not title.strip():
            raise ValueError("tabs need a nonempty id and title")
        if type(enabled) is not bool or type(closable) is not bool:
            raise TypeError("enabled and closable must be booleans")
        self.key = key
        self.title = title
        self.enabled = enabled
        self.closable = closable


class TabGroup:
    """Publish order and selection together. Store document data by key in the app."""

    def __init__(self, session, items=(), *, selected=None, can_close=None, on_close=None, on_detach=None):
        entries = list(items)
        keys = set()
        first = None
        for tab in entries:
            if not isinstance(tab, Tab) or tab.key in keys:
                raise ValueError("expected tabs with unique ids")
            keys.add(tab.key)
            if first is None and tab.enabled:
                first = tab.key
        if selected is None:
            selected = first
        elif not any(tab.key == selected and tab.enabled for tab in entries):
            raise ValueError("selection must identify an enabled tab")
        if any(fn is not None and not callable(fn) for fn in (can_close, on_close, on_detach)):
            raise TypeError("tab handlers must be callable")
        self.session = session
        self._state = session.signal((entries, selected))
        self.can_close = can_close
        self.on_close = on_close
        self.on_detach = on_detach

    def move(self, key, target):
        """Move to the target's index without changing the selected document."""
        items, selected = self._state.value
        keys = [tab.key for tab in items]
        if key == target or key not in keys or target not in keys:
            return False
        start, end = keys.index(key), keys.index(target)
        if not items[start].enabled or not items[end].enabled:
            return False
        updated = list(items)
        updated.insert(end, updated.pop(start))
        self._state.value = (updated, selected)
        return True

    @property
    def items(self):
        return list(self._state.value[0])

    @property
    def selected(self):
        return self._state.value[1]

    def select(self, key):
        items, current = self._state.value
        for tab in items:
            if tab.key == key and tab.enabled:
                if key != current:
                    self._state.value = (items, key)
                return True
        return False

    def cycle(self, step=1):
        """Move in display order with wraparound, skipping disabled tabs."""
        if step not in (-1, 1):
            raise ValueError("step must be 1 or -1")
        items, current = self._state.value
        keys = [tab.key for tab in items if tab.enabled]
        if not keys:
            return False
        return self.select(keys[(keys.index(current) + step) % len(keys)])

    def open(self, tab):
        """Focus an existing document without replacing its identity."""
        if not isinstance(tab, Tab):
            raise TypeError("expected a Tab")
        items, current = self._state.value
        if any(item.key == tab.key for item in items):
            return self.select(tab.key)
        self._state.value = (items + [tab], tab.key if tab.enabled else current)
        return True

    def close(self, key=None):
        """Close the active or named tab. Prefer its right neighbor, then left."""
        state = self._state.value
        items, current = state
        if key is None:
            key = current
        for index, tab in enumerate(items):
            if tab.key != key:
                continue
            if not tab.enabled or not tab.closable:
                return False
            if self.can_close is not None and self.can_close(key) is False:
                return False
            if self._state.value is not state:
                return False
            before, after = items[:index], items[index + 1:]
            if key == current:
                current = None
                for neighbor in after + before[::-1]:
                    if neighbor.enabled:
                        current = neighbor.key
                        break
            self._state.value = (before + after, current)
            if self.on_close is not None:
                self.on_close(key)
            return True
        return False

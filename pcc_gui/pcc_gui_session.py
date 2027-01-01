"""One reactive scope per surface, driven by the owning engine thread.

Callbacks read signals to subscribe and can return cleanup functions. An
event may change many values. Publish once after the outermost event, with
cleanup before the next callback and in reverse creation order at close.
"""


class Signal:
    def __init__(self, session, value):
        self.session = session
        self._value = value
        self.subscribers = []

    @property
    def value(self):
        self.session.check_open()
        current = self.session.current
        if current is not None and current not in self.subscribers:
            self.subscribers.append(current)
            current.inputs.append(self)
        return self._value

    @value.setter
    def value(self, next_value):
        self.session.check_open()
        if next_value is self._value:
            return
        self._value = next_value
        for effect in self.subscribers:
            self.session.enqueue(effect)
        self.session.flush()


class Effect:
    def __init__(self, session, callback):
        self.session = session
        self.callback = callback
        self.cleanup = None
        self.inputs = []
        self.disposed = False

    def detach(self):
        for signal in self.inputs:
            signal.subscribers.remove(self)
        self.inputs.clear()
        cleanup = self.cleanup
        self.cleanup = None
        if cleanup is not None:
            cleanup()

    def run(self):
        if self.disposed:
            return
        self.detach()
        if self.disposed:
            return
        self.session.current = self
        try:
            result = self.callback()
        finally:
            self.session.current = None
        if result is not None:
            if not callable(result):
                raise TypeError("an effect must return a cleanup function or None")
            if self.disposed:
                result()
            else:
                self.cleanup = result

    def dispose(self):
        if self.disposed:
            return
        self.disposed = True
        self.session.effects.remove(self)
        self.callback = None
        self.detach()


class AppSession:
    def __init__(self, surface):
        self.window = None
        self.surface = surface
        self.current = None
        self.effects = []
        self.pending = []
        self.depth = 0
        self.flushing = False
        self.closed = False

    def check_open(self):
        if self.closed:
            raise RuntimeError("surface session is closed")

    def signal(self, initial):
        self.check_open()
        return Signal(self, initial)

    def effect(self, callback):
        self.check_open()
        effect = Effect(self, callback)
        self.effects.append(effect)
        self.enqueue(effect)
        try:
            self.flush()
        except BaseException:
            effect.dispose()
            raise
        return effect

    def enqueue(self, effect):
        if effect not in self.pending:
            self.pending.append(effect)

    def flush(self):
        if self.depth or self.flushing:
            return
        self.flushing = True
        try:
            visits = {}
            while self.pending:
                effect = self.pending.pop(0)
                visits[effect] = visits.get(effect, 0) + 1
                if visits[effect] > 100:
                    raise RuntimeError("cyclic signal updates")
                effect.run()
        finally:
            self.flushing = False

    def dispatch(self, callback, *args):
        self.check_open()
        self.depth += 1
        try:
            return callback(*args)
        finally:
            self.depth -= 1
            self.flush()

    def close(self):
        if self.closed:
            return
        error = None
        if self.window is not None:
            window = self.window
            self.window = None
            try:
                window.retire()
            except BaseException as exc:
                error = exc
        self.closed = True
        self.pending.clear()
        while self.effects:
            try:
                self.effects[-1].dispose()
            except BaseException as exc:
                if error is None:
                    error = exc
        if error is not None:
            raise error

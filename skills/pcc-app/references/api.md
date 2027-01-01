# Native Python API

The [application](https://github.com/allstoalls/pcc-gui/blob/main/pcc_gui/pcc_gui_application.py)
and [form](https://github.com/allstoalls/pcc-gui/blob/main/pcc_gui/pcc_gui_form.py)
modules define the public signatures. Check the user's checkout for differences.

## Ownership

The executable imports `present` from `pcc_gui_apple` at module scope.
Create `Application(Scene(setup, title), multiple=True)` once. Call
`app.run(present)` on the main thread. The scene factory takes a window
and returns a zero-argument render function. Render returns ordered controls.
Create a fresh control description on each render. Every sibling needs a
unique nonempty string key. Keep a key stable across edits and reordering.

Use `window.session.signal(initial)`. Read and assign its `.value` to
subscribe and update. Replace mutable collections on change. Group related
edits in one event. An effect can return cleanup that runs before the next
execution and at window close. Do not retain closed windows in a global list.

## Controls

Import the following from `pcc_gui_form`.

| Control | Behavior |
| --- | --- |
| `heading(key, text)`, `label(key, text)`, `caption(key, text)` | Content hierarchy |
| `field(key, value, changed, accessible)` | Committed text goes to `changed(text)`. Supply a descriptive label. |
| `button(key, title, clicked, primary=True)` | Zero-argument handler. Use one primary action per form. |
| `progress(key, percent)` | An integer from 0 through 100. Handle zero totals. |
| `collection(key, title, items, selected, layout="list")` | Each row is `(string_id, depth, cells)`. Selection passes the id. |

For a sidebar place the collection first. Use one text cell for sidebar,
list and tree. Start trees at depth 0 and increase at most one level at a
time. Supply column headings with `columns=[...]` for a table and match
each row's cell count. Set `selection` to an existing row id or `None`.

## Commands and services

Register `Command(name, title, callback, shortcut, menu)` using
`app.command` before launch or `window.command` inside setup. The callback
takes the current window. Set `toolbar=True`, `context=True` or
`enabled=lambda w: ...` when relevant. A local id or shortcut shadows its
global equivalent. Keep standard system bindings intact.

- `window.focus(key)`, `window.copy(text)`, `window.paste(done)`.
- `window.open_text(done)`, `window.save_text(text, done)`. A cancelled
  request passes `None`. Preserve empty text as a valid document.
- `window.confirm(question, done)` returns "yes" to the callback on approval.
- `window.on_drop = handler` receives text. `window.on_save` may return
  `False` to veto a Mac close. `window.on_close` releases owned resources.
- `window.after(ms, done)` returns a token. Cancel with `window.cancel(token)`.
  A delivered timer calls `done("")`.
- `window.spawn(work, done, failed)` calls `work(cancelled)` on a worker.
  Copy inputs first, check `cancelled.is_set()` in loops and return a value.
  The main thread delivers `done(result)` or `failed(error)`. Call
  `task.cancel()` to suppress delivery and request cancellation.

For a complete example, see [Reading Room](https://github.com/allstoalls/pcc-gui/blob/main/examples/kernel_surfaces/reading_room.py).

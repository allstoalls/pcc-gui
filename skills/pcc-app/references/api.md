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
| `tabs(key, title, group, enabled=True)` | A selectable, scrollable tab strip for this session. Render the selected content separately. |

For a sidebar place the collection first. Use one text cell for sidebar,
list and tree. Start trees at depth 0 and increase at most one level at a
time. Supply column headings with `columns=[...]` for a table and match
each row's cell count. Set `selection` to an existing row id or `None`.

In an application scene, pass an `enabled` boolean to fields, buttons
and collections. Derive it from the same state as the related command.
Set `autofocus=True` on at most one field. Use `on_submit=handle_text`
for Return after composition. Give controls a spoken name with
`.accessibility(label, hint="", value="")`. Editable fields keep their
native value. Use `window.announce(message)` for a completed action.

## Document tabs

Create a group once in setup. Keep drafts in the window keyed by id.

```python
from pcc_gui_tabs import Tab, TabGroup
from pcc_gui_form import tabs, label

def setup(window):
    group = TabGroup(window.session, [Tab("home", "Home", closable=False), Tab("notes", "Notes")])
    return lambda: [tabs("bar", "Pages", group), label("current", group.selected)]
```

Use `group.open(Tab(key, title))` to add or focus a page, `group.select(key)`
to activate it and `group.cycle(-1)` or `group.cycle()` to skip disabled
pages. `group.close()` targets the active page and `group.close(key)` an
explicit id. Pass `can_close=callback` to block a close with `False` and
`on_close=callback` for cleanup after removal. Both receive the id. Handle
`group.selected is None` when the last enabled page disappears. See
[Quick Notes](https://github.com/allstoalls/pcc-gui/blob/main/examples/kernel_surfaces/tabbed_notes.py)
for keyboard commands, separate editor identities and a working empty state.
See [workspaces](workspaces.md) for tab moves, document handoff, the shared
Apple split view, file associations and deep links.

## Commands and services

Register `Command(name, title, callback, shortcut, menu)` using
`app.command` before launch or `window.command` inside setup. The callback
takes the current window. Set `toolbar=True`, `context=True` or
`enabled=lambda w: ...` when relevant. A local id or shortcut shadows its
global equivalent. Keep standard system bindings intact.

The native command picker searches titles, menus, shortcuts and the
optional list `keywords`. On Mac use Command-Shift-P. To keep a single
inspector, register a second `Scene` with a distinct `identifier` through
`app.register(scene)` before launch and call `window.open_scene(identifier)`.
On Mac a repeat request focuses the same window. Use `app.named.get(identifier)`
to find the current instance. A delayed close should target the original
object through `window.close_window(target)`. Released instances are stale.
For one panel per document, call `window.open_panel(identifier)`. A panel
can inspect `window.parent`. It closes with its parent and can veto the
close through `on_save`. On Mac, `window.quit()` requests normal shutdown.
Set `app.on_quit_request` before launch to veto it by returning `False`.
Keep the equivalent phone workflow inside the current scene.

- `window.focus(key)`, `window.copy(text)`, `window.paste(done)`.
- `window.open_text(done)`, `window.save_text(text, done)`. A cancelled
  request passes `None`. Preserve empty text as a valid document.
- `window.confirm(question, done)` returns "yes" to the callback on approval.
- `window.on_drop = handler` receives text. `window.on_save` may return
  `False` to veto a Mac close. `window.on_close` releases owned resources.
- `window.on_files = handler` receives a batch of up to 128 local URLs.
  Use `control.drop_files(handler)` for one target. Read `event.files`
  in order. Each item has `uri`, `name` and a best-effort `mime_type`.
  The event includes `x`, `y` in target points and `modifiers`. Treat names
  as data. Access to file contents is a separate operation. Optional
  `window.on_file_drag(key, phase)` reports enter/leave with a control
  key or `None` for the window. Keep hovering free of data mutations.
- `window.after(ms, done)` returns a token. Cancel with `window.cancel(token)`.
  A delivered timer calls `done("")`.
- `window.spawn(work, done, failed)` calls `work(cancelled)` on a worker.
  Copy inputs first, check `cancelled.is_set()` in loops and return a value.
  The main thread delivers `done(result)` or `failed(error)`. Call
  `task.cancel()` to suppress delivery and request cancellation.

For a complete example, see [Reading Room](https://github.com/allstoalls/pcc-gui/blob/main/examples/kernel_surfaces/reading_room.py).

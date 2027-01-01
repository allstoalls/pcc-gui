# pcc-gui

A declarative desktop GUI framework written in pcc-Python and compiled to native
code by [pcc](https://github.com/allstoalls/pcc): a retained element/control
tree, a Tailwind-like bounded style grammar, layout, theme animation,
CoreGraphics/Metal drawing and an AppKit window bridge, with no libpython at run
time.

PCC can own the entire macOS application loop. The
[AppKit example](examples/native_controls/editor.py) uses
[pcc_gui_appkit](pcc_gui/pcc_gui_appkit.py) to create an editable native
window and dispatch actions directly in Python through PCC's ctypes.
Set `PCC_PACKAGE_SITE` to the checkout's `pcc_gui` directory and compile the
example with PCC. Run the resulting binary with `--check` to exercise
one live action and close the window. This route needs no Swift host.
Run it on the main thread and close the window in a `finally` block.

The Python package exposes the kernel to PCC applications. For native
Apple scenes, PCC compiles the Python program and Xcode builds the Swift
host. See the [application example](#python-application-scenes).

## Build with AI

Give Claude Code, Codex, Cursor or another compatible coding agent the
[PCC App](skills/pcc-app/SKILL.md) and
[PCC App Design](skills/pcc-app-design/SKILL.md) skills. From your project
directory, run the following and choose the agents you use.

```sh
npx skills add allstoalls/pcc-gui
```

To select both skills and three agents explicitly, run

```sh
npx skills add allstoalls/pcc-gui --skill pcc-app pcc-app-design -a codex claude-code cursor
```

Try asking your agent to **build a native Python task list with PCC, keep
the two Mac windows independent, and check the narrow iPhone layout**.
The coding skill includes a starter project and a headless interaction
check. The design skill covers state, layout, keyboard input and accessibility.
The [build guide](skills/pcc-app/references/build.md) covers installing
the project dependencies and selecting a matching runtime.

## Embedded composition trees

On an engine thread, `pcc_kit_surface_create(capacity)` allocates an independent
node pool with its own text storage, focus, hover and removal hook. Pass its
positive handle to `pcc_kit_surface_run(handle, callback, payload)`. Inside the
synchronous `int32_t callback(void *)`, the existing kernel calls operate on
that tree. The default tree resumes on return, including error returns.
Destroy each handle on its creating thread before the thread exits. Callbacks
must return before the next surface operation and must keep borrowed data
valid. Node identifiers are opaque and belong to the tree that created them.

This interface isolates kernel trees. Component registries, schedulers and
application lifecycles still have their existing process-wide scope.
See the [two-tree example](examples/kernel_surfaces/two_trees.py) and
[ABI and ownership contract](pcc_gui/gui_declarative_contract_v1.json).

After layout, `pcc_kit_surface_commit(root, output, capacity_bytes)` emits
one batch into caller-owned, eight-byte aligned storage. It compares the
tree with its last successful snapshot and sends only changed rows and
retired node IDs. UTF-8 bytes travel with their rows, so the host can queue
the buffer without retaining the tree. Apply batches in revision order on
the UI thread. Reject a different surface or a gap in the sequence. With a
short buffer, retry with the returned negative size negated. Failure leaves
the buffer and last successful snapshot unchanged.

```sh
PCC_PACKAGE_SITE="$PWD" pcc1 examples/kernel_surfaces/two_trees.py -o two-trees
./two-trees
```

The [Swift consumer](pcc_gui/native/apple/MountBatch.swift) applies the same
wire format on iOS and macOS. It validates each complete tree before publishing
it, including stale revisions, UTF-8 and sibling order. Applications can scope
reactive state to an engine surface with [AppSession](pcc_gui/pcc_gui_session.py).
An effect observes the signals read in its last call. Group input changes
inside one dispatch to render once. Dispose the session before destroying its
surface. [PCC Studio](https://github.com/allstoalls/pcc-studio) contains the
editor, console, app lifecycle and Apple packaging.

```python
from pcc_gui_session import AppSession

session = AppSession(surface=1)
title = session.signal("New document")
session.effect(lambda: print(title.value))
session.dispatch(setattr, title, "Saved")
session.close()
```

### Native Python forms

[Focus form](examples/kernel_surfaces/focus_form.py) declares controls and
their callbacks in Python. The same script drives a native text field,
buttons and a progress indicator on macOS and iOS. A form has one ordered
list of controls. Keys retain identity across updates. An interaction
belongs to one surface, node and displayed revision. Use short synchronous
callbacks on the UI thread. The Swift host builds adaptive controls and the
Python engine keeps the application state.

With full Xcode selected and `PCC_RUNTIME_ARCHIVE` exported for the
requested target, build into a fresh output path.

```sh
env -u LC_ALL uv run python tools/package_apple.py --target simulator --out /tmp/Focus.app
env -u LC_ALL uv run python tools/package_apple.py --xcframework --out /tmp/PCCSurface.xcframework
```

Use `--entry` for another form. The targets are `mac`, `simulator` and
`device`. PCC compiles the application. Xcode builds the Swift framework,
compiles the iOS launch storyboard and stamps the SDK version on a copy
of the executable before signing. The packager checks the original platform
and deployment target first. This lets UIKit use the full display.
Only a provisioned device build can be installed on an iPhone. The C
interface is in [PCCSurface.h](pcc_gui/native/apple/PCCSurface.h).
The callback receives kind 0 for the first commit, 1 for activation and 2
for a UTF-8 edit. A negative callback result terminates the presentation
session. [CheckForm](tests/apple/CheckForm.swift) can replace FormWindow
in the test framework to verify the example with the same compiled engine.

The shared [Apple application host](pcc_gui/native/apple/AppleApplication.swift)
owns the main window, edit menu and shutdown. Closing the last Mac window,
Command-W and Command-Q return to the Python entry for cleanup. A failed save
can veto the request. Entering the background on iOS saves state and keeps
the session available for foreground use.

Pass `multiple=True` to `present(setup)` for independent Mac windows.
Command-N runs the factory again with a new session. Command-W addresses
the key window. Command-Q closes all windows and cleans up each surface
once. Set `keep_alive=True` to keep the application resident after the last
window closes. The Dock icon reopens a fresh window. The v2 entry accepts
these flags separately from the original single-window ABI.

### Python application scenes

[Reading Room](examples/kernel_surfaces/reading_room.py) uses the
[application API](pcc_gui/pcc_gui_application.py) and the bundled Apple
host. Use `tools/package_apple.py --entry examples/kernel_surfaces/reading_room.py`
with the target, output and matching runtime above. A minimal app is:

```python
from pcc_gui_application import Application, Command, Scene
from pcc_gui_apple import present
from pcc_gui_form import field, heading

def setup(window):
    title = window.session.signal("Book notes")
    def edit(text):
        title.value = text
    return lambda: [heading("title", title.value), field("draft", title.value, edit, "Title")]

app = Application(Scene(setup, "Notes", identifier="notes"), multiple=True)
app.command(Command("focus", "Edit title", lambda w: w.focus("draft"), "cmd+f", toolbar=True))
app.run(present)
```

Each window owns one session. A local command shadows the application
binding with the same id or shortcut. Both the host and the Python handler
check whether a command is enabled. Set `context=True` to include a command
in the contextual menu. On macOS the scene identifier opts into window
frame restoration. A window's `on_save` can veto a Mac close. On iOS
backgrounding triggers a save without closing the session.

Press Command-Shift-P or use the search button to find commands by title,
menu, shortcut and keywords. Arrow keys skip disabled actions. Escape clears
the query first and dismisses an empty search. The previous text field
regains focus. On Mac, Reading Room registers an additional scene for
notes. Press Command-J twice to focus the same notes window. The app's
`named` registry maps stable scene ids to live windows. A close request
uses that instance's surface handle, so a delayed request cannot close a
new window with the same name. `app.focused` follows the Mac key window.

Command-I opens Shelf details. With `window.open_panel("details")`, each
document owns one instance. A panel can inspect `window.parent` and veto
the parent's close via `on_save`. The host releases children first.
Set `app.on_quit_request` before launch to veto a Mac quit by returning
`False`. Both `window.quit()` and Command-Q follow this path.

Use `collection` with stable ids and a list, tree, table or leading sidebar.
Provide a field label for assistive technology. A scene accepts a system,
light or dark theme and a base font size. File selection and text drops
accept UTF-8 text up to 1 MiB. A cancelled request delivers `None`.
The serialized scene and each mount batch must also fit within 1 MiB.

Application controls support `enabled` and `.accessibility(label, hint, value)`.
Choose at most one `autofocus=True` field. A field's `on_submit(text)`
receives committed text on Return. Call `window.announce(message)` for an
important state change. A file drop sends metadata to `window.on_files` or
the target's `.drop_files(handler)`. Reading Room adds file names to the
shelf without reading the files. See the [framework comparison and manual
checks](docs/app-framework.md) for coverage and limitations.

`window.spawn(work, done, failed)` gives a worker a cancellation event.
Capture the input before submitting it. Only the completion callbacks may
change the UI. Close signals cancellation and discards late results. A
worker must cooperate to stop. Use `window.after(milliseconds, callback)`
for a one-shot main-thread delivery and `window.cancel(token)` to discard it.
The application entry uses the v3 host ABI. Existing v1 and v2 forms keep
their original packets.

### Multiple documents in one window

[Quick Notes](examples/kernel_surfaces/tabbed_notes.py) keeps one draft per
document on macOS and iOS. Package it with
`--entry examples/kernel_surfaces/tabbed_notes.py`. On Mac, Command-T opens
a new tab, Command-Shift-[ and Command-Shift-] cycle through enabled tabs,
and Command-Shift-W closes the current tab. Command-W closes the window.

Create a [TabGroup](pcc_gui/pcc_gui_tabs.py) once in the scene factory.
Render `tabs("documents", "Open notes", group)` and the document selected
by `group.selected`. Use stable ids for tabs, data and editor keys.
Closing a background tab preserves selection. Closing the foreground tab
selects an enabled neighbor to its right, then its left. With no enabled
tabs the selection is `None`. A `can_close(key)` callback can veto a close.
Use `on_close(key)` for per-document cleanup and the window lifecycle for
the whole session. Quick Notes stores drafts in memory.

Drag a title onto another tab to reorder. On Mac the tab menu also moves
a page. Quick Notes can open a new window by dragging to its window icon
or releasing outside the window. The source closes only after the new
scene opens. See [document workspaces](skills/pcc-app/references/workspaces.md)
for the handoff contract, the shared split view and URL registration.

### Android form consumer

[PccFormView](pcc_gui/native/android/PccFormView.java) renders the adaptive
form roles with Android controls. Pass the engine's surface handle and an
`Engine` callback on the UI thread. The caller supplies the engine and
must call `close()` at teardown. The host retains keyed controls and avoids
resetting the selection of an editor when an update echoes the same text.
The [JVM test](tests/test_android_form.py) exercises the shared byte format
without Android. An Android runtime, JNI binding, installable app and
device interaction still need verification.

```sh
javac -proc:none -cp "$ANDROID_JAR" -d build/android pcc_gui/native/android/*.java
```

## Document window host

Applications can also supply a renderer executable that writes live document
frames and consumes generation-tagged input over standard streams.
`tools/package_document_app.py --resources DIR --config CONFIG --out NEW_APP`
selects the desktop packaging provider. The Darwin provider compiles the
AppKit bridge and window host, bundles resources and signs the result. The
application specifies its title, controls and renderer. A CPython child can
drive this interface using ordinary Python packages.

Set `layout` and `events` to true in the configuration for live input.
A renderer can synchronously measure its last document before yielding
the input pipe. For a one-shot AppKit test, add `--once --exercise-events
STEPS.json --receipt RESULT`. Use `--background-exercise` to leave the
current application in front. The exercise creates a real window that
ignores external mouse input. Each scripted action must produce the
expected target and event kind. Insertions must also match the requested
UTF-16 text. A test requesting a particular display scale fails if the
window changes its backing scale or viewport during the run.

A frame can report a collapsed selection with an optional field such as
`"caret": {"host": 1, "node": 2, "offset": 3, "active": true}`. The host
must be a connected editable element. The offset counts UTF-16 units in
a Text node and children at an element boundary. Omit the field for a range
or no selection. Use the document's activation state for `active`. The
inactive window keeps the position and hides the indicator. On macOS 14+
AppKit manages blinking. The insertion indicator and the input method use
the same measured coordinates. See the
[document fixture](tests/fixtures/document_presentation.m) for examples.

A `wait` step checks the painted text and optionally an ancestor attribute
and value. A `wait-element` step checks for an attribute and value on a
visible box, including a disabled control. Neither step dispatches a click.
The events receipt records the first input handoff, its frame generation
and the time each step completed, in seconds from renderer launch. See
[the window exercise](tests/test_document_events.py) for a complete example.

Pass `--observe-layout` with `--once` and `--receipt` to write a companion
`.layout.json` for each measured document. It lists principal boxes by
node index, actual Core Text font names, backing scale and resolved color,
opacity and corner metrics. The report omits text. The regular frame
receipt and capture can contain the document itself. Use isolated test data.
A background exercise can request a physical display with `--display-scale 1`
or `--display-scale 2`. Check the recorded scale when comparing a capture.
Moving a live document between displays recomputes its line and border
geometry. A positive border narrower than a device pixel occupies one
device pixel. Larger widths round down to whole device pixels.

An outer SVG accepts CSS `scale()`, `scaleX()` and `scaleY()` transforms.
For example, a centered `scaleX(-1)` reflects a local symbol without changing
the layout of neighboring elements. The layout report exposes the scale
matrix in `svgTransform`. An empty matrix on an SVG signals an unsupported
transform. Uniform viewBox scaling preserves numeric non-scaling stroke
widths. Nested transform attributes and non-uniform zoom require separate
stroke handling.

Linux business logic can exercise the same renderer protocol without a window.
A native Linux document window still needs a platform provider and real
display/input qualification. The `pcc_gui` Python package itself uses PCC
compiler intrinsics; its native bridge also exposes a callable C ABI.

## Layout

- `pcc_gui/` – the framework package (17 modules: `pcc_gui_kit`,
  `pcc_gui_layout`, `pcc_gui_style`, `pcc_gui_theme_anim`, `pcc_gui_cg`,
  `pcc_gui_window`, `pcc_gui_app`, ...). `import pcc_gui` imports all of them.
  Applications call the framework through its C ABI (`pcc_kit_*`,
  `pcc_gui_*`) declared with `pcc.extern`.
- `examples/closure_probe/probe.py` – the smallest complete program.
- `examples/mac_diff_app/` – a Beyond-Compare-style diff viewer (Metal render
  bridge, declarative and headless variants).
- `../harness/` – the agent harness application: GUI front end plus its
  runtime modules and tests.
- `tests/` – framework unit tests and pcc1 canaries.
- `docs/gui-declarative-absorption.md` – design note.

## Setup

Use the shared, verified **`~/.local/bin/pcc1`** through PATH, also used by
`pcc-gateway`. Versioned installations live under
`~/.local/share/pcc/toolchains/`; validate a candidate before atomically
switching the entry, and retain the previous version for rollback. Core
`build/bootstrap/` outputs are development artifacts, not the shared compiler.
See [the core installation contract](https://github.com/allstoalls/pcc#one-installed-compiler-for-multiple-projects).
The initial shared installation is the v84 Stage1/Stage2 baseline with an
installed execution canary. The newer 0.1.8 candidate remains under qualification;
new application features may require it.

Install [uv](https://docs.astral.sh/uv/) and keep the compiler checkout next to
this one, as in `pcc-gateway`:

```bash
# from this checkout, if the compiler is not already present
git clone https://github.com/allstoalls/pcc ../pcc
```

Run all commands below from the `pcc-gui` checkout root:

```bash
uv sync --locked
command -v pcc1  # normally ~/.local/bin/pcc1, installed by the core checkout
export PCC_PACKAGE_SITE="$PWD"
pcc1 examples/closure_probe/probe.py -o examples/closure_probe/probe
./examples/closure_probe/probe
```

uv installs the pinned development Python and dependencies, including the
editable `../pcc` development tools. The native compiler has a separate stable
installation at `~/.local/bin/pcc1`; keep `~/.local/bin` on PATH. `uv sync` does
not build or install that executable. Applications compile through `pcc1` and
do not link libpython.
Native windows require macOS on Apple silicon and Xcode command line tools.

## Install the framework package

Once the shared compiler is installed, use its package installer, the same
entry used by pcc-gateway and NumPy:

```bash
pcc1 env info --json
pcc1 -m pip install /path/to/pcc-gui
```

Without `VIRTUAL_ENV`, packages go to
`~/.local/share/pcc/environments/<compatibility-tag>/site-packages`. With an
active virtual environment, all packages use that environment's pcc overlay.
Use the same environment when installing and compiling; `env info` reports
its actual site. The `PCC_PACKAGE_SITE` export in development examples is an
explicit checkout override. It is not needed for a successfully installed
package in the selected environment. Source-install and native GUI execution
have separate 0.1.8 qualification gates.
The next qualified compiler defaults to Python 3.15 and records it as
compatibility metadata. Native package paths use pcc's ABI and platform rather
than the Python version. Existing `py311` sites remain untouched; use the same
install command to populate the selected compiler's new default environment.

For the clone-to-compiler installation command, see the
[core README](https://github.com/allstoalls/pcc#first-native-installation-after-cloning-macos-arm64).

## Use it

Import the framework to include its implementation in your application:

```python
# app.py
from pcc.extern import c_int32, c_int64, extern

import pcc_gui  # pcc1 compiles the framework into this program

_kit_init = extern("pcc_kit_init", (c_int64,), c_int32)
_kit_create = extern("pcc_kit_create", (c_int64,), c_int64)
_live_nodes = extern("pcc_kit_live_nodes", (), c_int64)

_kit_init(64)
root = _kit_create(-1)
print("nodes", _live_nodes())
```

```bash
pcc1 app.py -o app
./app
```

`pcc1` defaults to the self backend, libpython off and IR lowering on, so
ordinary commands do not repeat those options. Builds resolve `pcc1` through
PATH; set `PCC1=/absolute/path/to/pcc1` for an explicit build-script/test override.
This repository does not bootstrap a compiler or search core build directories.

The `PCC_PACKAGE_SITE` export above makes the framework available even to
example sources in subdirectories. Set it once per shell; it accepts a
colon-separated list when adding multiple packages.

## Examples

```bash
# headless diff viewer
pcc1 examples/mac_diff_app/declarative_headless.py -o examples/mac_diff_app/declarative_headless
./examples/mac_diff_app/declarative_headless examples/mac_diff_app/samples/left.txt examples/mac_diff_app/samples/right.txt

# windowed diff viewer; generates and builds the Metal bridge too
uv run examples/mac_diff_app/build.sh
./examples/mac_diff_app/mac_diff_app examples/mac_diff_app/samples/left.txt examples/mac_diff_app/samples/right.txt
```

Set `PCC1=/absolute/path/to/candidate/pcc1` only to test an isolated compiler
candidate. The Metal bridge is maintained under `pcc_gui/native/` and
compiled with the Xcode toolchain; this GUI build is not a no-clang or zero-libc claim.
The standalone [Harness repository](https://github.com/allstoalls/harness) lives at
`../harness` and owns its application code, generated baseline and migration
status. Set `PCC_HARNESS_ROOT` for another checkout location. Harness-specific
integration modules skip when the default adjacent checkout is absent; an
explicit invalid override fails. The handwritten agent, welcome renderer
and interactive workspace have separate entry points and test coverage.

## Tests

Tests run directly from this checkout. Native archive fixtures require
`PCC_RUNTIME_ARCHIVE` to name an explicitly staged `libpy_runtime_pcc_py.a`
whose provenance matches the adjacent core checkout. Verification stays owned
by core; archive fixtures never build missing archives, and compiler lookup
never bootstraps core.
Hardware integration tests are excluded by default and can be selected
explicitly with `-m integration`.

The following selection needs neither a native compiler nor a runtime archive;
it exercises host-Python Harness behavior and declarative contract checks only:

```bash
gtimeout 120s env -u LC_ALL uv run pytest ../harness/tests tests/test_gui_declarative_design.py tests/test_gui_test_infrastructure.py -x -n0 -vv --tb=short
```

For native checks, stage and qualify the compiler and archive in the core
checkout first, then select their exact paths:

```bash
export PCC1=/absolute/path/to/qualified/pcc1
export PCC_RUNTIME_ARCHIVE=/absolute/path/to/qualified/libpy_runtime_pcc_py.a
gtimeout 900s env -u LC_ALL uv run pytest -vv -x
gtimeout 120s env -u LC_ALL uv run pytest -q -x tests/test_pcc_gui_kit.py
gtimeout 900s env -u LC_ALL uv run pytest -vv -x ../harness/tests
gtimeout 180s env -u LC_ALL uv run pytest -vv -x -m integration tests/test_pcc_gui_kit_darwin.py
```

`tests/test_pcc_gui_current_pcc1.py` checks the installed self-hosted compiler.
A missing compiler produces an installation error; it never starts a core build.
The older `PCC_CURRENT_PCC1` test override is also accepted.
Open migration work and remaining acceptance gates are tracked in
[GitHub issues](https://github.com/allstoalls/pcc-gui/issues).

## Provenance

Extracted from `allstoalls/pcc` at commit `2574f585` (2026-09-06). The core no
longer ships these modules in its runtime archive; the framework modules carry
the `__pcc_runtime_port__ = True` directive because they build objects out of
raw memory exactly like the runtime ports they came from.

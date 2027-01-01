---
name: pcc-app
description: "Build, run and debug native Python apps with PCC and pcc-gui. Use when creating a Mac or iOS application, adding document tabs, panels or file drops, working on pcc_gui_form, Application, Scene, Window or AppSession, or packaging a Python UI with package_apple.py. For compiler internals and ordinary Python CLI programs, use the owning project's guidance."
---

# PCC App

Start with the interaction the user needs. Describe one input, its visible
result and what should survive switching windows, closing and reopening.
Keep existing project structure and platform choices.

## PCC-owned macOS applications

For a Mac application that must run entirely in PCC, start with
`examples/native_controls/editor.py` and `pcc_gui/pcc_gui_appkit.py`.
Use `Window` on the main thread. Dispatch actions after the native event
returns and release the window in `finally`. Give editable documents
distinct editors and use both light and dark colors for the text, caret
and background. Prefer a native icon with a grouped title for commands.
Keep workspace state and application logic in PCC. Verify a real click,
keyboard input, undo, stop and close. Inspect the signed app for unexpected
frameworks and linked runtimes. Apple scene packaging uses a separate host.

## Locate the project

Resolve this directory from the installed SKILL.md. The checkout of
[pcc-gui](https://github.com/allstoalls/pcc-gui) supplies the framework,
the Apple packager and examples. The skill contains a project template.
Keep the two paths separate. Set `PCC_GUI_ROOT` to the checkout and
`SKILL` to this skill's directory for the commands below.

For an existing app, find its entry, scene and tests before changing it.
For a new app, run the bundled [generator](scripts/new_app.py) in the
user's project directory. Pick a new path. It refuses to replace a project.

```sh
python3 "$SKILL/scripts/new_app.py" ./MyTasks --title "My tasks"
python3 ./MyTasks/check.py --gui-root "$PCC_GUI_ROOT"
```

The generated app is a working task list. Adapt its data model, actions
and tests to the requested workflow. Remove unrelated example content.
Keep the Python entry importable by PCC and the scene testable without
loading any native ABI module in the host interpreter.

## Implement

- Read the [API guide](references/api.md) for signals, controls, commands,
  file services, cancellation and lifetime. Check the target checkout's
  signatures before using features that may have shipped later.
- Put state under the owning window. Derive controls from signals and use
  stable domain ids for rows. Apply edits in handlers, keeping render pure.
- Use a TabGroup for multiple documents in one window. Key each editor
  and draft by document id. For dragging, detachable windows, saved splits
  and file or URL launches, see [document workspaces](references/workspaces.md).
  Exercise cancellation, a stale handoff and closing a background tab.
- Provide one command per intention, reuse it across shortcuts and menus,
  and verify enabled state and keyboard focus after each transition.
- Use field submission for committed text. Give disabled controls, file
  targets and child panels explicit behavior. Exercise close and cancellation
  while another window stays open.
- Match the requested platforms. The current native scene entry targets
  Apple hosts. Android has a separate form receiver.
- Treat missing compiler, library or native support as a failure at its
  owner. Preserve the original example and capture a small reproducer.

## Run and verify

Follow [building and testing](references/build.md) for a matching PCC
runtime, macOS app, iOS Simulator app or a provisioned device. A local
scene test exercises Python behavior. It cannot verify a native window.
Exercise the primary action, an empty/error state, a second window where
supported, and close/quit. Record the compiler, runtime, platform,
observed result and remaining limitations. Give the user the entry file,
test command and an app path when built.

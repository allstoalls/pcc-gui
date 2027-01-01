# Document workspaces

## Python scenes

Import `Tab` and `TabGroup` from `pcc_gui_tabs`. Create one group for the
window session, then render it with `tabs` from `pcc_gui_form`. Bind drafts
by id. Dragging or using Move left/right calls `group.move(key, target)`.
Reordering preserves the active id. Closing and moving are separate actions.

For a detachable Mac tab, register a scene with a unique identifier before
launch. Set `group.on_detach` to a callback that receives the document id.
Call `window.open_document(scene_id, payload, done)` with a string. The
receiving setup reads `window.document`. Every request creates a fresh
instance. Keep the handoff within 256 KiB including JSON escaping.

On success the completion receives a non-null value. Check the original
document identity and revision before closing its tab. A cancelled or
failed open leaves the source intact. See
[Quick Notes](https://github.com/allstoalls/pcc-gui/blob/main/examples/kernel_surfaces/tabbed_notes.py).

## Custom Apple hosts

The packager includes `DocumentWorkspace.swift` alongside `AppleApplication.swift`.
Use `DocumentStrip` and `DocumentLayout` for ordered ids and per-pane selection.
Give each independent workspace one drag scope. Use distinct strip keys.
`DocumentSplit` binds the divider fraction. Persist layout separately from
file contents. Validate restored ids with `restore(available:)`. Render the
active document alone at compact width without flattening the saved layout.
These Swift components are for custom hosts. Python scenes use the tab API.

Keep one native editor and undo manager per open document. Do not overwrite
marked text on an echoed update. Preserve the editor when a page moves. Save
all dirty documents on close and block replacement on a file conflict.

## Project folders

Give New, Open File, Open Folder and Import Copy distinct commands. Opening
an original keeps its path for saving. A copy gets a new identity. Explain
both destinations in the picker or menu. For a project, return the root
listing first. Read each child directory on expansion away from the UI
thread. Associate results with the current root and request. Discard a
late listing after a project switch.

For definition navigation, use the active buffer and resolve relevant
imports before requesting a project-wide index. Reveal only the path to
the destination and preserve the previous location for Back. Include a
large directory, an empty project and an unsaved import in the checks.

## Script execution

Record which executable and runtime actually ran the script. A native
compiled import and a module loaded from a console can exercise different
paths. Check the selected package version and origin in each. Reduce a
crash to ordinary Python and add the reproducer to the owning runtime
before rerunning the application. Keep preview transport checks separate
from tests that execute the actual library. Never silently switch engines.

## System launches

Set `window.on_open_url` during setup. The handler receives one absolute
URL string per event. Register a custom scheme with `--url-scheme mynotes`
or a document UTI with `--document-type public.python-script` when packaging.
The flags are repeatable. Validate scheme, operation, path, access and size.
Resolve ids against the selected workspace. An incoming URL grants no
permission to execute its contents. Keep Run an explicit action.

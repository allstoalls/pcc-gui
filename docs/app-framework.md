# Native application coverage

The Python Application API uses the shared Apple window host. Each surface
owns a session. Tab and editor identities survive changes in presentation.

| Service | Behavior |
| --- | --- |
| Windows | Independent windows, shared named scenes, owned panels, key window commands, restored frames, close veto, quit and reopen on macOS. |
| Tabs | The Python group handles stable selection, keyboard navigation, disabled pages, reordering and veto. [Quick Notes](../examples/kernel_surfaces/tabbed_notes.py) uses a new document scene for a detached draft. |
| Workspace | The Apple host supplies DocumentStrip, DocumentLayout and a resizable DocumentSplit. Studio uses the same strip for both panes. The phone can show one active page while retaining the saved split. |
| Text | Initial field focus, traversal on Mac, picker restoration, disabled event rejection, marked text and committed Return events. |
| Drops | File URL providers deliver ordered metadata. A target highlights on entry. Text uses a separate handler. |
| Host coverage | Mac and iOS share application metadata. Android has a separate form receiver. Desktop windows require macOS. |

## Documents and links

Set `window.on_open_url` in setup. Package with `--document-type public.python-script`
or `--url-scheme mynotes` to opt in. The callback receives an absolute URL
string on the UI thread. Check the scheme, host, allowed operations and
document ownership before acting. A system open event never runs a script
by itself. A file URL does not provide persistent read access.

Call `group.move(key, target)` to move to the target index. The selected id
stays the same. Set `group.on_detach` on Mac for a new window destination.
`window.open_document(scene_id, payload, done)` constructs a fresh scene
with `window.document` set to the payload. The JSON handoff has a 256 KiB
limit. Use a document id for large files. Only close the source after
`done` receives a non-null result and the source still matches the handoff.
Dropping on the new-window button or releasing outside the Mac window
requests detachment. An aborted gesture never moves a document.

The Apple layout model stores pane membership, active ids, axis and split
fraction. Decode into a temporary layout, call `restore(available:)` with
the current file ids, then publish once. Keep document buffers outside
the layout. Save a versioned layout after changes and at shutdown.

## Drop contract

Set `window.on_files` or call `control.drop_files(receive)`. The callback
receives `event.files` in source order. Entries contain `uri`, `name` and
`mime_type` inferred from the extension when available. The payload includes
`x` and `y` in target coordinates and Mac modifier keys in `modifiers`.
The optional `window.on_file_drag(key, phase)` receives `enter` and `leave`
with a control key or `None` for the window. Leaving can also follow a drop.

A batch contains 1–128 local file URLs and fits in the 1 MiB event limit.
An invalid file provider discards the batch. A new drop supersedes a pending
one on that surface. A retired surface discards late delivery. Treat names
and MIME types as untrusted hints. This API grants no persistent permission
to open the items. Use the text importer to read a user-selected document.

## Evidence and hands-on acceptance

Run [Reading Room](../examples/kernel_surfaces/reading_room.py) using the
[Apple packaging instructions](../README.md). Supply the compiled Mac
engine through `PCC_READING_ROOM_ENGINE` to run the native provider check in
`tests/test_mount_batch_apple.py` with `-m integration`. It feeds real
`NSItemProvider` objects through a test host and the compiled callback.
The AppKit fixture exercises marked text, key view order and panel lifetime.

Record the OS, input source, application revision, action and observed
result for each of these separate end-to-end checks.

1. Use the system Pinyin input source in Book title. Type, change a
   candidate, cancel and compose again. Commit one candidate. The title
   should appear once in the field. A subsequent Return adds it once.
2. With VoiceOver active, navigate the sidebar and detail. Listen for
   selection, the goal and count, the field hint and disabled Add button.
   Submit a title and listen for one confirmation. Verify focus after
   dismissing the command picker. Reading an accessibility tree only
   confirms the exposed attributes.
3. Drag two local files with spaces and non-ASCII characters from Finder.
   Exit the target and cancel once, then drop on the status row. Verify
   order and one update. Drag text from another app to the window. Check
   rejection of remote file URLs and close during a pending transfer.
   Repeat with supported sources on iOS and record device coverage separately.

# Native application coverage

This comparison covers the Python Application API and its Apple hosts.
The reference is Native Shell at
[ec562ba](https://github.com/longbridge/nsh/tree/ec562ba5a1e111d1837cd09b11517cc2f3e42f43).
The implementations and wire formats are independent.

| Area and reference | PCC behavior | Remaining work |
| --- | --- | --- |
| [Tabs](https://github.com/longbridge/nsh/blob/ec562ba5a1e111d1837cd09b11517cc2f3e42f43/website/elements/tabs.md) and [docking](https://github.com/longbridge/nsh/blob/ec562ba5a1e111d1837cd09b11517cc2f3e42f43/crates/nsh-base/src/dock/tab_group.rs) | One session-owned tab group per strip, keyboard navigation, selected and disabled states, close veto and adjacent selection. [Quick Notes](../examples/kernel_surfaces/tabbed_notes.py) preserves independent drafts by id. | Reorder by dragging, detach a document, split and dock groups, restore editor selection and scroll per document. |
| [Windows](https://github.com/longbridge/nsh/blob/ec562ba5a1e111d1837cd09b11517cc2f3e42f43/docs/dev/window-model.md) | On Mac, independent windows, shared named scenes, owned panels, key window commands, frame slots, close veto, quit and reopen. | Check display changes during restore. Expose document-open events and deep links to Python scenes. |
| [Focus](https://github.com/longbridge/nsh/blob/ec562ba5a1e111d1837cd09b11517cc2f3e42f43/crates/nsh-core/src/core/tests/focus.rs) | Initial field focus, forward and reverse field traversal on Mac, command picker restoration, disabled event rejection and marked-text protection. | General focus scopes for nested custom controls, modal focus return and live screen-reader checks. |
| [File drops](https://github.com/longbridge/nsh/blob/ec562ba5a1e111d1837cd09b11517cc2f3e42f43/docs/dev/file-drop.md) | Native file URL providers, ordered batches, target highlighting, enter/leave and a single delivery. Text has a separate handler. | Promised files, movement during hover, drag-out of files and sandboxed access to contents. |
| Host coverage | Mac and iOS use application metadata. Android has a separate form receiver. | Qualify features on each platform before relying on them. Desktop window commands require macOS. |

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

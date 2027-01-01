# Interaction review

Select scenarios that match the application. Use the actual control labels,
representative content and the intended input methods.

| Flow | What to verify |
| --- | --- |
| Docking | Reorder in both directions. Cancel a drag. Move an edited tab to a split, resize, detach on Mac and dock it again. Preserve selection, scroll and undo in each editor. Verify undo against saved content. |
| Layout | Reopen after removing one file. Keep the remaining ids unique. A compact view must retain the saved split. Check divider keyboard adjustments and console placement. |
| Opening | Open a local document at cold launch and with a window already active. Reject a malformed link. Never run external code on open. |
| Project | Open a folder with deep children. Verify the root appears before expansion. Change projects during a directory read. Keep the toolbar and empty state aligned. Edit an imported copy and verify the original is unchanged. |
| Command scope | Toggle the sidebar from View. Inspect generated output in the active editor, switch tabs, then return to the original source and selection. Check the other editor throughout. |
| Tabs | Edit two drafts, switch by keyboard and return. Skip disabled tabs. Close a background tab, veto the current close, close the last page and create a new one. Verify selection and overflow on a phone. |
| First launch | The primary action and menu commands work before the first edit. Check an empty project and one with saved content. |
| Compact phone | Test narrow portrait, long translated labels, larger text and the keyboard. The main action and back navigation remain reachable. |
| Wide window | Resize and move the divider. Keep the selection visible. Open a second window, switch focus and invoke a shortcut. Only the intended window changes. |
| Text | Use the system Pinyin input method. Change a candidate, cancel once, then commit. The candidate keystroke must not submit the form. Press Return separately and check one submission. |
| File drop | Drag two files from Finder and text from another app. Verify order, target, hover exit and cancellation. Check unsupported items and closing a window during delivery. |
| Panel | Open the same panel twice in one document and once in another. Veto a close, allow it, then verify only the first document and its panel retired. |
| Command | Check menu, shortcut and toolbar entry points. Disabled commands stay disabled. Dialog cancellation returns to the previous focus. |
| File | Import a UTF-8 document. Cancel once. Export to a fresh file and read it back. A failed save preserves the draft. |
| Background work | Start, cancel, start again and close while busy. A late result cannot modify another request or a reopened window. |
| Accessibility | Check keyboard order in both directions and visible focus. With VoiceOver, listen for headings, labels, hints, progress, disabled and selected states, and one announcement per action. Record speech separately from accessibility tree inspection. |
| Termination | Close one window and then the last. Check reopen under the chosen policy. Quit while an operation is active and verify actual process termination. |

A useful finding includes the input sequence, the expected state, what
actually appeared and a reproduction on a named platform. Keep screenshots
free of private workspace data. Identify whether evidence came from a model
test, a real window, an emulator or a physical device.

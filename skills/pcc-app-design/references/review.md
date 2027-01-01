# Interaction review

Select scenarios that match the application. Use the actual control labels,
representative content and the intended input methods.

| Flow | What to verify |
| --- | --- |
| First launch | The primary action and menu commands work before the first edit. Check an empty project and one with saved content. |
| Compact phone | Test narrow portrait, long translated labels, larger text and the keyboard. The main action and back navigation remain reachable. |
| Wide window | Resize and move the divider. Keep the selection visible. Open a second window, switch focus and invoke a shortcut. Only the intended window changes. |
| Text | Type, compose Chinese text, delete, select, paste emoji and undo. Composition must not be overwritten by an echoed render. |
| Command | Check menu, shortcut and toolbar entry points. Disabled commands stay disabled. Dialog cancellation returns to the previous focus. |
| File | Import a UTF-8 document. Cancel once. Export to a fresh file and read it back. A failed save preserves the draft. |
| Background work | Start, cancel, start again and close while busy. A late result cannot modify another request or a reopened window. |
| Accessibility | Check keyboard order in both directions, visible focus, headings, labels, progress and selected states. Review screen-reader announcements separately. |
| Termination | Close one window and then the last. Check reopen under the chosen policy. Quit while an operation is active and verify actual process termination. |

A useful finding includes the input sequence, the expected state, what
actually appeared and a reproduction on a named platform. Keep screenshots
free of private workspace data. Identify whether evidence came from a model
test, a real window, an emulator or a physical device.

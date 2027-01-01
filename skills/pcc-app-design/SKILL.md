---
name: pcc-app-design
description: "Design and review native PCC and pcc-gui applications for macOS and iOS. Use for interaction design, adaptive layouts, command discovery, keyboard and focus behavior, accessibility, and diagnosing UI issues from a screenshot or an app. For implementation and packaging, also use pcc-app when installed."
---

# PCC App Design

Start with a real task and a realistic document or dataset. Identify what
the user should see first, what they can do next and where the result
will appear. Preserve the product's established language and visual style.

## Choose the experience

- For an app that runs programs, lead with results and useful actions.
  Keep the editor and console reachable. Show running, stopped, error and
  stale-result states in the same workspace.
- For a collection, make selection drive the detail pane. Preserve identity
  across filtering, sorting and insertions. After deletion, select a
  surviving neighbor or show an actionable empty state.
- For an editor, preserve the insertion point, selection, scroll and undo
  history. If saving fails, keep the document open and the user's draft intact.
- For document tabs, show the selected page with more than color. Give
  each close button a document-specific name. Preserve background drafts
  and keep the active tab visible when the strip overflows.
- On desktop, use compact system controls and put the main content directly
  in the workspace. Avoid stacked toolbars with repeated titles or large
  cards around a single editor. Keep touch targets large on phones.
- Let a compact window show the active page without discarding pane layout.
  Show which file Run targets. Offer keyboard and menu alternatives to drag.
- For a model client, show the active provider and where data will go.
  Offer an explicit history choice before switching from local to remote.

## Map design to native behavior

On Mac, use the existing menu and key window. Allow resize, keyboard
navigation, cancellation and predictable close/quit behavior. On a compact
phone, keep one primary pane visible. Keep a clear path back to its list.
Show the selected item and preserve the draft when the keyboard appears.
Use progressive disclosure for secondary actions.

Keep document-specific panels attached to their window. Reuse a global
window for shared tools. Mark valid file targets on hover and provide a
keyboard alternative. Match disabled actions across commands and controls.

Use the application View menu for window and pane visibility. Place
source, preview and generated output controls in the editor they affect.
Switching a document view should leave the rest of the window in place.
When a navigator's add button offers several ways to start, show a menu
with clear labels for creation, opening an original and importing a copy.

Prefer native controls, semantic colors, readable type and platform focus
indicators. Use the user's supplied assets where appropriate. Give icon
actions accessible names. Where the current PCC primitive is insufficient,
identify its owner and illustrate the missing interaction.

## Review

Run the [interaction checklist](references/review.md) for the affected
flows. Start from a fresh launch. Compare the same data on compact and
wide screens. Record actual and expected behavior, where the defect
belongs, and one reproducible acceptance case. Separate a proposed design
from a screenshot, a live interaction and assistive-technology results.

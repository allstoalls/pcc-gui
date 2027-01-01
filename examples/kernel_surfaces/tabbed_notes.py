"""An in-memory notebook with independent tabs in each window."""

import sys

from pcc_gui_application import Application, Command, Scene
from pcc_gui_apple import present
from pcc_gui_form import button, caption, field, heading, label, tabs
from pcc_gui_tabs import Tab, TabGroup


def setup(window):
    session = window.session
    drafts = {"ideas": session.signal("Take the coast road"), "reading": session.signal("Invisible Cities")}
    serial = session.signal(0)

    def discard(key):
        del drafts[key]

    group = TabGroup(session, [Tab("ideas", "Ideas"), Tab("reading", "Reading")], on_close=discard)

    def detach(key):
        draft = drafts[key]
        snapshot = draft.value

        def opened(result):
            if result is not None and drafts.get(key) is draft and draft.value == snapshot:
                group.close(key)

        window.open_document("note", snapshot, opened)

    if sys.platform == "darwin":
        group.on_detach = detach

    def new_note():
        serial.value += 1
        key = "note-" + str(serial.value)
        drafts[key] = session.signal("")
        group.open(Tab(key, "Note " + str(serial.value)))
        window.focus("draft-" + key)

    window.command(Command("new", "New tab", lambda w: new_note(), "cmd+t", "File", toolbar=True))
    window.command(Command("close", "Close tab", lambda w: group.close(), "cmd+shift+w", "File",
                           enabled=lambda w: group.selected is not None))
    window.command(Command("previous", "Previous tab", lambda w: group.cycle(-1), "cmd+shift+[",
                           "Window", enabled=lambda w: len(group.items) > 1))
    window.command(Command("next", "Next tab", lambda w: group.cycle(), "cmd+shift+]",
                           "Window", enabled=lambda w: len(group.items) > 1))

    def render():
        key = group.selected
        if key is None:
            return [heading("empty", "No open notes"), button("start", "Create a note", new_note)]
        draft = drafts[key]

        def edit(text):
            draft.value = text

        return [
            caption("category", "QUICK NOTES"),
            tabs("documents", "Open notes", group),
            field("draft-" + key, draft.value, edit, "Note text"),
            label("count", str(len(draft.value)) + " characters"),
            label("help", "Notes stay in this window until you close the tab."),
        ]

    return render


def single_note(window):
    draft = window.session.signal(window.document)

    def edit(text):
        draft.value = text

    return lambda: [heading("title", "Note"), field("draft", draft.value, edit, "Note text", autofocus=True)]


def main():
    app = Application(Scene(setup, "Quick Notes", (570, 340), "quick-notes", font_size=14), multiple=True)
    app.register(Scene(single_note, "Note", (480, 340), "note"))
    return app.run(present)


if __name__ == "__main__":
    main()

"""A native reading list with independent windows, commands and local text files."""

import sys

from pcc_gui_application import Application, Command, Scene
from pcc_gui_apple import present
from pcc_gui_form import button, caption, collection, field, heading, label, progress


def setup(window):
    session = window.session
    books = session.signal(["A Room of One’s Own", "Invisible Cities", "The Left Hand of Darkness"])
    current = session.signal(books.value[0])
    draft = session.signal("")
    status = session.signal("Type a title or drop text or files to add their names.")

    def edit(value):
        draft.value = value

    def insert(value):
        if value is not None and value.strip():
            title = value.strip()
            if title not in books.value:
                books.value = books.value + [title]
            current.value = title
            draft.value = ""
            status.value = "Added to your shelf"
            window.announce("Selected " + title)

    def add_files(event):
        titles = list(books.value)
        for item in event.files:
            if item.name not in titles:
                titles.append(item.name)
        count = len(titles) - len(books.value)
        books.value = titles
        current.value = event.files[-1].name
        status.value = "Added " + str(count) + (" file name" if count == 1 else " file names")
        window.announce(status.value)

    def select(key):
        current.value = books.value[int(key)]
        status.value = "Selected from your shelf"

    def reset(value):
        if value == "yes":
            books.value = []
            current.value = ""
            status.value = "Shelf cleared"

    def count_words(active):
        text = current.value

        def count(stop):
            return 0 if stop.is_set() else len(text.split())

        def show_count(total):
            status.value = str(total) + (" word in " if total == 1 else " words in ") + text

        active.spawn(count, show_count)

    window.on_drop = insert
    window.on_files = add_files
    if sys.platform == "darwin":
        window.command(Command("details", "Shelf details", lambda w: w.open_panel("details"),
                               "cmd+i", "Window"))
    window.command(Command("new", "Add title", lambda w: insert(draft.value), "cmd+shift+a", toolbar=True,
                           enabled=lambda w: bool(draft.value.strip())))
    window.command(Command("paste", "Add from clipboard", lambda w: w.paste(insert),
                           "cmd+shift+v", context=True))
    window.command(Command("copy", "Copy title", lambda w: w.copy(current.value), "cmd+shift+c",
                           context=True, enabled=lambda w: bool(current.value)))
    window.command(Command("open", "Import title…", lambda w: w.open_text(insert), "cmd+o", "File"))
    window.command(Command("save", "Export shelf…", lambda w: w.save_text("\n".join(books.value)),
                           "cmd+s", "File"))
    window.command(Command("count", "Count words", count_words, "cmd+k"))
    window.command(Command("clear", "Clear shelf…", lambda w: w.confirm("Clear this shelf?", reset),
                           context=True))

    def render():
        titles = books.value
        rows = [(str(i), 0, [titles[i]]) for i in range(len(titles))]
        return [
            collection("shelf", "Reading list", rows, select, layout="sidebar",
                       selection=str(titles.index(current.value)) if current.value in titles else None),
            caption("category", "ON YOUR SHELF"),
            heading("current", current.value or "Start your reading list"),
            label("size", str(len(titles)) + " titles   ·   Goal of 12"),
            progress("goal", min(100, len(titles) * 100 // 12)).accessibility(
                "Reading goal", value=str(len(titles)) + " of 12 titles"),
            field("title", draft.value, edit, "Book title", autofocus=sys.platform == "darwin",
                  on_submit=insert).accessibility("Book title", "Press Return to add this title."),
            button("add", "Add to shelf", lambda: insert(draft.value), enabled=bool(draft.value.strip())),
            label("status", status.value).drop_files(add_files),
        ]

    return render


def details(window):
    owner = window.parent.title
    return lambda: [
        heading("heading", "Shelf details"),
        label("owner", owner),
        label("import", "Drop files to add their names. Import title reads the text of one file."),
        button("close", "Close details", window.close_window, False),
    ]


def notebook(window):
    note = window.session.signal("")

    def edit(text):
        note.value = text

    def render():
        return [
            heading("heading", "Reading notes"),
            field("note", note.value, edit, "A line to remember"),
            label("length", str(len(note.value)) + " characters"),
            button("close", "Close notes", lambda: window.close_window(), False),
        ]

    return render


def main():
    app = Application(Scene(setup, "Reading Room", (880, 590), "reading-room"), multiple=True,
                      keep_alive=True)
    app.command(Command("find", "Focus title", lambda w: w.focus("title"), "cmd+f", toolbar=True,
                        enabled=lambda w: not w.key))
    if sys.platform == "darwin":
        app.register(Scene(details, "Shelf details", (420, 325), "details"))
        app.register(Scene(notebook, "Reading notes", (455, 365), "notebook"))
        app.command(Command("notes", "Reading notes", lambda w: w.open_scene("notebook"),
                            "cmd+j", toolbar=True, keywords=["journal", "memo"]))
    return app.run(present)


if __name__ == "__main__":
    main()

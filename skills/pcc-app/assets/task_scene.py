"""A small, in-memory task list. Each window owns an independent draft."""

from pcc_gui_application import Application, Command, Scene
from pcc_gui_form import button, caption, collection, field, heading, label, progress

TITLE = "My tasks"


def setup(window):
    draft = window.session.signal("")
    tasks = window.session.signal([])

    def edit(text):
        draft.value = text

    def add(value=None):
        title = (draft.value if value is None else value).strip()
        if title:
            key = "task-" + str(len(tasks.value) + 1)
            tasks.value = tasks.value + [(key, title, False)]
            draft.value = ""
            window.announce("Task added")
        window.focus("draft")

    def toggle(selected):
        tasks.value = [(key, text, not done if key == selected else done)
                       for key, text, done in tasks.value]

    window.command(Command("add", "Add task", lambda w: add(), "cmd+shift+a",
                           enabled=lambda w: bool(draft.value.strip())))

    def render():
        entries = tasks.value
        completed = sum(1 for key, text, done in entries if done)
        controls = [
            caption("section", "TODAY"),
            heading("title", TITLE),
            field("draft", draft.value, edit, "New task", on_submit=add).accessibility(
                "New task", "Press Return to add this task."),
            button("add", "Add task", add, enabled=bool(draft.value.strip())),
        ]
        if entries:
            rows = [(key, 0, [("Done · " if done else "") + text]) for key, text, done in entries]
            controls.append(progress("progress", completed * 100 // len(entries)).accessibility(
                "Tasks completed", value=str(completed) + " of " + str(len(entries))))
            controls.append(collection("tasks", str(completed) + " of " + str(len(entries)) + " done",
                                       rows, toggle))
        else:
            controls.append(label("empty", "Add a task, then select it to mark it done."))
        return controls

    return render


def application():
    app = Application(Scene(setup, TITLE, size=(560, 620)), multiple=True)
    app.command(Command("focus", "New task", lambda w: w.focus("draft"), "cmd+f", toolbar=True))
    return app

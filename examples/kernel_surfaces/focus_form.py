"""A focus counter built entirely from Python form controls."""
from pcc_gui_apple import present
from pcc_gui_form import button, caption, field, heading, label, progress


def setup(session):
    topic = session.signal("Learn Python")
    count = session.signal(0)

    def edit(value):
        topic.value = value

    def advance():
        count.value = min(4, count.value + 1)

    def reset():
        count.value = 0

    def render():
        done = count.value
        return [
            caption("category", "DAILY GOAL"),
            heading("title", "Focus sessions"),
            field("topic", topic.value, edit),
            label("summary", (topic.value or "Untitled") + " · " + str(done) + " of 4"),
            progress("completion", done * 25),
            button("add", "Complete a session" if done < 4 else "Goal reached", advance),
            button("reset", "Start over", reset, False),
        ]

    return render


if __name__ == "__main__":
    present(setup, multiple=True)

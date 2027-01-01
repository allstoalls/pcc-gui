"""PCC AppKit example. The --check mode uses a real button action."""

import sys

from pcc_gui_appkit import Window


def main():
    window = Window("Text editor", 720, 480, (440, 320))
    try:
        window.add_menu("Editor", [("Quit", "quit", "q")])
        window.button("insert", " Insert", "plus")
        window.editor("source", ("FFFFFF", "151922"))
        window.write("source", "print('你好')")

        def layout(width, height):
            window.place("insert", 12, 10, 100, 28)
            window.place("source", 12, 48, width-24, height-60)

        def action(key):
            if key == "quit":
                window.running = False
            if key == "insert":
                window.write("source", window.read("source") + "\nprint(42)")
                if "--check" in sys.argv:
                    window.running = False

        window.show(layout)
        window.focus("source")
        if "--check" in sys.argv:
            window.api.put(window.views["insert"], "performClick:", None)
        while window.step(action, layout, window.update_appearance):
            pass
        if "--check" in sys.argv:
            assert window.read("source") == "print('你好')\nprint(42)"
            print("native controls passed")
    finally:
        window.close()


if __name__ == "__main__":
    main()

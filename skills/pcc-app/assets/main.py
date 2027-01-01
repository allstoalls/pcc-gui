"""Native entry. Build this file with pcc-gui's Apple packager."""

from pcc_gui_apple import present
from task_scene import application


if __name__ == "__main__":
    application().run(present)

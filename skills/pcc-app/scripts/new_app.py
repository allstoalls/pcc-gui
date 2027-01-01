"""Create a new PCC project using only Python's standard library."""

import argparse
from pathlib import Path


def create(project, title):
    if not title.strip():
        raise ValueError("choose a nonempty window title")
    assets = Path(__file__).resolve().parents[1] / "assets"
    files = {name: (assets / name).read_text(encoding="utf-8")
             for name in ("main.py", "task_scene.py", "check.py")}
    files["task_scene.py"] = files["task_scene.py"].replace('"My tasks"', repr(title), 1)
    project.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        with (project / name).open("x", encoding="utf-8") as output:
            output.write(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--title", default="My tasks")
    args = parser.parse_args()
    try:
        create(args.project, args.title)
    except FileExistsError:
        parser.error("the project already exists, choose a new path")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("Created", args.project.resolve())
    print("Run check.py with --gui-root pointing to your pcc-gui checkout.")


if __name__ == "__main__":
    main()

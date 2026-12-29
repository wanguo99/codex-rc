"""Clean only the selected task's private working directory. Devtool owns artifacts."""

from .common import Task, fresh, main


if __name__ == "__main__":
    main(lambda: fresh(Task().build))

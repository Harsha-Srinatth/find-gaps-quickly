"""Finds other programs safely. Use this before starting any program."""

import os
import shutil
from collections.abc import Iterator


def programs_on_path(name: str) -> Iterator[str]:
    """Yield the full path of every program called `name`, in PATH order.

    We look in each PATH folder ourselves. On Windows, the usual search starts in
    the current folder, so a project could put its own claude.exe or git.exe there
    and we would run it. A PATH folder that is not a full path has the same problem.
    """
    for folder in os.get_exec_path():
        if os.path.isabs(folder):
            program = shutil.which(os.path.join(folder, name))
            if program:
                yield program

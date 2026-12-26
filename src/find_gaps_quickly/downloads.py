"""Gets a public project from GitHub. The only file here that uses the network.

Nothing from the project is ever run, and no saved login is ever used.
"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from find_gaps_quickly.programs import find_program

GITHUB = "https://github.com"

# Also half a link with a name or password in it, so that it is never shown as a folder.
_ANY_LINK = re.compile(
    r"://|@github\.com|^(www\.)?github\.com/|^[\w.-]+@[\w.-]+:|^[^\\/]+:[^\\/]*@", re.I
)
_PROJECT = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/"
    r"(?P<owner>[a-z\d][a-z\d-]*)/(?P<name>[\w.-]+?)(?:\.git)?/?(?:[?#].*)?",
    re.I | re.A,
)


class DownloadError(Exception):
    """The project cannot be downloaded. The message is written for the user."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Download:
    folder: Path
    problem: str = ""  # why this is an older version, if it is


def is_link(typed: str) -> bool:
    return _ANY_LINK.search(typed) is not None


def download(link: str) -> Download:
    """Get the newest version of a project, and keep it in the home folder.

    A new version is downloaded next to the old one, and then takes its place. So a
    stopped update never leaves a mix of two versions. A project that somebody edited
    there is never replaced.
    """
    # Never repeat the link in a message, because it can hold a password.
    match = _PROJECT.fullmatch(link)
    if not match or match["name"] in {".", ".."}:
        raise DownloadError(
            "Use the link of a public GitHub project, such as "
            "https://github.com/owner/project"
        )
    owner, name = match["owner"].lower(), match["name"].lower()
    address = f"{GITHUB}/{owner}/{name}"
    folder = Path.home() / ".find-gaps-quickly" / "projects" / owner / name
    if not folder.exists():
        folder.parent.mkdir(parents=True, exist_ok=True)
        _replace(folder, address)
        return Download(folder=folder)
    if not (folder / ".git").is_dir():
        raise DownloadError(f"{folder} is not a complete download. Delete it first.")
    try:
        newest = _git("ls-remote", "--", address, "HEAD").partition("\t")[0]
        if newest != _git_in(folder, "rev-parse", "HEAD").strip():
            _refuse_edited(folder)
            _replace(folder, address)
    except (DownloadError, OSError) as error:
        return Download(folder=folder, problem=str(error))
    return Download(folder=folder)


def _replace(folder: Path, address: str) -> None:
    with TemporaryDirectory(
        prefix=".part-", dir=folder.parent, ignore_cleanup_errors=True
    ) as part:
        new, old = Path(part) / "new", Path(part) / "old"
        _git(
            "clone", "--quiet", "--depth=1", "--no-tags", "--no-recurse-submodules",
            "--", address, str(new),
        )  # fmt: skip
        if folder.exists():
            _refuse_edited(folder)  # again, because a download can take minutes
            folder.rename(old)
        try:
            new.rename(folder)
        except OSError:
            if old.exists():
                old.rename(folder)
            raise


def _refuse_edited(folder: Path) -> None:
    """Look for changed and new files, also ignored ones, and for commits."""
    if _git_in(
        folder, "status", "--porcelain", "--ignored", "--untracked-files=all"
    ) or _git_in(folder, "rev-list", "HEAD", "--branches", "--not", "--remotes"):
        raise DownloadError(
            f"{folder} has files that were changed or added by hand, so it was left "
            "as it is. Move them, delete that folder and try again."
        )


def _git_in(folder: Path, *arguments: str) -> str:
    # Name both folders. Otherwise Git may use a project in a folder above this one.
    return _git(f"--git-dir={folder / '.git'}", f"--work-tree={folder}", *arguments)


def _git(*arguments: str) -> str:
    """Run Git without any settings or logins from this computer.

    They could send a link to another place, or open a private project by accident.
    """
    program = find_program("git")
    if program is None:
        raise DownloadError(
            "Git is not installed. Install it, or download the project yourself and "
            "use its folder."
        )
    settings = {
        "credential.helper": "",
        "core.autocrlf": "false",  # the same line endings as on GitHub
        "core.longpaths": "true",
        "core.hooksPath": os.devnull,  # never run anything after a download
    }
    if sys.platform == "win32":
        settings["http.sslBackend"] = "schannel"  # trust what Windows trusts
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("GIT_") and name.upper() != "SSH_ASKPASS"
    } | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",  # messages in English, because we read one below
    }
    command = [program]
    for name, value in settings.items():
        command += ["-c", f"{name}={value}"]
    # Git also reads logins from a .netrc file in the home folder, so use an empty one.
    with TemporaryDirectory() as empty:
        try:
            result = subprocess.run(
                [*command, *arguments],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="backslashreplace",
                env=environment | {"HOME": empty},
                check=False,
            )
        except OSError as error:
            raise DownloadError(f"Cannot start Git: {error}") from error
    if result.returncode == 0:
        return result.stdout
    said = result.stderr.strip()
    if re.search("could not read Username|repository .*not found", said, re.I):
        raise DownloadError(
            "GitHub has no public project with this link. For a private project, "
            "download it yourself and use its folder."
        )
    raise DownloadError(f"Git could not get the project: {said}")

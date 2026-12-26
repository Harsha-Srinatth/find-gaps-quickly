"""Checks downloads with a small local project. No test here uses the network."""

import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from find_gaps_quickly import downloads
from find_gaps_quickly.downloads import DownloadError, download, is_link

LINK = "https://github.com/Owner/Shop"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: folder)
    return folder


@pytest.fixture
def publish(tmp_path, monkeypatch, write):
    """Save files in a pretend GitHub, as one new version."""
    hub = tmp_path / "hub"
    project = hub / "owner" / "shop"
    monkeypatch.setattr(downloads, "GITHUB", hub.as_uri())

    def git(*arguments):
        settings = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *settings, *arguments], cwd=project, check=True)

    def run_publish(**files):
        if not project.exists():
            project.mkdir(parents=True)
            git("init", "--quiet")
        for name, text in files.items():
            write(project / f"{name}.py", text)
        git("add", ".")
        git("commit", "--quiet", "--allow-empty", "-m", "new version")

    return run_publish


@pytest.mark.parametrize(
    ("typed", "link"),
    [
        (LINK, True),
        ("github.com/owner/shop", True),
        ("git@github.com:owner/shop.git", True),
        ("ssh://git@github.com/owner/shop", True),
        ("C:\\code\\shop", False),
        ("C:/code/shop", False),
        ("../shop", False),
        ("shop", False),
        ("github.common/shop", False),
        ("me:secret@github.com/owner/shop", True),
        ("me:secret@gitlab.com/owner/shop", True),
        ("git clone https://me:secret@github.com/owner/shop", True),
        ("C:\\code\\me@work", False),
        ("/code/me@work/shop", False),
    ],
)
def test_links_and_folders_are_told_apart(typed, link):
    assert is_link(typed) is link


@pytest.mark.parametrize(
    "link",
    [
        LINK,
        "http://www.github.com/owner/shop/",
        "GitHub.com/owner/shop.git",
        f"{LINK}?tab=readme#install",
    ],
)
def test_every_way_to_write_a_link_gives_one_folder(publish, home, link):
    publish(app="x = 1\n")

    found = download(link)

    assert found.folder == home / ".find-gaps-quickly/projects/owner/shop"
    assert (found.folder / "app.py").read_bytes() == b"x = 1\n"
    assert not found.problem
    assert [item.name for item in found.folder.parent.iterdir()] == ["shop"]


@pytest.mark.parametrize(
    "link",
    [
        "https://gitlab.com/owner/shop",
        "https://github.com.bad.example/owner/shop",
        "https://bad.example/github.com/owner/shop",
        "https://me:secret@github.com/owner/shop",
        "me:secret@github.com/owner/shop",
        "git clone https://me:secret@github.com/owner/shop",
        "git@github.com:owner/shop.git",
        "file:///secret/shop",
        "https://github.com/owner",
        "https://github.com/owner/..",
        "https://github.com/owner/shop/tree/other-branch",
        "https://github.com/--upload-pack=secret/shop",
        "https://github.com/owner/shop\nsecret",
    ],
)
def test_other_links_are_refused_before_git_starts(monkeypatch, home, link):
    monkeypatch.setattr(downloads.subprocess, "run", lambda *_, **__: pytest.fail())

    with pytest.raises(DownloadError, match="public GitHub project") as problem:
        download(link)

    assert "secret" not in str(problem.value)
    assert not home.exists()


def test_the_second_time_gets_the_newest_version(publish):
    publish(app="x = 1\n", old="x = 1\n")
    download(LINK)
    publish(app="x = 2\n", new="x = 1\n")

    found = download(LINK)

    assert not found.problem
    assert (found.folder / "app.py").read_text() == "x = 2\n"
    assert (found.folder / "new.py").exists()


def commit(folder):
    settings = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
    command = ["git", *settings, "commit", "--quiet", "-am", "mine"]
    subprocess.run(command, cwd=folder, check=True)


@pytest.mark.parametrize("kind", ["edited", "new", "ignored", "committed"])
def test_work_of_the_user_is_never_replaced(publish, write, tmp_path, kind):
    publish(app="x = 1\n", other="x = 1\n")
    write(tmp_path / "hub/owner/shop/.gitignore", "local.py\n")
    publish()
    folder = download(LINK).folder
    name = {"new": "extra.py", "ignored": "local.py"}.get(kind, "app.py")
    write(folder / name, "mine")
    if kind == "committed":
        commit(folder)
    publish(other="x = 2\n")

    found = download(LINK)

    assert (folder / name).read_text() == "mine"
    assert (folder / "other.py").read_text() == "x = 1\n"
    assert "changed or added by hand" in found.problem


def test_edits_stay_when_there_is_nothing_new(publish, write):
    publish(app="x = 1\n")
    mine = download(LINK).folder / "app.py"
    write(mine, "mine")

    assert not download(LINK).problem
    assert mine.read_text() == "mine"


@pytest.mark.parametrize("fails_at", ["old", "shop"])
def test_an_update_is_complete_or_not_done(publish, monkeypatch, fails_at):
    """On Windows, a folder cannot move while a program has one of its files open."""
    publish(app="x = 1\n", other="x = 1\n")
    folder = download(LINK).folder
    publish(app="x = 2\n", other="x = 2\n")
    rename = Path.rename

    def fail_once(self, target):
        if Path(target).name == fails_at and self.name != "old":
            raise PermissionError("a file is open")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_once)
    found = download(LINK)

    assert found.problem == "a file is open"
    assert (folder / "app.py").read_text() == "x = 1\n"


def test_a_broken_download_never_reaches_a_project_above_it(publish, home, write):
    """The home folder itself can be a Git project."""
    publish(app="x = 1\n")
    folder = home / ".find-gaps-quickly/projects/owner/shop"
    folder.mkdir(parents=True)
    write(home / "dot.py", "mine")
    subprocess.run(["git", "init", "--quiet"], cwd=home, check=True)

    with pytest.raises(DownloadError, match="not a complete download"):
        download(LINK)

    assert (home / "dot.py").read_text() == "mine"


def test_without_a_connection_the_older_version_is_used(publish, monkeypatch, tmp_path):
    publish(app="x = 1\n")
    download(LINK)
    (tmp_path / "hub").rename(tmp_path / "away")

    found = download(LINK)

    assert found.problem
    assert (found.folder / "app.py").exists()


def test_a_failed_download_leaves_nothing(publish, home):
    publish(app="x = 1\n")

    with pytest.raises(DownloadError):
        download("https://github.com/owner/missing")

    assert not list((home / ".find-gaps-quickly/projects/owner").iterdir())


def test_the_users_own_git_settings_are_not_used(
    publish, monkeypatch, tmp_path, write, home
):
    """They can send every GitHub link to a private account."""
    publish(app="x = 1\n")
    write(
        tmp_path / "settings",
        f'[url "file:///nowhere/"]\n\tinsteadOf = {(tmp_path / "hub").as_uri()}/\n',
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "settings"))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "other"))

    assert (download(LINK).folder / "app.py").exists()


@pytest.fixture
def private_server(monkeypatch):
    """A pretend GitHub that asks for a login, and remembers what it was sent."""
    seen = []

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="x"')
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(downloads, "GITHUB", address)
    yield address, seen
    server.shutdown()
    server.server_close()


def test_no_saved_login_is_ever_sent(private_server, monkeypatch, tmp_path, write):
    """Otherwise a private project, for example from work, could be opened."""
    address, seen = private_server
    user = tmp_path / "user"
    for name in (".netrc", "_netrc"):
        write(user / name, "machine 127.0.0.1 login me password secret\n")
    header = f'[http "{address}"]\n\textraHeader = Authorization: secret\n'
    helper = '[credential]\n\thelper = "!echo username=me; echo password=secret"\n'
    write(user / "settings", header + helper)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(user))
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
        monkeypatch.setenv(name, str(user / "settings"))
    for name in ("GIT_ASKPASS", "SSH_ASKPASS"):
        monkeypatch.setenv(name, "ask")

    with pytest.raises(DownloadError, match="no public project with this link"):
        download(LINK)

    assert seen
    assert set(seen) == {None}


def test_git_runs_nothing_and_asks_nothing(monkeypatch):
    def run(command, env, **_):
        seen.update(command=command, env=env)
        return subprocess.CompletedProcess(command, 1, "", "git-lfs: not found")

    seen = {}
    monkeypatch.setattr(downloads.subprocess, "run", run)

    with pytest.raises(DownloadError, match="git-lfs: not found"):
        download(LINK)

    assert f"core.hooksPath={os.devnull}" in seen["command"]
    assert "--no-recurse-submodules" in seen["command"]
    assert "https://github.com/owner/shop" in seen["command"]
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["env"]["GIT_CONFIG_NOSYSTEM"] == "1"
    assert seen["env"]["GIT_CONFIG_GLOBAL"] == os.devnull


def test_missing_git_is_explained(monkeypatch):
    monkeypatch.setattr(downloads, "find_program", lambda _: None)

    with pytest.raises(DownloadError, match="Git is not installed"):
        download(LINK)

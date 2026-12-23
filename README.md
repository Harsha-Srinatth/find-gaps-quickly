# find-gaps-quickly

> Working name. This project is at an early stage.

A tool that will show where an AI feature fits in an existing codebase, and which files it will affect, before anyone writes code.

**What works today:** it maps a Python project. It finds the files, reads their functions, classes and imports, and shows which files depend on each other. It does not use AI yet, and nothing leaves your computer.

## Set up

You need [uv](https://docs.astral.sh/uv/).

```
uv sync
```

Without uv, use Python 3.12 or newer in a virtual environment. Then leave out `uv run` in the commands below.

```
pip install -r requirements.txt
pip install .
```

## Use it

```
uv run find-gaps-quickly scan path/to/project
uv run find-gaps-quickly show path/to/project
uv run find-gaps-quickly show path/to/project --file shop/cart.py
```

- `scan` builds the map. The next scan only analyses files that changed.
- `show` lists the most used files, and everything you should check yourself.
- `show --file` shows what one file contains, what it uses and what uses it.
- Add `--all` to `show` to see complete lists.

Your project is only read, never changed or run. The map is saved in `.find-gaps-quickly` in your home folder. Use `--map` to save it somewhere else.

## Certain and unsure

Every link between files is marked. **Certain** means there is one clear match. **Unsure** means you should check it, for example because it depends on how the program is started.

## Known limits

- It follows imports only. It does not see links made in other ways, such as file names in settings, or which function calls which.
- It reads `.py` files only, not notebooks.
- It does not read `.gitignore`, so it can list files that Git ignores.
- If a file in your project has the same name as an installed package, it can link to your file by mistake.
- Files that use the newest Python syntax may be marked as unsure.

## Check the code

```
uv run pytest                  # run the tests
uv run ruff check .            # find mistakes
uv run ruff format .           # fix the layout
```

## Project plan

See [docs/plan.md](docs/plan.md) for the phases and the folder structure.

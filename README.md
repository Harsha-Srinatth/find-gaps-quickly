# find-gaps-quickly

> Working name. This project is at an early stage and does not analyse code yet.

A tool that will show where an AI feature fits in an existing codebase, and which files it will affect, before anyone writes code.

## Set up

You need [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run find-gaps-quickly --help
```

Without uv, use Python 3.12 or newer in a virtual environment:

```
pip install -r requirements.txt
pip install .
find-gaps-quickly --help
```

## Check the code

```
uv run pytest                  # run the tests
uv run ruff check .            # find mistakes
uv run ruff format .           # fix the layout
```

## Project plan

See [docs/plan.md](docs/plan.md) for the phases and the folder structure.

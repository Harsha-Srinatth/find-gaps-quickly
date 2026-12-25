# find-gaps-quickly

> Working name. This project is at an early stage.

A tool that will show where an AI feature fits in an existing codebase, and which files it will affect, before anyone writes code.

**What works today:** it maps a Python project. It finds the files, reads their functions, classes and imports, and shows which files depend on each other. It can also list files that a new feature may affect, design a feature before anyone writes code, and suggest where AI could fit. Nothing leaves your computer unless you add `--ai` or connect it to an AI app.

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
uv run find-gaps-quickly find path/to/project "Let users refund a payment"
```

- `scan` builds the map. The next scan only analyses files that changed.
- `show` lists the most used files, and everything you should check yourself.
- `show --file` shows what one file contains, what it uses and what uses it.
- `find` ranks files by words that match your description. Scan first. Tests and database migrations are left out. The results are guesses. In a small test with 10 real features from each of two projects, 10 guesses found on average 60% of the files that really changed in one project, but only 36% in the other. 25% and 14% of the guesses were right. We used the same features to improve the search, so real results may be lower.
- `find --ai MODEL` lets a Claude model look for the files, through Claude Code on your computer. It sends parts of your code to Anthropic. In a small test with a real model, it was not better than Claude Code alone, and cost more.
- `design --ai MODEL` lets a Claude model design a feature before anyone writes code. You get a document with a diagram from before and after, the files to change, what could break, the risks and the questions to answer first. File names, line numbers and existing connections are checked in your code. The rest is a guess by the AI. It can read all Python files in the map, and those are sent to Anthropic when it opens them. Other files, such as `.env`, are never shown to it. Add `--save FILE` to keep the document as a new file outside the project, and give it to a coding agent if you like the design.
- `suggest --ai MODEL` lets a Claude model suggest three AI features that suit the project. Each has the code that shows why it fits, the simplest way without AI, and a full design. It sends code in the same way as `design`. In our two tests it took 2 to 3 minutes. Through the API it would cost about $1.20 to $1.66. With a Claude plan, it uses your limits instead.
- Add `--all` to `show` to see complete lists.

Your project is only read, never changed or run. The map is saved in `.find-gaps-quickly` in your home folder. Use `--map` to save it somewhere else.

## Use it inside Claude Code

MCP (Model Context Protocol) is a standard way for AI apps to use other programs. The command `mcp` starts a small server that lets Claude Code, or another AI app that supports MCP, use the saved map. It has three tools that only read the map: `search`, `outline` and `connections`. The server itself sends nothing over the network, but the AI app sends what it reads to its AI provider.

It needs the `mcp` package. The set-up steps above already install it, and this command does it too. Then scan your project:

```
uv sync --extra mcp
uv run find-gaps-quickly scan path/to/project
```

Then open a terminal in your project and tell Claude Code how to start the server. Use full paths:

```
claude mcp add find-gaps-quickly -- uv run --directory /path/to/find-gaps-quickly --extra mcp find-gaps-quickly mcp /path/to/project
```

In a small test on 10 real features, Claude Code did not find more of the right files with this map than without it.

Scan again after bigger changes. The server uses the new map at once. To remove it: `claude mcp remove find-gaps-quickly`.

## Certain and unsure

Every link between files is marked. **Certain** means there is one clear match. **Unsure** means you should check it, for example because it depends on how the program is started.

In a design, "unsure" means the same. "Found as text" means that we found the word in the file, but the map does not know what it is, for example a setting. What we did not find is listed at the end.

## Known limits

- It follows imports only. It does not see links made in other ways, such as file names in settings, or which function calls which.
- It reads `.py` files only, not notebooks.
- It does not read `.gitignore`, so it can list files that Git ignores.
- If a file in your project has the same name as an installed package, it can link to your file by mistake.
- Files that use the newest Python syntax may be marked as unsure.

## Check the code

```
uv run python scripts/check.py  # run the tests and every other check
uv run ruff format .            # fix the layout
```

## Project plan

See [docs/plan.md](docs/plan.md) for the phases and the folder structure, and [docs/guide.md](docs/guide.md) for how every part works.

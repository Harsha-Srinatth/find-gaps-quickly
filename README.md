# find-gaps-quickly

> Working name. This project is at an early stage.

A tool that will show where an AI feature fits in an existing codebase, and which files it will affect, before anyone writes code.

**What works today:** it maps a Python project. It finds the files, reads their functions, classes and imports, and shows which files depend on each other. It can also list files that a new feature may affect, design a feature before anyone writes code, and suggest where AI could fit. No code leaves your computer unless you ask an AI or connect it to an AI app.

**The tool is free.** It has no price and no account of its own. `scan`, `show` and `find` need nothing else. The commands with `--ai` need Claude Code and your own Claude login. They count towards the limits of your plan, and you pay for that plan yourself. Or use your own API key with `--api`. Then you pay Anthropic for every question.

New here? [How it works for a user](docs/how-it-works.md) follows one person from the first step to the result.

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

Begin here. It asks for a project, scans it, and then asks what you want to know:

```
uv run find-gaps-quickly start
```

You can also give the project directly, as a folder or as the link of a public GitHub project:

```
uv run find-gaps-quickly start path/to/project
uv run find-gaps-quickly start https://github.com/owner/project
```

A project from GitHub is saved in `.find-gaps-quickly/projects` in your home folder. This needs [Git](https://git-scm.com/). The code of the project is never run, and your saved GitHub logins are not used. The next time, it gets the newest version. If that fails, it tells you and uses the version you have. For a private project, download it yourself and use its folder. Before anything is sent to an AI, you are asked to agree. Add `--ai MODEL` to choose the Claude model at the start.

After the scan, `start` runs the commands below for you, and shows you each one. You can also type them yourself:

```
uv run find-gaps-quickly scan path/to/project
uv run find-gaps-quickly show path/to/project
uv run find-gaps-quickly show path/to/project --file shop/cart.py
uv run find-gaps-quickly find path/to/project "Let users refund a payment"
```

For `MODEL`, write the name of a Claude model, such as `opus`. With `--api`, write the full name, such as `claude-opus-5-6`.

- `scan` builds the map. The next scan only analyses files that changed.
- `show` lists the most used files, and everything you should check yourself.
- `show --file` shows what one file contains, what it uses and what uses it.
- `find` ranks files by words that match your description. Scan first. Tests and database migrations are left out. The results are guesses. In a small test with 10 real features from each of two projects, 10 guesses found on average 60% of the files that really changed in one project, but only 36% in the other. 25% and 14% of the guesses were right. We used the same features to improve the search, so real results may be lower.
- `find --ai MODEL` lets a Claude model look for the files, through Claude Code on your computer. It sends parts of your code to Anthropic. In a small test with a real model, it was not better than Claude Code alone, and cost more.
- `design --ai MODEL` lets a Claude model design a feature before anyone writes code. You get a document with a diagram from before and after, the files to change, what could break, the risks and the questions to answer first. File names, line numbers and existing connections are checked in your code. The rest is a guess by the AI. It can read all Python files in the map, and what it opens or finds by searching is sent to Anthropic. Other files, such as `.env`, are never shown to it. Add `--save FILE` to keep the document as a new file outside the project, and give it to a coding agent if you like the design.
- `suggest --ai MODEL` lets a Claude model suggest three AI features that suit the project. Each has quoted lines of code that show why it fits, the simplest way without AI, and a full design. It sends code in the same way as `design`. In our last two tests it took about 1.5 minutes. Claude Code estimated a cost of $1.06 to $1.25 at API prices. With a Claude plan, it uses your limits instead.
- Add `--api` next to `--ai MODEL` to use your own API key instead of Claude Code. With `start`, `--api` alone is enough, because it asks for the model. See below.
- Add `--all` to `show` to see complete lists.

Your project is only read, never changed or run. The map is saved in `.find-gaps-quickly` in your home folder. Use `--map` to save it somewhere else.

`design` and `suggest` also keep a copy of the mapped Python files, in `.find-gaps-quickly/copies` in your home folder. On a large project, this makes the next questions faster. You can delete the copy when no question is running. Only one question at a time can run for each project.

## Use your own API key

You do not need this if you use Claude Code. **Every question costs money**, which you pay to Anthropic. The tool takes nothing.

1. Create a key on [platform.claude.com](https://platform.claude.com) and buy credits there. Set a spending limit there too. This tool stops after 40 requests or 10 minutes for one question, but it has no limit in dollars yet.
2. Save the key as an environment variable (a setting of your computer that programs can read) with the name `ANTHROPIC_API_KEY`. Then open a new terminal. Never put the key in a file of a project, or in a chat. Other programs can read it too: Claude Code may then use your key, and your money, instead of your plan.
3. Install one more package. The set-up steps above already do it, and this command does it too: `uv sync --extra api`
4. Add `--api`, and the full name of a model:

```
uv run find-gaps-quickly design path/to/project "Let users refund a payment" --ai claude-opus-5-6 --api
```

This tool only uses the key when you add `--api`. The code goes to `api.anthropic.com` and to no other address. If your computer uses a proxy, the connection goes through it. You always see an estimated cost, also after a problem. It uses prices that we checked on 26 December 2026. The real bill is on the website of Anthropic.

**What will it cost?** We have not measured it yet. Through Claude Code, the estimate was about $0.50 to $0.80 for a `design`, and $1.06 to $1.66 for a `suggest`, with Claude Opus 5.6. With `--api` it can be more or less.

**Not tested yet:** we tested this with a pretend API (a small program that answers like the real one), and never with the real one.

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

The AI can still say something false about a real line of code, and we cannot detect that. Open the named lines before you decide.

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

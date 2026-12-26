# Guide: what is what

Read this to understand the whole project. It explains each part, why it is built that way, and how to check it yourself. For the view of a user, read `how-it-works.md`.

**What is proven, and what is not**

| Part | Status |
|---|---|
| Mapping a Python project | Works, tested on InvenTree (746 files) and Polar (up to about 2,900 files) |
| Word search | Works, but its accuracy depends on the project. With 10 guesses, it found on average 60% of the changed files in InvenTree, but only 36% in Polar. 25% and 14% of the guesses were right |
| Following links | Tried and removed, because it made the score worse |
| AI agent | Works with a real AI. In a small test it was **not** better than Claude Code alone: a few more right files, more wrong ones, and 2.5 to 4 times the cost |
| Claude Code baseline | Works with a real AI, and cannot read outside its folder |
| `design` | Works with a real AI. In a small test, its list of files was about as good as that of Claude Code alone. Nobody has judged the quality of the designs yet |
| `suggest` | Works with a real AI, tried twice on each project. In the first documents, all named places were right. In the last two, all 23 quoted lines were found. Nobody has judged the ideas yet |
| Your own API key (`--api`) | Tested with a pretend API on our computer. **Not** tried with the real one yet, because that costs money |
| Made-up claims | Files, names and quotes are checked. A false sentence about a real line is **not** detected |
| MCP server | Works with Claude Code. In a small test, Claude Code did **not** find more files with our map than without it |

These are small practice tests, so do not say this tool is better than another. The numbers are in `plan.md`, phases 21 to 27.

## From a question to an answer

```
your project (only read, never changed)
   │
   ▼
scanner.py        finds the Python files
   ▼
languages/        reads names and imports, and connects files
   ▼
storage.py        saves the map in one SQLite file, in your home folder
   │
   │   "Add refunds to payments"
   ▼
search/           ranks files by matching words
   │
   ├── without --ai ──► a ranked list of guesses. Nothing leaves your computer
   │
   └── with --ai MODEL
          ▼
       ai/agent.py    an AI looks around the map with read-only tools
          ▼
       every file it names is looked up in the map
          ▼
       a list of guesses, with reasons, time and cost
```

A second command, `design`, goes further than a list:

```
"Add refunds to payments"  +  the saved map
   │
   ▼
engine.py              updates a copy with only the mapped Python files
   ▼
ai/designer.py         an AI reads the copy and proposes a design
   ▼
ai/designer.py         looks up every file and name
   ▼
design_report.py       draws before and after, and lists what could break
   ▼
a Markdown document. The copy stays, for the next question
```

`suggest` works the same way, but without a question from you. The AI looks for three places where AI could help, and designs each one. It must quote a line of code for each piece of evidence, and we search for that line.

`engine.py` runs the scan steps in order. `cli.py` reads what you type, and `report.py` turns results into text.

## Two kinds of agents

| | Agents that help us build | The agent inside the product |
|---|---|---|
| Where | `.claude/agents/` | `src/find_gaps_quickly/ai/agent.py` |
| What it is | Instructions for Claude Code | Python code |
| Who uses it | You, while developing | Anyone who runs `find --ai` |
| Can change files | Only `phase-builder` | Never |

### Agents that help us build

| Agent | Ask it to |
|---|---|
| `phase-builder` | Build one phase from `plan.md`, with tests |
| `code-reviewer` | Look for bugs before a commit |
| `speed-checker` | Compare speed before and after a change |
| `accuracy-checker` | Compare practice scores before and after a change |
| `guide-keeper` | Check that the documents match the code |

In Claude Code, type for example: `Use the code-reviewer agent on my changes`. Each agent is one short text file, so open it and change it as you like.

### The agent inside the product

An agent is an AI in a loop: it asks for something, our code does it, and the AI sees the result.

1. It gets the feature, and outlines of the files that match by words.
2. It can ask for three tools: `search`, `outline` and `read`. Our code runs them. The AI never touches your computer itself.
3. After at most 5 turns, or 10 minutes in total, it must have answered. If not, you get an error, never an empty list.
4. Files that are not in the map are listed apart, because we cannot confirm them.

**Why our own loop and not a framework?** It is one short file you can read completely, it works with any AI provider, and it needs no extra package. The downside is that everything is sent again on every turn, which costs more than a provider's own tool system might.

## The main ideas

**Fingerprint (hash).** A short code made from a file's content. If it is the same as last time, the file is not analysed again. See `engine.py`.

**Threads.** Four files are parsed at the same time. Only one thread writes to the database, so the threads cannot disturb each other.

**Full-text search and BM25.** SQLite keeps an index of words, like the one at the back of a book. BM25 is a standard formula: rare words count more, and so do words that fill much of a short file. "StockItem", "stock_item" and "stock items" count as the same words. See `search/words.py`.

**Path and folder points.** BM25 hardly notices a file's name when the file is long. So a word in the path gives extra points, and more when few paths have it. A file also gains half of the average score of the three best other files in its folder, because one feature often changes files that lie together. See `search/keywords.py`.

**Outline.** A file's names, line numbers and connections, without its code. An AI can judge many files this way for the price of reading a few. `search/outline.py` stops before a size limit.

**Never run a program from the scanned project.** On Windows, a search for `claude` starts in the current folder, so a project could put its own `claude.exe` there. `programs.py` only looks in the folders on your PATH, for `claude` and for `git`. We also skip `.cmd` files, because Windows can change or cut our options on the way to them.

**MCP server.** MCP (Model Context Protocol) is a standard way for an AI app to use the tools of another program. The app starts `mcp_server.py`, asks which tools it has, and calls them. Ours has three: `search` finds files for a feature, `outline` lists the names in one file, and `connections` shows what a file uses and what uses it. Each call opens the map, answers and closes it. So many calls can run at once, and a new scan is used without a restart. It never opens the project's own files. You do not start it yourself: the AI app does. If you do, it waits silently for messages. Stop it with Ctrl+C.

**The AI proposes, the map checks.** An AI can state things that are not true. So in a design, these parts come from the code and not from the AI: the line numbers, the arrows between existing files, and the list of files and tests that import a changed file. Names of constants and fields are not in the map, so we look for the word in the file and write "found as text". What we cannot find is listed under "Could not be confirmed". The summary, the reasons, the risks and the new files are the AI's ideas. See `ai/designer.py`.

**Evidence for an idea.** An AI can always invent a nice idea. So `suggest` asks for code that shows the need, with one whole line as a quote. We search for that exact line, because part of a line can mean the opposite: `if is_admin` is also in `if is_admin_disabled`. We only show evidence that is really there. This proves the line, not the sentence about it. It also asks for the simplest way without AI, because that is often enough.

**The guided start.** `start.py` holds only the conversation. Each answer becomes a normal command, such as `design`, and `cli.py` runs it. So there is only one version of the logic. One difference: before an AI question, `start` updates the map by itself, while the typed command asks you to scan again.

**Safe downloads.** `downloads.py` lets Git get only the newest version of a public project (a "shallow clone"). Git gets an empty home folder and none of the settings of your computer, so it finds no saved login. That way it cannot open a private project by accident, for example with a work account. A new version is downloaded completely, and then takes the place of the old folder. So a stopped update never leaves a mix of two versions. If you changed or added a file in that folder, it is left alone and you get a message. The downside: each update downloads the whole project again.

**Names in sentences.** A made-up function name in a sentence looks as sure as a real one. So we look for words that look like code, such as `refund_rows`, `RefundService` or `refund()`, in all mapped files. Names that are nowhere are listed under "Could not be confirmed". They can be good new names, or mistakes.

**A copy for the AI.** `design` and `suggest` let the AI read code by itself, which was cheaper and more precise than our own agent in phase 24. But a project folder can also hold passwords, such as in `.env`. So the AI gets a copy with only the mapped Python files. It stays in `.find-gaps-quickly/copies` in your home folder, and only changed files are written again. A new copy each time was slow: the first read of 2,839 new files took 15 to 33 seconds on Windows, and the next read less than a second. Virus checks are the likely reason. This only helps from the second question on. The downside is a second copy of the code on your disk. If two questions about one project run at the same time, the second one is refused, because it could change the files while the first AI reads them. `locks.py` does this. Links inside the copy are removed and never followed, because they could lead back to your project. The map is also frozen in memory while the AI works, so a new scan cannot mix old and new line numbers. The accuracy test also leaves one copy for each question, so you can delete that folder afterwards. If a file was changed, added or deleted after the last scan, nothing is sent and you are asked to scan again.

**Mermaid.** A small text language for diagrams. GitHub and many editors show it as a picture, and it is still readable as text.

**Adapter.** One small file that hides which AI is used. There are two: `ai/claude_code.py` and `ai/claude_api.py`. Both have the same functions, so the rest of the code does not know the difference. `ask` sends one question. `ask_about_folder` lets the AI look around in a folder by itself, which `design` and `suggest` need. To add another provider, add a file with these two functions, a `name` and a `provider`. Then choose it in `cli.py`, `start.py` and `evaluation/__main__.py`.

**API and API key.** An API lets one program use another over the internet. The key says who pays, so treat it like a password. We only read it from the environment variable `ANTHROPIC_API_KEY`, never show it, and only use it with `--api`. The settings of your computer can also name another address or another login. We ignore those, because they could send your code to the wrong place, or use a work account.

**Tool calls.** With Claude Code, Claude brings its own tools to read files. The API has no such tools for your files. So `ai/folder_tools.py` offers three: `find_files`, `search` and `read_file`. Claude answers "please run `search` with these words", our code runs it, and sends back the result. This repeats until Claude gives its answer. Claude can only name files from a list that we made before, so it cannot reach another folder.

**Prompt caching.** Each request repeats the whole conversation. Anthropic can keep the part that it saw before for a few minutes, and then that part costs much less. This only works if the earlier part never changes, so `ai/claude_api.py` only adds to the conversation.

An example with Claude Opus 5.6, for a million tokens (a token is a small piece of a word): new text costs $4, saving it costs $5, and using it again costs $0.20. Only `design`, `suggest` and `api-tools` do this. `find --ai --api` does not, so it pays the full price for text that it repeats.

**Streaming.** The answer arrives in small pieces, so a long answer does not look like a broken connection. While Claude is thinking, the package tells us nothing. So it runs in a second thread, and the first thread watches the clock and hangs up when the time is over.

**Trying again.** If the API says that it is busy, or cannot be reached, we wait and ask again. We do this at most two times, and only inside the time limit. If a request was sent and we do not know what happened to it, we never send it again, because that could cost twice.

**Recall and precision.** Recall is how many of the right files were found. Precision is how many of the listed files were right. A tool that lists everything has perfect recall and terrible precision, so always look at both.

## Every folder

| Path | Job |
|---|---|
| `models.py` | The shape of each fact. Every fact has a file, a line, and "certain" or "unsure" |
| `paths.py` | Says if a path is a test or a database migration |
| `programs.py` | Finds `claude` and `git` safely |
| `locks.py` | Lets only one program at a time use a copy |
| `start.py` | The guided start: asks questions, and runs the other commands |
| `downloads.py` | Gets a public project from GitHub. Runs nothing from it |
| `scanner.py` | Finds files |
| `languages/` | One reader per language. Only Python for now |
| `storage.py` | The only file that uses SQLite |
| `engine.py` | Runs the scan, and keeps the copy for the AI |
| `mcp_server.py` | Lets an AI app such as Claude Code use the map |
| `report.py`, `design_report.py` | Turn results into text for you |
| `__main__.py` | Starts the tool with `python -m find_gaps_quickly` |
| `search/` | Finds files for a feature, without AI |
| `ai/` | The only folder that talks to an AI |
| `evaluation/` | The accuracy test. Not part of the product |
| `benchmarks/` | 20 real features each from InvenTree and Polar, with the answers in separate files |
| `scripts/check.py` | Runs every check at the same time |
| `.github/workflows/checks.yml` | GitHub runs the same checks on Linux and Windows |

## Commands

For users:

```
uv run find-gaps-quickly start
uv run find-gaps-quickly start https://github.com/owner/project
uv run find-gaps-quickly scan path/to/project
uv run find-gaps-quickly show path/to/project
uv run find-gaps-quickly find path/to/project "Let users refund a payment"
uv run find-gaps-quickly find path/to/project "Let users refund a payment" --ai MODEL
uv run find-gaps-quickly design path/to/project "Let users refund a payment" --ai MODEL --save refunds.md
uv run find-gaps-quickly suggest path/to/project --ai MODEL --save ideas.md
uv run find-gaps-quickly design path/to/project "Let users refund a payment" --ai claude-opus-5-6 --api
uv run --extra mcp find-gaps-quickly mcp path/to/project
```

For developers:

```
uv run python scripts/check.py
uv run python -m find_gaps_quickly.evaluation speed path/to/project
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/words.json
uv run python -m find_gaps_quickly.evaluation score benchmarks/inventree.json predictions/words.json
```

## Measure the accuracy

Git ignores the `predictions` folder, so test results are not committed by accident.

Claude Code is not allowed to open the answers files, so in some modes it asks you before it scores.

There are two projects. The commands below use InvenTree. For Polar, write `benchmarks/polar.json` and choose other names for the prediction files.

Do this once for each project. InvenTree uses about 2.5 GB in your home folder, and Polar about 3 GB:

```
uv run python -m find_gaps_quickly.evaluation prepare benchmarks/inventree.json
```

Without AI, free:

```
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/words.json --tool keywords
uv run python -m find_gaps_quickly.evaluation score benchmarks/inventree.json predictions/words.json
```

With AI. First run `claude auth login` in a terminal. This uses your Claude plan, and sends the public code of that project to Anthropic. Use the same model for both, or the comparison is not fair:

```
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/agent.json --tool agent --model MODEL --first 5
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/claude.json --tool claude-code --model MODEL --first 5
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/map.json --tool claude-code-map --model MODEL --first 5
uv run python -m find_gaps_quickly.evaluation compare benchmarks/inventree.json predictions/words.json predictions/agent.json predictions/map.json predictions/claude.json --first 5
```

`claude-code` is Claude Code alone. `design` scores the files to change of our `design` command. `claude-code-map` is Claude Code plus our MCP server. If the server does not work, the test stops with an error, because the answer would come from Claude Code alone. The score also shows in how many answers the map was used.

`agent` and `design` can also use your own API key. Then add `--api`, which costs money. `api-tools` is the tool calls of the API, without our own agent and without our map. It always needs `--api`. With `--api`, `MODEL` must be the full name. Compare these two to see which way is better for its cost:

```
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/agent-api.json --tool agent --api --model claude-opus-5-6 --first 5
uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json predictions/api-tools.json --tool api-tools --api --model claude-opus-5-6 --first 5
```

`--first 5` uses only the first 5 practice questions, to save your limits. Leave it out and add `--resume` to ask the rest later. It cannot be used with `--final`.

We start `claude` without API keys and other Claude settings from outside. So it always uses your plan, and gives the same kind of answer from every terminal.

If you reach a limit, run the same `predict` command again with `--resume`. Finished answers are kept. Without `--resume`, a file with AI answers is never overwritten. A question that runs out of time, turns or requests counts as finding no files. Its cost is then missing from the score, but with `--api` you see the whole cost at the end of `predict`. Put the baseline last in `compare`, because the others are compared with it.

## Check it yourself

Change one thing, run the test, see it fail, then undo it.

| Change | In | Then run | What should happen |
|---|---|---|---|
| `cancel_futures=True` to `False` | `engine.py` | `uv run pytest tests/test_engine.py` | One test fails: files are still read after an error |
| `if path in real` to `if True` | `ai/agent.py` | `uv run pytest tests/test_agent.py` | A file that is not in the map gets through, so a test fails |
| `FOLDER_SHARE = 0.5` to `0` | `search/keywords.py` | `uv run pytest tests/test_search.py` | A file no longer gains from its folder, so one test fails |
| `"HOME": empty` to `"HOME2": empty` | `downloads.py` | `uv run pytest tests/test_downloads.py` | A saved login is sent to a pretend GitHub, so a test fails |
| `if not options.api:` to `if False:`, in `_model` | `cli.py` | `uv run pytest tests/test_design.py` | The paid API is used without asking for it, so tests fail |
| The first `if line:` to `if True:` | `ai/designer.py` | `uv run pytest tests/test_design.py` | Evidence with an invented quote gets through, so tests fail |
| `size + needed > max_letters` to `size > max_letters` | `search/outline.py` | `uv run pytest tests/test_search.py` | The outline goes over its limit, so tests fail |

## Settings we chose without proof

These are sensible starting points, not measured results. Change one at a time and compare practice scores.

| Setting | Value | Where |
|---|---|---|
| Files listed without AI | 10 | `--limit` |
| Most turns for the agent | 5 | `ai/agent.py` |
| Most time per question | 10 minutes | `ai/agent.py` |
| First look for the agent | 16,000 letters | `ai/agent.py` |
| Longest answer of one tool | 12,000 letters | `ai/agent.py` |
| Search results, and requests per turn | 15 and 6 | `ai/agent.py` |
| Most requests for one question with `--api` | 40 | `ai/claude_api.py` |
| Longest result of one tool with `--api` | 30,000 letters | `ai/folder_tools.py` |
| Names and links in a short outline | 12 and 6 | `search/outline.py` |

## Known weak points

- `start` downloads all files of the newest version of a project, also files that we do not read. This can be slow for a very large project. Code that the project takes from another Git project (a submodule) is not downloaded, so it is missing from the map.
- `find` leaves out tests and numbered database migrations.
- Word search is weak on Polar, a larger project with generated code: 36% of the changed files with 10 guesses.
- The path and folder points were chosen with the 20 practice questions, so the practice scores are probably too good. We do not know by how much.
- "item" and "items" in one question count twice. Counting them once helped InvenTree but hurt Polar.
- Word search misses files that use different words than the question.
- The word index made the map about three times bigger, and a first scan about 0.7 s slower on InvenTree.
- Our agent is expensive, because it sends everything again on every turn.
- Names such as OAuth or GitHub are split into two words, so `oauth` does not find `OAuth`.
- `claude -p` reports an estimated cost, not your real bill. With `--api`, we calculate it from a price list in `ai/claude_api.py`. For a model that is not in the list, the cost is "unknown". If a request is stopped halfway, we only know a part of its cost, and say so.
- With `--api`, a question has no limit in dollars yet. That is phase 29.
- With `--api`, the first search reads every file. On a large project this took almost a minute on our Windows computer, and it counts towards the 10 minutes.
- With `--ai`, parts of your code are sent to Anthropic. The tool says so every time, but it does not look for passwords inside the code first.
- A name in a sentence is only checked if it looks like code. Plain words such as `refund` are not, and neither is the short description of the product. A few known names, such as GitHub, are skipped.
- "What could break" only knows imports. It does not see links through settings, templates, web requests or other languages.
- `design` and `suggest` do not see files that are not Python, such as the website of a project. The AI is asked to say so under the questions.

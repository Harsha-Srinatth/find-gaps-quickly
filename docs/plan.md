# Plan: phases 1 to 8 (done)

These phases build a working code map. None of them use an AI model.

**Main idea:** do not build for huge scale now. Keep the parts separate, so each one can grow or be replaced later.

Work on one phase at a time. Each phase ends with tests, an explanation and a summary.

| # | Phase | What we add | Done when | Status |
|---|---|---|---|---|
| 1 | Project skeleton | Git, `.gitignore`, README, `src` folder, first command, first test, this plan | `uv run find-gaps-quickly --help` works | Done |
| 2 | Quality checks | Ruff (finds mistakes and formats code) and test settings | One command each for checks and tests | Done |
| 3 | Data shapes | What a file, function and import look like in our code | Each fact stores its file, line and whether it is certain | Done |
| 4 | File scanner | Finds Python files, read-only, skipping folders like `.venv` | It lists the right files in a small sample repo | Done |
| 5 | Python reader | tree-sitter pulls out functions, classes and imports | The sample repo gives the expected facts | Done |
| 6 | Storage | Saves facts in SQLite and remembers each file's fingerprint (hash) | A second scan skips unchanged files | Done |
| 7 | Import links | Connects `from shop.cart import total` to `shop/cart.py` | Links are correct, and unclear ones are marked as unsure | Done |
| 8 | Full command | `scan` and `show` run everything together | It maps one real open-source repo | Done |

## Folder structure

Create each file only in the phase that needs it.

```
find-gaps-quickly/
├── docs/plan.md               phase 1
├── docs/guide.md              phase 20  what every part is
├── docs/feedback.md           phase 27  one example and five questions for developers
├── docs/how-it-works.md       phase 27  the journey of a user, and what is missing
├── src/find_gaps_quickly/
│   ├── cli.py                 phase 1, finished in 8
│   ├── __main__.py            phase 25  starts cli.py with `python -m`
│   ├── mcp_server.py          phase 25  lets AI apps use the map
│   ├── models.py              phase 3   data shapes
│   ├── scanner.py             phase 4   finds files
│   ├── languages/             phase 5
│   │   ├── base.py                      rules every language follows
│   │   ├── python.py                    first language
│   │   └── python_links.py    phase 7   connects imports to files
│   ├── storage.py             phase 6   only file that uses SQLite
│   ├── engine.py              phase 6   runs the steps in order
│   ├── report.py              phase 8   turns the map into text
│   ├── design_report.py       phase 26  turns a design into a document
│   ├── paths.py               phase 13  spots tests and migrations
│   ├── programs.py            phase 22  finds claude and git safely
│   ├── locks.py               phase 27  one program at a time per copy
│   ├── start.py               phase 27  the guided start
│   ├── downloads.py           phase 27  gets a public project from GitHub
│   ├── search/                phase 13  finds files without AI
│   │   ├── words.py                     splits names into words
│   │   ├── keywords.py                  ranks files by words
│   │   └── outline.py         phase 15  describes files in a few lines
│   ├── ai/                    phase 16  the only folder that uses AI
│   │   ├── base.py                      rules every provider follows
│   │   ├── claude_code.py               asks Claude with `claude -p`
│   │   ├── claude_api.py      phase 28  asks Claude with the user's own API key
│   │   ├── folder_tools.py    phase 28  read-only tools for the API
│   │   ├── agent.py           phase 17  the agent inside the product
│   │   └── designer.py        phase 26  designs and suggests features, and checks them
│   └── evaluation/            phase 9   the accuracy test
│       ├── features.py                  questions and answers
│       ├── history.py                   gets old code and answers from Git
│       ├── scoring.py         phase 10  calculates the scores
│       ├── score_report.py    phase 10  turns scores into text
│       ├── speed.py           phase 12  measures scan speed
│       ├── predict.py         phase 13  lets a tool answer the questions
│       ├── comparison.py      phase 19  puts tools side by side
│       └── __main__.py                  the commands
├── .claude/agents/            phase 11  agents that help us build
├── scripts/check.py           phase 11  runs every check
├── benchmarks/                phase 9   questions and answers, two files per project
└── tests/
    └── sample_repo/           phase 4   tiny fake project

Later: web/
```

## Rules that keep it easy to grow

- `cli.py` stays thin, so a website or MCP server can use the same engine.
- Only `storage.py` talks to the database.
- Each language lives in its own file in `languages/`.
- All AI calls stay in `ai/`.

# Plan: phases 9 to 20

These phases build a strong foundation, and the test that answers the main question: can this tool predict which files a new feature will affect, better than Claude Code alone?

**Main idea:** build the accuracy test before the search. Then every improvement gets a score, and we keep only what helps.

Each phase is one big task. It ends with tests, a review and its own commit.

| # | Phase | The one big task | Done when | Uses AI | Status |
|---|---|---|---|---|---|
| 9 | Test questions | One open-source repo, and 20 real features already added to it | Each has a description, the code from before, and the files that changed | No | Done |
| 10 | Scoring | Recall, precision, time and cost | Scores match examples worked out by hand | No | Done |
| 11 | Agent team and setup | Claude Code agents that build, review and check, one command for all checks, and the same checks on GitHub | An agent reviews a real change, and the checks pass on a clean computer | No | Done |
| 12 | Speed | Measure scanning, then remove repeated work | A scan with no changes is clearly faster, and finds the same facts | No | Done |
| 13 | Keyword search | Rank files by matching words, using SQLite's built-in search | We have a first real score | No | Done |
| 14 | Follow the links | Add files connected to the best matches | We know if it raises the score, and drop it if not | No | Done, dropped in phase 21 |
| 15 | Context pack | A short outline of the best files that fits a size limit | It never goes over the limit, and says what it left out | No | Done |
| 16 | AI adapter | One `ask` function that hides which AI is used | It handles answers, errors and limits, tested without using AI | A little | Done, tested with real answers in phase 24 |
| 17 | File-finding agent | An AI that uses read-only tools to search the map, then names files | Every file it names really exists, tested with a pretend AI | For real scores | Done, scored in phase 24 |
| 18 | Claude Code baseline | The same questions to Claude Code alone | Same questions, code and scoring | For real scores | Done, scored in phase 24 |
| 19 | Comparison | One report of all results, good or bad | We can decide what to do next | No | Done |
| 20 | Complete guide | What every part is, how it works and how to check it | A new reader can follow it, and every command in it works | No | Done |

New code goes in `evaluation/`, `search/` and `ai/`.

## The agent team

There are two kinds of agents. Do not mix them up.

- **Agents that help us build** live in `.claude/agents/`. They are instructions for Claude Code and are not part of the product.
- **The agent inside the product** (phase 17) lives in `ai/`. It answers the user's question about their code.

| Agent | Job | Can edit files | From phase |
|---|---|---|---|
| `phase-builder` | Builds one phase, with tests | Yes | 11 |
| `code-reviewer` | Finds bugs and broken rules before a commit | No | 11 |
| `guide-keeper` | Checks that the documents match the code | No | 11 |
| `speed-checker` | Measures speed before and after a change | No | 12 |
| `accuracy-checker` | Scores the practice questions before and after a change | No | 13 |

`.claude/settings.json` blocks Claude Code from opening the answers files. This stops accidents, but it is not a perfect lock: a script can still read them.

## Speed (phase 12)

Measured on 24 December 2026 with the old InvenTree code in `before/13509` (746 Python files, 208,000 lines). Each number is the middle of 5 runs on one Windows laptop, so yours will differ.

| | Before | After |
|---|---|---|
| First scan | 2.57 s | 1.90 s |
| Scan with no changes | 0.77 s | 0.32 s |

All saved facts were identical before and after. What made the difference:

- Files are read on 4 threads. With 8 it was no faster.
- Links are only rebuilt when a file or the Python version changed.
- Each path is checked once instead of once per fact.
- SQLite counts the totals, instead of Python loading every fact.

The word search (phase 13) indexes every word, and that used up the gain on a first scan: it now takes 2.65 s. The map grew from 3.3 MB to 11.3 MB. A scan with no changes still takes 0.30 s.

Tried and rejected: running tests in parallel with `pytest-xdist` was not faster, because starting Git is the slow part.

Measure it yourself:

```
uv run python -m find_gaps_quickly.evaluation speed path/to/project
```

## Keeping the test fair

- From each project, use 10 features for practice and 10 for the final score. Improve the tool using only the practice features.
- Descriptions must not name the files that changed.
- Give the tool and Claude Code the old code without its later Git history.
- Count new files separately, because the tool cannot find a file that does not exist yet.
- AI models may remember famous projects ([study](https://arxiv.org/html/2506.12286v3)), so prefer recent features.
- 40 features from two projects show a direction, not proof. Always report each project on its own.

## The test questions (phase 9)

The first repository is [InvenTree](https://github.com/inventree/InvenTree) (MIT licence). It was chosen because it is an active product, not a library, and has many recent features that changed several files.

- The questions were committed before the answers were looked up. A few pull request texts named files themselves, but the questions do not repeat them.
- The split into practice and final follows a fixed rule, written in `benchmarks/inventree.json`.
- A file to find is a Python file that existed before the feature and is not a test. Other files, such as the TypeScript website, are recorded but not scored.
- `api_version.py` changed in 14 of the 20 features, because the project raises a version number there. It is easy to guess, so report the score with and without it.
- Some features also include small unrelated changes, so a perfect score is not realistic.
- Do not read the final answers while improving the tool.

Prepare the test (uses about 2.5 GB of disk space in your home folder):

```
uv run python -m find_gaps_quickly.evaluation prepare benchmarks/inventree.json
```

## The second project (phase 22)

[Polar](https://github.com/polarsource/polar) (Apache-2.0) is a billing platform. The 20 old versions have about 1,800 to 2,900 Python files, and InvenTree has about 750. We compared five projects by totals only:

| Project | Usable features since August 2026 | Why, or why not |
|---|---|---|
| **Polar** | 380 | Few descriptions name files, and no file changes in more than 10% of the features |
| Apache Superset | 152 | More famous, so an AI may remember it. Many descriptions name files |
| Saleor | 18 | Too few recent features |
| NetBox, Label Studio | 0 | Their merge titles did not fit our filter |

- The 20 features come from a fixed, random-looking order, written in `benchmarks/polar.json`. Features without a real description, or that no user or staff member would notice, were skipped.
- The descriptions were written with file names hidden, and committed before the answers were looked up.
- Only features that changed 2 to 15 existing Python files were used, so the score says nothing about very small or very large ones.

Prepare it (took 12 minutes, and uses about 3 GB):

```
uv run python -m find_gaps_quickly.evaluation prepare benchmarks/polar.json
```

## The scores (phase 10)

- **Recall:** how many of the files that really changed were found.
- **Precision:** how many of the predicted files were right.

The same rules apply to every tool:

- Each feature counts equally in the average.
- Predicting nothing scores 0 for both.
- Predicted tests, files that are not Python, and new files the feature really added are ignored.
- Scores are also shown without files that at least half of the features changed. Naming only `api_version.py` already gives 70% precision on the practice questions.
- Time and cost say "not measured" when they are unknown, never 0.

Score a file of predictions:

```
uv run python -m find_gaps_quickly.evaluation score benchmarks/inventree.json predictions.json
```

`--final` scores the final questions and shows only totals. Do not use it while improving the tool. The predictions file looks like this, where `seconds`, `cost_usd` and `finished` may be left out:

```json
{
  "tool": "keyword search",
  "predictions": [
    {"pull_request": 13509, "files": ["src/a.py"], "seconds": 1.2, "cost_usd": 0}
  ]
}
```

# Plan: phases 21 to 30

These phases turn a built tool into a proven one.

**Main idea:** measure first, then improve, then make it safe for other people.

**One phase at a time.** Each phase is planned, built, reviewed by an agent, tested and committed before the next one starts. A phase may take several days.

| # | Phase | The one big task | Done when | You need to | Status |
|---|---|---|---|---|---|
| 21 | First score | Score word search and link following | We know if links help, and drop them if not | | Done |
| 22 | More questions | Add features from a second open-source project | At least 40 questions, half for practice | Agree on the project | Done |
| 23 | Better search | Improve word search with practice questions only, one change at a time | Each change that stays raised the score, and hurt neither project | | Done |
| 24 | First real AI test | Our agent against Claude Code alone | Both have a score, time and cost | Log in, choose a model | Done |
| 25 | MCP server | Give Claude Code our map as tools | We know if Claude Code gets better with our map | | Done, it did not in our small test. So we changed direction, see below |
| 26 | Design a feature | One command that shows a feature before and after, the files to change, what could break and what to decide | Every file and name is checked in the map, and what we cannot confirm is kept apart | | Done |
| 27 | Where AI fits | Three AI features that suit the project, each with a design | Each suggestion points to real code that shows why it fits | | Done |
| 28 | API and tool calls | An adapter with the user's own key, and the provider's own tool calls | Same answers in the same shape, and cost is measured | Create an API key | Built, and tested with a pretend API. Not tried with the real one yet, see below |
| 29 | Safe for others | Find secrets before sending code, set a cost limit, test on a very large project | A security review finds nothing serious | | |
| 30 | Final test | Score the final questions once, through the API | Results are published, good or bad | Agree on the cost | |

**New direction after phase 25.** The rule was to stop and rethink if neither our agent nor the MCP server beat Claude Code alone. Neither did. In our small test, Claude Code alone already predicted files well, so we no longer build a better list of files. Phases 26 and 27 build what a list does not give: the design before and after, what could break, and where AI fits. The AI proposes, and our map checks. The old phases 26 to 28 became 28 to 30, because two of them need a paid API key.

**Not tested yet:** if people find these designs useful. Show some to real developers before building much more.

## First score (phase 21)

Measured on 24 December 2026 with the 10 practice questions from InvenTree. Nothing was tuned before this. Recall and precision are averages, where each feature counts equally. In total, the first 10 guesses found 24 of the 47 files.

**Word search**

| Files listed | Recall | Precision |
|---|---|---|
| 5 | 40% | 34% |
| 10 | 58% | 24% |
| 20 | 75% | 16% |
| 50 | 89% | 8% |
| all with a matching word (about 270) | 100% | 2% |

**Main lesson:** the right files are in the list, but in the wrong order. An AI that picks from the best 50 could find up to 89%. Our agent first sees only the best 12 to 20 files, and must search for the rest itself. Phases 23 and 24 should test whether showing more files, with shorter outlines, helps.

With 10 files, it takes about 0.01 s per question and costs nothing. Without the easy file `api_version.py`, recall is 66% and precision 22%.

**Link following made it worse, so it was removed.** We tried the weights 0.05, 0.1, 0.25 and 0.5 with 5, 10 and 20 files, which is 12 settings. Compared with plain word search on these 10 questions, 8 were worse, 3 the same, and 1 better by a single question. Connected files are often related, but do not have to change. The outlines still show connections to the AI, because it can judge them. The old code is in Git, in commit `f48a7ed`.

**What word search misses**

- Features described with general words, such as "server" and "add". For #12698 it found 0 of 6 files. All 6 were in the full list, but three of them only at places 15, 18 and 27, and the rest lower.
- Features that touch many small places. #12842 found 2 of 9 files.
- `api_version.py`. It changes with most features, but no description mentions it.

10 questions are few: one question can move the average by up to 10 points.

## Score on the second project (phase 22)

The same word search, unchanged, on the 10 practice questions of each project:

| Files listed | InvenTree recall | InvenTree precision | Polar recall | Polar precision |
|---|---|---|---|---|
| 5 | 40% | 34% | 16% | 14% |
| 10 | 58% | 24% | **21%** | **9%** |
| 20 | 75% | 16% | 30% | 7% |
| 50 | 89% | 8% | 51% | 4% |

**Main lesson:** word search is much weaker on Polar, so the InvenTree score alone looked too good. In total, the first 10 guesses found 9 of 39 files, and 6 of the 10 questions got none right. All 39 files have a matching word, but many are far down the list. An AI that picks from the best 50 could find only about half of them, so it must also be able to search by itself.

**What goes wrong on Polar** (ideas for phase 23, not tested yet)

- Generated client code (`sdk/`) and one-time scripts take places. Some of that code exists twice, as exact copies.
- Long files with a lot of normal text match almost every question.
- A good folder name counts too little. For "Find a meter by its external ID", nothing from the folder `meter/` was in the first 10.

## Better order of the results (phase 23)

The right files were already in the list, but too low. So we only changed the order.

| Files listed | InvenTree recall: before | after | Polar recall: before | after |
|---|---|---|---|---|
| 5 | 40% | **53%** | 16% | **29%** |
| 10 | 58% | 60% | 21% | **36%** |
| 20 | 75% | 77% | 30% | 41% |
| 50 | 89% | 91% | 51% | 58% |

With 10 files, precision went from 24% to 25% on InvenTree and from 9% to 14% on Polar. Compared question by question, 5 of the 20 found more files, and none found fewer. For 3 of the 10 Polar questions, still no guess was right.

**The price:** the first search in a map now takes about 0.07 s on InvenTree and 0.17 s on Polar (before: 0.05 s and 0.12 s). Repeated searches take about 0.04 s and 0.11 s (before: 0.02 s and 0.05 s). All were measured on the same laptop. Scanning and the size of the map did not change.

**The rule, written before the first test:** keep a change only if the average recall of both projects rises by at least 2 points, and neither project gets worse. "Average recall" is the mean of the results with 10, 20 and 50 files. Neither project may get worse in that mean, or with 10 files.

| Change, tested one at a time | InvenTree | Polar | Decision |
|---|---|---|---|
| A file gains from good files in its folder | +1.0 | +4.3 | **Kept** |
| Then: separate points for words in the path | +1.0 | +6.7 | **Kept** |
| Then: a word that the question repeats counts more | -1.7 | +7.7 | Dropped, because it hurts InvenTree |
| Then: separate points for words in names | -2.3 or worse | -1.0 or worse | Dropped |
| Then: leave out `scripts/` folders | 0 | 0 | Dropped, no effect |
| Then: count "item" and "items" as one word | +2.0 | -3.7 | Dropped, because it hurts Polar |
| More weight for the path or names inside BM25 | 0 or worse | up to +1.7 | Dropped, below 2 points |

- We did not try to recognise generated code. In Polar it has no "do not edit" note, and a rule for folders named `sdk` would only fit Polar.
- Used together, the two kept changes do not depend on one lucky number. A folder share of 0.25 or 0.5, path points from 0.75 to 1.5 times as strong, and 1 to 5 neighbours all pass the rule.
- Folder points alone are fragile. Without path points, they passed with 3 neighbours, but not with 1 or 5.
- **The new scores are probably too good, and we do not know by how much.** We tried 36 settings on the same 20 questions that we report here. Only the 20 final questions, used once in phase 30, can show the real gain.

## First real AI test (phase 24)

Measured on 25 December 2026 with Claude Opus 5.6, through `claude -p` and a Pro plan. To save usage, each tool got only the first 5 practice questions of each project.

| | Files found (recall) | Right guesses (precision) | Time | Estimated cost |
|---|---|---|---|---|
| **InvenTree** | | | | |
| Word search, 10 files | 76% | 32% | 0.1 s | $0 |
| Our agent | 81% | 81% | 20 s | $0.79 |
| Claude Code alone | 77% | 89% | 16 s | $0.21 |
| **Polar** | | | | |
| Word search, 10 files | 47% | 18% | 0.2 s | $0 |
| Our agent | 98% | 59% | 27 s | $0.93 |
| Claude Code alone | 93% | 84% | 22 s | $0.38 |

Time and cost are for one question. The cost is what the API would ask. On a Pro plan it uses your limits instead.

**Result: our agent does not beat Claude Code alone.** On each project it found more files in 1 of the 5 questions, and never fewer. But it named more wrong files in 6 of the 10 questions, and cost 2.5 to 4 times as much. 5 questions per project show a direction, not proof.

- **Why it costs more (a guess, not tested):** our agent sends everything it has seen again on every turn. Claude Code reads code itself and can reuse what was sent before.
- **Claude Code alone is strong.** It finds most files without a map, so a map must bring something extra: the missing files, less cost or less time.
- **The test is fair in one more way now.** We asked Claude Code to read files outside its folder, and it was refused every time. So it cannot find the answers on the disk.

## Claude Code with our map (phase 25)

Measured on 25 December 2026 with the same model, questions and time limit as phase 24. The planned difference is our MCP server and one sentence that tells Claude Code to start with its search. One more thing had to differ: Claude Code's safe mode switches off every MCP server, so we block project instructions and skills with other settings instead. We do not know if this changes the scores.

| | Files found (recall) | Right guesses (precision) | Time | Estimated cost |
|---|---|---|---|---|
| **InvenTree** | | | | |
| Claude Code with our map | 77% | 91% | 18 s | $0.21 |
| Claude Code alone | 77% | 89% | 16 s | $0.21 |
| **Polar** | | | | |
| Claude Code with our map | 93% | 83% | 25 s | $0.36 |
| Claude Code alone | 93% | 84% | 22 s | $0.38 |

**Result: our map did not help.** Recall was the same in all 10 questions. Precision was better in 1 question and worse in 1. Cost was almost the same, but each answer took 2 to 3 seconds longer.

It really used the map: once in each of the 10 answers, then it read the code itself. With only 5 questions per project, a real difference could stay hidden.

**What this means:** in this small test, neither our agent nor our map beat Claude Code alone at finding files. So we stopped, as planned, and changed direction. "Better at predicting files" is not a reason to use this tool today.

## Design a feature (phase 26)

`design` asks for much more than a list of files. So we checked if the list gets worse. Measured on 25 December 2026 with Claude Opus 5.6 and the first 3 practice questions of each project:

| | Files found (recall) | Right guesses (precision) | Time | Estimated cost |
|---|---|---|---|---|
| **InvenTree** | | | | |
| `design` | 62% | 100% | 42 s | $0.46 |
| Claude Code alone, only a list | 62% | 100% | 15 s | $0.18 |
| **Polar** | | | | |
| `design` | 100% | 71% | 77 s | $0.65 |
| Claude Code alone, only a list | 100% | 73% | 20 s | $0.38 |

**Result: the list was about as good.** `design` found the same share of files in all 6 questions, and was less precise in one. It is 3 to 4 times slower and costs about 2 times as much. These are only 3 questions per project.

- **This says nothing about the quality of the designs.** We have no test for the summary, the risks or the new files. A person must judge them.
- **The first two real designs showed what to fix.** Constants such as `INVENTREE_API_VERSION` were "not confirmed", because the map only knows functions and classes. Now we also look for the word in the file. Boxes for folders made the diagram hard to read, so the folder is now part of each name.

## Where AI fits (phase 27)

`suggest` asks for three AI features that suit the project. Each needs evidence in the code, the simplest way without AI, and a full design. Tried on 25 December 2026 with Claude Opus 5.6, once per project:

| Project | Ideas | Time | Estimated cost |
|---|---|---|---|
| InvenTree | Read supplier quotes into order lines, fill part parameters from a datasheet, suggest parts for unmatched import rows | 123 s | $1.20 |
| Polar | Draft the answer when a customer takes a payment back through the bank, themes in cancellation comments, a usage meter from a plain sentence | 171 s | $1.66 |

**What we checked:** the two suggestion documents and the first two designs name 86 places in the code, such as a function with its line. A separate script compared each one with the file: all 86 were right. This shows that the places are real, not that every sentence about them is true.

**What we do not know:** if the ideas are good. Nobody who knows these products has read them. Showing them to a few developers is the next real test, and no more code can replace it. `docs/feedback.md` is a page for that: one example and five questions.

## Fewer made-up claims, and faster (after phase 27)

Done on 26 December 2026, before the paid phases.

**Made-up claims.** We first looked at the four real documents from phases 26 and 27. The check of places worked, but nothing checked the sentences. One name, `quick_search`, was nowhere in the project. Now each piece of evidence needs a whole line of code, and names in sentences are looked up too. In two new real runs, all 23 quoted lines were found. The first check was too loose, because it accepted part of a line. We made it strict and checked the same 23 again: all were still found. We compared the riskier claims with the code by hand and found no false one. This is a small check by the people who built the tool, so it does not show how often claims are false.

**Speed.** Every question made a new copy of the project, and the first read of new files was slow. Now the copy is kept. This helps from the second question on, and mostly on a large project. The first question is not faster.

| One run each | Copy | Before | After |
|---|---|---|---|
| `design`, Polar, a question about quick search | Ready | 62 s, $0.55 | 43 s, $0.50 |
| `design`, Polar, one practice question | Ready | 79 s, $0.54 | 51 s, $0.52 |
| `design`, InvenTree, one practice question | Ready | 58 s, $0.75 | 56 s, $0.79 |
| `design`, the other 4 practice questions, on average | New | 55 s, $0.52 | 57 s, $0.68 |
| `suggest`, InvenTree | Ready | 123 s, $1.20 | 94 s, $1.06 |
| `suggest`, Polar | Ready | 171 s, $1.66 | 95 s, $1.25 |

**These times are rough.** The same copy step took from 4 to 80 seconds on this computer, because other programs were busy. The AI's own time also changes from run to run. The instructions changed too, so we cannot say how much of the change for `suggest` came from the copy. The higher cost on new copies comes mostly from one question ($0.76, then $1.34). We do not know if that is chance.

**Did the list of files get worse?** We repeated the 6 practice questions from phase 26. `design` found the same share of files in all 6. Precision stayed 100% on InvenTree and went from 71% to 67% on Polar, because of one question. With so few questions, that can be chance.

`docs/how-it-works.md` describes the whole journey of a user, and what is missing.

## The guided start (after phase 27)

Done on 26 December 2026. `start` closes the biggest gap in the journey of a user: before, they had to download a project, scan it, and know which command comes next.

- **It uses the other commands for the real work.** So there is no second version of the logic to test and keep the same.
- **Public GitHub projects only.** A private one needs a login, and we do not want to handle passwords or tokens now.
- **What the review changed.** The first version updated a download in place. A stopped update could mix two versions, and Git still found a login in a `.netrc` file. Now a new version replaces the whole folder, and Git runs without any settings or logins from the computer.
- **The user chooses the AI model.** We have not decided on a default.
- **Tried with one real project:** itsdangerous, a small library with 15 Python files, from the link to a saved design. We have not tried a very large project, and no new user has tried it yet.

## API key and tool calls (phase 28)

Built on 26 December 2026, without spending money. `--api` uses the user's own key instead of Claude Code.

- **Only with `--api`.** Many computers already have a key, sometimes from an employer. Finding one is not a yes to spending money.
- **The official `anthropic` package.** It handles the login, the connection and streaming. It is an optional install, and only loaded for a question, because loading it took 13 seconds on our Windows computer.
- **The provider's own tool calls.** Claude asks for one of three read-only tools, and our code runs it on the same copy of the code. We wrote the loop ourselves, because the one in the package is still a test version, and we want our own limits: requests and time now, and cost in phase 29.
- **No second model.** Anthropic can answer with another model if the first one refuses. We leave this off, because then the user would not get the model they chose.
- **Tested with a pretend API.** It runs on our own computer and answers in the same format. This checks our code, not if the real API accepts our requests.
- **What the review changed.** The time limit did not hold while Claude was thinking, the package tried again by itself after the time was up, and the cost of earlier steps was forgotten after a problem. All three are fixed, each with its own test.

**Still open, because it costs money:**

1. One real question with `design --api`, to see that the real API accepts our requests.
2. `agent --api` against `api-tools`, with a few practice questions. We keep the one that scores better for its cost.

## Which MCP servers and agents we need

- **One MCP server, our own (phase 25).** It has three read-only tools: `search`, `outline` and `connections`. Claude Code can already read files itself. It uses the official `mcp` package, which brings 29 other packages, so it is an optional install.
- **No MCP servers from others.** The product only needs the code and the map. Each extra server is one more thing that could leak private code.
- **No new helper agents now.** The five we have cover building, reviewing, speed, accuracy and documents. Phase 29 adds a `security-checker`.
- **Tool calls by the AI** exist already, in our own loop in `ai/agent.py`. Phase 28 added the provider's own tool calls. A paid test must show which one scores better for its cost.

## Ready for production means

- It beats Claude Code alone on recall in the final test, without lower precision.
- Time and cost for each answer are published next to the accuracy.
- No code is sent without the user knowing, and secrets are found first.
- Every check passes on Linux and Windows, and a security review finds nothing serious.

**Similar research:** [LocAgent](https://arxiv.org/html/2503.09089v1) also uses a code map and AI to find the right files.

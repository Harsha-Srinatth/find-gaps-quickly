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
├── src/find_gaps_quickly/
│   ├── cli.py                 phase 1, finished in 8
│   ├── models.py              phase 3   data shapes
│   ├── scanner.py             phase 4   finds files
│   ├── languages/             phase 5
│   │   ├── base.py                      rules every language follows
│   │   ├── python.py                    first language
│   │   └── python_links.py    phase 7   connects imports to files
│   ├── storage.py             phase 6   only file that uses SQLite
│   ├── engine.py              phase 6   runs the steps in order
│   ├── report.py              phase 8   turns the map into text
│   └── evaluation/            phase 9   the accuracy test
│       ├── features.py                  questions and answers
│       ├── history.py                   gets old code and answers from Git
│       ├── scoring.py         phase 10  calculates the scores
│       ├── score_report.py    phase 10  turns scores into text
│       └── __main__.py                  the commands: prepare and score
├── benchmarks/                phase 9   questions and answers, in two files
└── tests/
    └── sample_repo/           phase 4   tiny fake project

Later: search/, ai/, mcp/, web/
```

## Rules that keep it easy to grow

- `cli.py` stays thin, so a website or MCP server can use the same engine.
- Only `storage.py` talks to the database.
- Each language lives in its own file in `languages/`.
- All AI calls stay in `ai/`.

# Plan: phases 9 to 16

These phases answer the main question: can this tool predict which files a new feature will affect, better than Claude Code alone?

**Main idea:** build the accuracy test before the search. Then every improvement gets a score, and we keep only what helps.

| # | Phase | What we add | Done when | Uses AI | Status |
|---|---|---|---|---|---|
| 9 | Test questions | One open-source repo, and 20 real features already added to it | Each has a description, the code from before, and the files that changed | No | Done |
| 10 | Scoring | Recall, precision, time and cost | Scores match examples worked out by hand | No | Done |
| 11 | Keyword search | Ranks files by matching words, using SQLite's built-in search | We have a first real score | No | Next |
| 12 | Follow the links | Adds files connected to the best matches | We know if it raises the score, and drop it if not | No | |
| 13 | AI adapter | `ask_model()` using a Claude plan | It returns valid answers and handles errors and limits | A little | |
| 14 | AI ranking | AI picks from the search results and explains why | Every file it names really exists | Yes | |
| 15 | Claude Code baseline | The same questions to Claude Code alone | Same questions, code and scoring | Yes | |
| 16 | Comparison | One report of all results, good or bad | We can decide what to do next | No | |

New code goes in `evaluation/`, `search/` and `ai/`.

## Keeping the test fair

- Use 10 features for practice and 10 for the final score. Improve the tool using only the practice features.
- Descriptions must not name the files that changed.
- Give the tool and Claude Code the old code without its later Git history.
- Count new files separately, because the tool cannot find a file that does not exist yet.
- AI models may remember famous projects ([study](https://arxiv.org/html/2506.12286v3)), so prefer recent features.
- 20 features show a direction, not proof. The final published test needs more features and the API.

## The test questions (phase 9)

The repository is [InvenTree](https://github.com/inventree/InvenTree) (MIT licence). It was chosen because it is an active product, not a library, and has many recent features that changed several files.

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

`--final` scores the final questions and shows only totals. Do not use it while improving the tool. The predictions file looks like this, where `seconds` and `cost_usd` may be left out:

```json
{
  "tool": "keyword search",
  "predictions": [
    {"pull_request": 13509, "files": ["src/a.py"], "seconds": 1.2, "cost_usd": 0}
  ]
}
```

## If the tool does not beat Claude Code

Stop after phase 16 and rethink the approach before building a website.

**Similar research:** [LocAgent](https://arxiv.org/html/2503.09089v1) also uses a code map and AI to find the right files.

## After phase 16

Three AI feature suggestions, each with a before-and-after diagram and the affected files.

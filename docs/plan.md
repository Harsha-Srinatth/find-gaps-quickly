# Plan: the first 8 phases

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
│   └── report.py              phase 8   turns the map into text
└── tests/
    └── sample_repo/           phase 4   tiny fake project

Later: search/, ai/, evaluation/, mcp/, web/
```

## Rules that keep it easy to grow

- `cli.py` stays thin, so a website or MCP server can use the same engine.
- Only `storage.py` talks to the database.
- Each language lives in its own file in `languages/`.
- All AI calls stay in `ai/`.

## After phase 8

Next: search, the AI adapter, then the accuracy test. The accuracy test comes before any website, because it shows whether the tool beats Claude Code alone.

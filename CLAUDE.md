# Project Context

Read this first. It explains what this project is, why it exists, what I want from it and the rules to follow. Use it as background for everything I ask about this project.

**Project name:** not decided yet
**Owner:** Harsha Srinatth Ryali

## What the project is

A tool that helps teams add AI features to large, existing codebases.

It connects to a code repository with read-only access, maps how the system works today, and answers three questions:

1. **Where could AI be useful in this product?**
2. **What would the system look like after adding it?**
3. **Which files and parts would be affected, and what could break?**

The answer is a clear before-and-after system design, with a short text summary. An approved design can then be passed to a coding agent such as Claude Code.

**In one sentence:** show exactly where a new AI feature fits in an existing codebase, and which files it will affect, before anyone writes code.

## The problem

- Companies have very large codebases that few people fully understand.
- They feel pressure to add AI, but don't know where it belongs in their product.
- They can't easily see what a new feature will change or break.
- AI coding tools often start writing code before the user understands the design.
- Everyone says system design is important, but it is hard to see how a design will change when a feature is added.

## Why I chose this

- It is a real problem that companies face now, not a demo idea.
- Many tools write code or draw diagrams. I want to focus on the decision before the code: where the feature goes and what it affects.
- It fits my experience. Finding the files a feature will affect is a retrieval problem, and I have worked with embeddings, vector search and reranking.
- It lets me show that I can build an AI system and also measure how accurate it is.

## Evidence for the problem

- Developers spent about 58% of their time understanding code, in a field study of 78 professionals. [Source](https://research.monash.edu/en/publications/measuring-program-comprehension-a-large-scale-field-study-with-pr/)
- 38% of respondents in one UK survey said finding suitable AI use cases was a barrier. [Source](https://www.infinitygroup.co.uk/blog/ai-readiness-report-2026/)
- In one test of 114 feature-addition tasks, the best AI system in the paper solved about 39%, and about 19% of tasks that needed changes in several files. These were older models. [Source](https://arxiv.org/html/2603.01814)

This evidence supports the problem. It does not prove that people will pay for this product.

## My goals

**Final goal:** a trusted tool that a team can point at its codebase to see where AI fits, what will change and what the risks are, before writing code.

**Goals that support it:**

- Be measurably better than a general coding agent at one job: predicting which files a new feature will affect.
- Release it free and open source, so people can inspect it and run it on their own machine.
- Get real users and learn from their feedback.
- Make it a strong project for my resume and for AI engineer or full-stack AI roles.
- Consider a startup only if people keep coming back to use it.

## Who it is for

- **Main users:** tech leads, software architects and developers working on existing codebases.
- **Also useful for:** product managers and CTOs who need to understand a change without reading code.

## What the user does and gets

1. Connects a repository.
2. Sees a map of the current system: services, modules, data and dependencies.
3. Asks, for example, "Where could AI help here?" or "What happens if we add this feature?"
4. Gets suggestions. Each one includes:
   - why it fits this product
   - a before-and-after diagram
   - the affected files and components
   - the risks and open questions
   - a short summary in simple language
5. Passes the chosen design to a coding agent.

## Main parts

- **Engine:** reads the code and builds a map of its structure and dependencies.
- **Visual interface:** shows the current system, the proposed change, the affected parts and the risks.
- **Agent connection:** shares the approved design with coding agents through MCP (Model Context Protocol).

## Current scope

**Included**

- One programming language: Python
- One medium-sized open-source repository
- Three AI feature suggestions, each with a before-and-after diagram and affected files

**Not included**

- General bug finding and code review, because many tools already do this
- Writing the feature code, because coding agents already do this
- Predicting exact future speed, cost or load from code alone

## Accuracy

Accuracy is the main reason someone would choose this tool, so it must be measured and never assumed.

**How it is measured**

- Take real features that were already added to open-source projects.
- Give the tool the code from before each feature was added.
- Ask which files need to change.
- Compare its answer with the files that really changed.
- Run the same test with Claude Code alone as the baseline.

**What to report**

- How many of the files that really changed were found (recall)
- How many of the predicted files were correct (precision)
- Time and model cost for each answer

There are practice scores on two projects in `docs/plan.md` (phases 21 to 25). In the first small comparison, our agent was not better than Claude Code alone, and our map did not make Claude Code better. Do not say this tool is more accurate than others until this test shows it.

## Scalability

- It should be able to grow from one medium repository to very large codebases.
- Never depend on sending the whole codebase to the model. Find the relevant parts first.
- When code changes, update only the parts of the map that changed.
- Keep language support separate from the core, so more languages can be added.
- Keep the AI model replaceable, so the product does not depend on one provider.

## Efficiency

- Use normal code analysis for facts such as imports and calls. Use the AI model for reasoning and explanation.
- Reuse earlier results instead of analysing the same code again.
- Send the model only the context it needs, to reduce cost and waiting time.
- Track time and cost along with accuracy. A slow or expensive answer is also a problem.

## Trust and privacy

- Access to the repository is read-only.
- The tool should be able to run on the user's own machine or servers.
- Tell the user clearly if any code is sent to an outside AI model.
- Link every claim about the code to the real file.
- Clearly label guesses as guesses.
- If the tool is not sure, it must say so.

## Similar products

Checked in December 2026 with a limited search. Check again before relying on this list.

| Product | What it does |
|---|---|
| Bito AI Architect | Closest competitor. Turns tickets into technical plans using codebase knowledge |
| CAST Imaging | Maps large enterprise systems and their dependencies |
| DeepWiki, Google Code Wiki | Explain and document existing repositories |
| Floorplan | Open-source interactive map of a codebase, with basic health checks |
| Eraser | Creates technical diagrams from text or code |
| Kiro | Writes requirements and design before code |
| Zalcro, InfraSketch | Turn an app idea into a system design |
| [LocAgent](https://arxiv.org/html/2503.09089v1) | Research project. Uses a code map and AI to find the files to change |

**What should make this project different:** it focuses on where AI fits in an existing product, shows the change before and after, and publishes its measured accuracy. I did not find a product focused on exactly this, but that does not prove none exists.

## Known risks

- Large companies could add the same feature to their tools.
- Companies may not trust a new tool with private code.
- Diagrams alone are easy to copy and may not be enough reason to use it.
- The tool will probably use the same AI models as its competitors, so its advantage must come from better context, checking and focus.

## Rules for this project

- This is an independent personal project. Never use code, data, accounts or equipment from my employer.
- Use only code I have permission to use, and follow open-source licences.

## Decisions made

Decided on 23 December 2026.

**Languages:** the tool is written in Python, and Python is the first language it analyses.

| Part | Choice | Why |
|---|---|---|
| Setup and packages | uv | Fast, and one tool for Python versions, environments and packages |
| Reading code | tree-sitter | Supports many languages, so more can be added later |
| Storage | SQLite | One local file, no server, built into Python |
| Interface | Command line first | Tests the main idea before building a UI |
| Tests | pytest | Simple and widely used |
| Code checks | Ruff | One fast tool that finds mistakes and formats code |

**Add later, only when needed:** React for diagrams, FastAPI to connect it, MCP for agents, and embeddings only if tests show they improve accuracy.

**How the tool reaches the AI model**

- Keep all AI calls behind one small adapter. The rest of the code must not know which provider is used.
- During development, use `claude -p` with my own Claude Pro plan. It is only for my own testing, never for other people's requests.
- Before release, add API key support. Each user brings their own key.
- Pro limits are shared with Claude Code, so keep development tests small (5 to 10 questions).
- Run the final published accuracy test through the API, because `claude -p` adds Claude Code's own instructions and tools.
- Never commit an API key or paste one in chat.

**Environment**

- `pyproject.toml` lists the packages we choose, and `uv.lock` records the exact versions.
- `requirements.txt` is generated from `uv.lock`. Never edit it by hand.
- Set up or repair the environment: `uv sync`
- Run something: `uv run <command>`
- Add a package: `uv add <package>`, then regenerate `requirements.txt`:
  `uv export --format requirements-txt --no-hashes --no-emit-project --output-file requirements.txt`
- Before every commit, every check must pass: `uv run python scripts/check.py`. It runs the tests, finds mistakes, checks formatting and checks `uv.lock`. Fix formatting with `uv run ruff format .`
- The GitHub repo is public. Never commit anything private.

**How the map works:** `find-gaps-quickly scan <folder>` saves the map in `.find-gaps-quickly` in the home folder, never inside the scanned project. Increase a reader's `version` when it finds different facts, and `SCHEMA_VERSION` when the tables or the word splitting (`split_words`) change.

**Accuracy test:** uses 20 real features from InvenTree (MIT licence), chosen on 23 December 2026, and 20 from Polar (Apache-2.0), chosen on 24 December 2026. Report each project on its own. Never read or print the answers of the `final` group while improving the tool. The rules are in `docs/plan.md`.

**Guide:** `docs/guide.md` explains every part and how to check it. Update it when a part changes.

**Plan:** the phases and folder structure are in `docs/plan.md`. Work on one phase at a time and update its status there.

## Not decided yet

- Project name (`find-gaps-quickly` in `pyproject.toml` is only a working name)
- Which AI model to use

Ask me before assuming any of these. I am most comfortable with JavaScript, Python, React, Node.js, PostgreSQL, MongoDB, Redis and Docker.

## How I want you to help

- Use simple, clear English.
- Be honest. Tell me when an idea is weak, wrong or already exists.
- Do not invent facts, numbers, users or results.
- Keep suggestions inside the current scope unless I ask to expand it.
- Prefer simple solutions, and explain the reason for important design choices.
- If something here conflicts with my newest message, follow my newest message and tell me what to update in this file.

## Working rules (follow on every task)

### 1. Help me learn, so I never trust code blindly

This is my favourite project and I want to understand everything in it.

- Before writing important code, explain the idea in simple English.
- After writing it, explain how each main part works and link to the file and line.
- Explain any new concept, library or pattern the first time it is used.
- Show me how to check it myself: a command to run, a test, or a value to change and what should happen.
- Say what you tested, what you did not test, and what you are unsure about.
- Work in small steps that I can read and understand.

### 2. Give a summary after every task that changes something

Cover all of these. Keep it short for a small change and detailed for a feature.

1. **What changed:** the files and what is different in each.
2. **Why it changed:** the problem it solves.
3. **Why this approach is best:** the reasons, and its downsides too.
4. **Why not another approach:** the real alternatives and why they were not chosen.
5. **Why it is useful:** what it gives the project or the user.
6. **Design of the feature:** a flow chart or tree that shows it from start to end: input, each step, the files involved and the output.

### 3. Commit and push every time, with no Claude branding

- After each finished and tested piece of work, commit it and push it to my personal GitHub account.
- Never commit secrets, and never push if the tests fail.
- Do not add a Claude logo, emoji, "Generated with Claude Code" line or "Co-Authored-By: Claude" line to commit messages or pull requests.
- Write only a clear message that says what changed and why.

### 4. Check my agents on every task

- At the start of each task, look for agents I created in `.claude/agents/` (this project) and `~/.claude/agents/` (all my projects).
- If one fits the task, run it without waiting for me to ask. This is my standing permission to run them.
- Tell me which agent ran, why, and what it found. Check its result before relying on it.
- If none fits or none exists, continue normally.

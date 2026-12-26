# How it works for a user

This page follows one user from the first step to the result. It shows what they do, what they can ask, what happens inside, and what is still missing.

**In one sentence:** you give the tool a Python project, as a folder or a public GitHub link. It saves a map of the code (its files, functions, and which file uses which), and you get a design that points to real places in your code before anyone writes anything.

**The tool is free.** It has no price and no account of its own. `scan`, `show` and `find` need nothing else. A GitHub link needs Git. The commands with `--ai` need Claude Code and your own Claude login. They count towards the limits of your plan, and you pay for that plan yourself. With `--api`, they use your own API key instead, and you pay for every question.

## The journey

One command leads through the first four steps:

```
uv run find-gaps-quickly start
```

It asks for the project, scans it, and shows a menu. Before anything is sent to an AI, it says so and waits for a yes. It also shows the normal command for each answer, so a user can type it the next time, with `uv run` in front.

```mermaid
flowchart TD
    A["1. Give a folder or a GitHub link"] --> B["2. scan: build the map"]
    B --> C["3. show: see the system today"]
    C --> D{"What do you want to know?"}
    D -->|"Where could AI help?"| E["4a. suggest"]
    D -->|"What changes if we add this?"| F["4b. design"]
    D -->|"Which files, without AI?"| G["4c. find"]
    E --> H["5. Read the document and answer its questions"]
    F --> H
    H --> I["6. Give the design to a coding agent"]
```

| Step | The user does | The user gets | Works today |
|---|---|---|---|
| 1. Connect | Types a folder or a public GitHub link after `start` | The project, downloaded if it was a link | Yes. A private project must be downloaded by hand |
| 2. Map | `scan path/to/project` | The number of files, functions and links, and how many problems to check | Yes, Python only |
| 3. Look around | `show path/to/project` | The most used files and the problems. With `--file`: what one file uses, and what uses it | Yes, as text. No picture of the whole system yet |
| 4a. Ask for ideas | `suggest path/to/project --ai MODEL` | Three AI features, each with evidence, a way without AI, and a design | Yes |
| 4b. Ask about a feature | `design path/to/project "the feature" --ai MODEL` | Before and after diagrams, files to change, what could break, risks and questions | Yes |
| 4c. Ask for files only | `find path/to/project "the feature"` | A ranked list of guesses | Yes, but it misses many files |
| 5. Decide | Reads the document, and answers its open questions | A design the team agrees on | A person does this |
| 6. Build | Saves with `--save FILE`, as a new file outside the project, and gives it to a coding agent | | Yes, by hand |

`start` does steps 1 and 2, and then shows a menu for steps 3 and 4. It can also save the result. To look at one file, use `show --file`. The table shows the command behind each step. Run each command in the folder of this tool, after `uv run find-gaps-quickly`. For `MODEL`, write the name of a Claude model, such as `opus`. With `--api`, write the full name, such as `claude-opus-5-6`. The [README](../README.md) has the full commands and the set-up.

## What a user can ask

| Question | Command | Can we answer it? |
|---|---|---|
| "Where could AI help in this product?" | `suggest` | Yes, with three ideas |
| "What happens if we add refunds?" | `design` | Yes |
| "Which files use `shop/payments.py`?" | `show --file` | Yes, from imports: the lines where one file uses another |
| "Which files may this feature change?" | `find` or `design` | Yes, as guesses |
| "Is there a bug in my code?" | | No, other tools do this |
| "Write the feature for me" | | No, a coding agent does this |
| "How fast or expensive will it be?" | | No, code alone cannot tell |

Describe a feature in one or two sentences, and say who it is for. "Customers can ask for a refund on the order page, and staff must approve it" works better than "refunds".

## What happens inside

```mermaid
flowchart TD
    P["Your project, only read"] --> S["scan: find Python files, read names and imports"]
    S --> M[("The map, on your computer")]
    M --> K["A copy with only the mapped Python files"]
    K --> AI["The AI searches and reads the copy"]
    AI --> C{"Our checks, without AI"}
    M --> C
    AI -->|"ideas, reasons, risks, new files"| G["Shown as a proposal, not checked"]
    C -->|"found in your code"| R["Shown with its file and line"]
    C -->|"not found"| N["Listed under: Could not be confirmed"]
```

1. **`scan` reads, and never runs, your code.** The next scan only analyses files that changed.
2. **The AI sees a copy, not your project.** Files such as `.env` are not in it. The copy stays in `.find-gaps-quickly/copies` in your home folder, so that the next questions about a large project are faster. It is never removed automatically, but you can delete it when no question is running. If a file changed after the last scan, nothing is sent and you are asked to scan again.
3. **The AI's part:** the ideas, the summary, which files to change and how, the new files, the risks and the questions.
4. **Our part:** we look up each file and name, add the line numbers, draw the arrows between existing files, and list the files that import a changed file.

**What leaves your computer:** nothing for `scan`, `show` and `find`. With a GitHub link, Git asks GitHub for that project, without a login. With `--ai`, these go to Anthropic: your question, file names, search results and the code that the AI opens. The tool says so before it starts. You can also connect the map to an AI app (see the README). Then that app sends what it reads to its own provider.

## How we reduce made-up claims

An AI can state something false and sound sure. This is called a hallucination. We cannot remove all of them, but we can catch some kinds:

| What the AI could invent | What we do |
|---|---|
| A file or a function | Look it up in the map |
| Proof for an idea in `suggest` | It must copy a whole line of code. We search for that exact line. If it is not there, the proof moves to "Could not be confirmed" |
| A code name inside a sentence | Look up names such as `refund_rows`, `RefundService` or `refund()` in all mapped files, and list the ones that are nowhere. The sentence itself stays. Plain words such as `refund` are not checked |
| Something it did not check | We tell it to leave it out, or to make it a question |
| **A false sentence about a real line** | **We cannot catch this. Open the line and compare** |

So a document can still be wrong. Open the named lines before you decide.

## What is still missing

This is a proposal. The order is not decided, and feedback should decide it (see [feedback.md](feedback.md)).

| Missing | Why it matters |
|---|---|
| Proof that the designs help | Nobody who knows the example products has judged them. In a small test, the list of files was about as good as that of Claude Code alone, not better |
| Connect a private GitHub project | Today the user must download it. Most companies have private code |
| A picture of the whole system | `show` is only text |
| Finding secrets inside Python files | A password written in the code can be sent with `--ai` |
| A try with a real API key | `--api` uses your own key instead of Claude Code. We only tested it with a pretend API |
| A limit in dollars | With `--api`, a question stops after 40 requests or 10 minutes, but not at an amount of money |
| Other languages, such as JavaScript | Many products have a website that we cannot see |
| A web page | Product managers will not use a terminal |

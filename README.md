<div align="center">

# Patch Pilot

**From bugs to merged, with you in charge.**

An AI coding agent that turns a GitHub issue into a tested, risk-reviewed pull request,
and asks you before anything risky lands.

![Python](https://img.shields.io/badge/python-3.14+-3776AB?logo=python&logoColor=white)
![Node.js](https://img.shields.io/badge/node.js-20.9+-339933?logo=nodedotjs&logoColor=white)
![LangGraph](https://img.shields.io/badge/built%20with-LangGraph-304BFF)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/web%20UI-Next.js%2016-000000?logo=nextdotjs&logoColor=white)

![Patch Pilot: issue in, reviewed PR out](docs/banner.jpg)

</div>

---

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Usage](#usage)
- [Configuration](#configuration)
- [LLM providers](#llm-providers)
- [Safety model](#safety-model)
- [The reviewer agent](#the-reviewer-agent)
- [Project structure](#project-structure)
- [HTTP API](#http-api)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)

---

## What it does

Give Patch Pilot a GitHub issue URL. A small crew of AI agents reads the issue, explores the
repository, and proposes a fix as a set of diffs. Before anything touches the code:

1. A **reviewer agent** scores every diff for risk.
2. **Low-risk diffs** are applied automatically. **Risky diffs pause the run** and wait for
   you to approve or reject them, with the reviewer's notes in front of you.
3. The repository's own **test suite runs in an isolated E2B cloud sandbox**.
4. If tests fail, the coder tries again, using the test output and your feedback.
5. When tests pass, Patch Pilot **opens a draft pull request**, after a final confirmation from you.

The PR description includes the plan, every change with its risk level and who approved it,
the reviewer's notes, and the test results.

**Two ways to use it:**

| Interface | Command | Best for |
|---|---|---|
| **Web UI** | `python web.py` | Reviewing diffs visually, following runs live |
| **Terminal (CLI)** | `python cli.py` | Working in the terminal, scripting |

Both run the same agent pipeline.

### Key features

- **Choose your LLM provider.** Google Gemini, Anthropic Claude, OpenAI, or any OpenAI-compatible
  service (OpenRouter, Groq, DeepSeek, Ollama, …). You supply your own key.
- **A human checkpoint for risky changes.** A rule-based scanner plus an optional LLM second opinion
  decides what needs your eyes. The LLM can only *raise* a risk score, never lower it.
- **Sandboxed tests.** The cloned repository's code runs in a disposable E2B VM, not on your machine.
- **Works with real repositories.** Detects how to install and test Python, Node.js, Go and Rust projects.
- **Resilient to provider outages.** Automatically retries overload and rate-limit errors with backoff,
  then switches to a fallback model if you set one.
- **Safe GitHub access.** Pushes to a fork when you can't push to the repository directly. The token
  is never written into the clone's git config.

---

## How it works

Patch Pilot is a [LangGraph](https://github.com/langchain-ai/langgraph) state machine. Each box is a node.
Only `apply_diffs` writes to disk, and only `create_pr` talks to GitHub with write access.

```mermaid
flowchart LR
    A[ingest] --> B[planner] --> C[explorer] --> D[coder]
    D -- diffs proposed --> E[reviewer]
    D -- no diffs --> H[tester]
    E -- all low risk --> G[apply_diffs]
    E -- needs a human --> F[diff_review<br/>pauses for you]
    F --> G --> H
    H -- tests fail --> D
    H -- tests pass --> I[create_pr<br/>asks you first]
    I --> J([done])
    H -- pass in demo mode,<br/>or out of attempts --> J
```

| Step | What happens |
|---|---|
| **ingest** | Fetches the issue and its comments, clones the repository into `runs/` on a new `agent/issue-<n>-…` branch, and detects the install and test commands. In demo mode, copies the bundled sample project instead. |
| **planner** | Writes a short, numbered plan from the issue and the file tree. |
| **explorer** | Reads the code with `list_dir`, `search_code` and `read_file`, and writes a briefing for the coder. |
| **coder** | Proposes changes with `propose_edit`. Nothing is written yet: every proposal becomes a diff in the review queue. |
| **reviewer** | Scores each diff (see [The reviewer agent](#the-reviewer-agent)) and splits them into auto-approved and needs-a-human. |
| **diff_review** | Pauses the run. You approve or reject each risky diff; rejection reasons go back to the coder. |
| **apply_diffs** | Writes approved diffs to the workspace. |
| **tester** | Runs the install and test commands in the E2B sandbox. On failure, loops back to the coder (up to `MAX_ITERATIONS`, default 4). |
| **create_pr** | Commits, pushes and opens a draft pull request, after you confirm. |

---

## Quick start

### Prerequisites

| Tool | Version | Notes |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | recent | Installs Python 3.14 and the dependencies for you |
| [Node.js](https://nodejs.org) | 20.9+ | Web UI only |
| Git | any | Used to clone repositories and push fixes |

You also need these accounts and keys:

| Key | Needed for | Where to get it |
|---|---|---|
| **LLM API key** | Always | Your provider: [Google AI Studio](https://aistudio.google.com/apikey), [Anthropic Console](https://console.anthropic.com/), [OpenAI](https://platform.openai.com/api-keys), or another service |
| **E2B API key** | Running tests in the sandbox | [e2b.dev](https://e2b.dev) |
| **GitHub token** | Opening pull requests (not needed for the demo) | [GitHub token settings](https://github.com/settings/tokens): a fine-grained token with *Contents* and *Pull requests* read/write, or a classic token with `repo` |

### Install

```bash
git clone https://github.com/TzineF/patch-pilot.git
cd patch-pilot
uv sync
cp .env.example .env      # Windows cmd: copy .env.example .env
```

Open `.env` and fill in at least your LLM provider and key, plus `E2B_API_KEY`.
See [Configuration](#configuration) for every setting.

> **Tip:** You can leave the LLM key out of `.env`. The CLI then asks for it when it starts
> (input hidden), and the web UI has a field for it. Either way, the key is used for that run only.

### Run the demo

The bundled demo is a small library-loans module with two planted bugs and a failing test suite.
It needs no GitHub token.

```bash
python web.py                    # web UI: click "Run the demo"
# or
python cli.py                    # terminal
```

> **Tip:** If your virtual environment isn't activated, prefix commands with `uv run`,
> e.g. `uv run python web.py`.

To try the terminal version without any API keys or calls, run `python cli.py --preview`.

---

## Usage

### Web UI

```bash
python web.py
```

This starts the backend and the web app together, waits until both are ready, then prints one link
(usually **http://localhost:3000**) and opens it in your browser. Logs from both servers appear in the
same terminal, labelled `api │` and `web │`. Press **Ctrl+C** to stop both.

| Option | Effect |
|---|---|
| `--no-browser` | Don't open the browser automatically |
| `--api-port N` | Backend port (default 8000) |
| `--web-port N` | Web UI port (default 3000) |

If a port is taken, the next free one is used and you're told which.
The first run installs the web app's npm packages automatically.

![Patch Pilot web UI: starting a run](docs/web-ui.png)

*The start screen: paste an issue, choose the LLM provider and the review policy.*

![Patch Pilot web UI: a finished run](docs/web-run.png)

*A finished run: every pipeline step, the outcome, and tabs for the reviewer's verdicts, the changes, test results and activity.*

In the web UI:

1. Paste a GitHub issue URL, or leave it empty to run the demo.
2. Choose the LLM provider, and paste an API key if the server's `.env` doesn't have one.
3. Set the review policy: force human review, the highest risk to auto-approve, and the LLM second opinion.
4. Click **Fix this issue**. When the run pauses, review each risky diff and approve or reject it,
   then confirm the pull request.

### Terminal (CLI)

![Patch Pilot in the terminal](docs/cli-banner.png)

```bash
python cli.py --issue https://github.com/<owner>/<repo>/issues/<number>
```

| Option | Effect |
|---|---|
| `--issue URL` | GitHub issue to fix. Without it, the bundled demo runs. |
| `--provider P` | `gemini`, `anthropic`, `openai` or `openai-compatible` |
| `--model ID` | Model for that provider (defaults below) |
| `--base-url URL` | Service URL for `openai-compatible` |
| `--fallback-model ID` | Same-provider model to use if the main one stays overloaded |
| `--thinking-level L` | Gemini only: `minimal`, `low`, `medium`, `high` |
| `--test-command CMD` | Override the detected test command |
| `--install-command CMD` | Override the detected install command |
| `--max-iterations N` | Maximum fix → test attempts |
| `--force-human-review` | Send every diff to you, whatever its risk |
| `--auto-approve-max-risk R` | `none`, `low` or `medium` |
| `--no-llm-reviewer` | Rule-based risk scoring only |
| `--sandbox S` | `e2b` (default) or `local` |
| `--no-pr` | Fix and test, but don't push or open a PR |
| `--ready` | Open the PR as ready for review instead of a draft |
| `--yes-pr` | Skip the confirmation before opening the PR |
| `--preview` | Offline walkthrough: no API calls, no file writes |
| `--debug` | Print the full traceback when a run fails |

When a run fails, the full traceback is also saved to `runs/last-error.txt`.

---

## Configuration

All settings are read from `.env` in the project root. [`.env.example`](.env.example) lists every
setting with comments. CLI options and the web form override them per run.

### LLM

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `anthropic`, `openai` or `openai-compatible` |
| `LLM_API_KEY` | — | Key for `LLM_PROVIDER`. Provider-specific variables also work (see below). |
| `LLM_MODEL` | provider default | Model ID |
| `LLM_BASE_URL` | — | Service URL; required for `openai-compatible` |
| `LLM_FALLBACK_MODEL` | — | Same-provider model to try when the main one stays overloaded |
| `LLM_THINKING_LEVEL` | model default | Gemini only: `minimal`, `low`, `medium`, `high` |
| `LLM_RETRIES` | `6` | Attempts per model on overload / rate-limit errors |
| `LLM_RETRY_MAX_WAIT` | `60` | Longest wait between retries, in seconds |

### Sandbox, GitHub and review policy

| Variable | Default | Description |
|---|---|---|
| `SANDBOX` | `e2b` | `e2b` (isolated cloud VM) or `local` (your machine; trusted code only) |
| `E2B_API_KEY` | — | Required when `SANDBOX=e2b` |
| `GITHUB_TOKEN` | — | Required to push and open pull requests |
| `OPEN_PR` | `true` | Open a pull request when tests pass |
| `PR_DRAFT` | `true` | Open it as a draft |
| `CONFIRM_BEFORE_PR` | `true` | Ask before pushing and opening the PR |
| `FORCE_HUMAN_REVIEW` | `false` | Send every diff to a human, whatever its risk |
| `AUTO_APPROVE_MAX_RISK` | `low` | Highest risk applied without a human: `none`, `low`, `medium` |
| `REVIEWER_USE_LLM` | `true` | Add the LLM's second opinion to the rule-based score |
| `MAX_ITERATIONS` | `4` | Maximum fix → test attempts |
| `RUNS_DIR` | `./runs` | Where repository clones and demo copies are stored |
| `CORS_ORIGINS` | `http://localhost:3000` | Origins allowed to call the API directly (comma-separated) |

---

## LLM providers

| Provider | `LLM_PROVIDER` | Default model | Key variable |
|---|---|---|---|
| Google Gemini | `gemini` | `gemini-3.5-flash` | `LLM_API_KEY` or `GEMINI_API_KEY` / `GOOGLE_API_KEY` |
| Anthropic Claude | `anthropic` | `claude-opus-5-5` | `LLM_API_KEY` or `ANTHROPIC_API_KEY` |
| OpenAI | `openai` | *none, set `LLM_MODEL`* | `LLM_API_KEY` or `OPENAI_API_KEY` |
| OpenAI-compatible | `openai-compatible` | *none, set `LLM_MODEL`* | `LLM_API_KEY` |

**Examples**

```bash
# Anthropic Claude
LLM_PROVIDER=anthropic
LLM_API_KEY=sk-ant-...

# OpenRouter (OpenAI-compatible)
LLM_PROVIDER=openai-compatible
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=<model id from OpenRouter>
LLM_API_KEY=sk-or-...

# Local Ollama (OpenAI-compatible)
LLM_PROVIDER=openai-compatible
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=<a model you have pulled>
LLM_API_KEY=ollama
```

`LLM_API_KEY`, `LLM_MODEL` and `LLM_FALLBACK_MODEL` apply only to `LLM_PROVIDER`. If a run picks a
different provider (from the CLI or the web form), Patch Pilot uses that provider's own variables,
so a key is never sent to the wrong provider.

> The agents rely on tool calling. Choose a model that supports it well; small local models
> may struggle with the multi-step tool loop.

---

## Safety model

Patch Pilot runs untrusted code and gives an LLM write access to a repository, so it is
built with layered guardrails:

| Guardrail | How |
|---|---|
| **No direct writes by the LLM** | The coder can only *propose* edits. Only the `apply_diffs` step writes files, and only after approval. |
| **Human checkpoint** | Risky diffs pause the run. You can force review of every diff with `FORCE_HUMAN_REVIEW=true`. |
| **Reviewer can't be talked down** | The rule-based score is a floor: the LLM's opinion can raise the risk, never lower it, so a prompt-injected diff can't argue its way into auto-approval. |
| **Untrusted issue text is fenced** | Issue bodies and comments are wrapped and labelled as third-party data, not instructions. |
| **Path containment** | File tools reject paths that escape the workspace. |
| **Sandboxed execution** | Install and test commands run in a fresh E2B VM that is destroyed afterwards. `SANDBOX=local` is opt-in and meant for trusted code only. |
| **Token hygiene** | The GitHub token is passed per git command as an HTTP header, never stored in the clone. API keys are never written to disk, logs, or API responses. |
| **Draft PRs and a final confirmation** | By default, PRs open as drafts and you confirm before anything is pushed. A human should still review before merging. |

---

## The reviewer agent

Every proposed diff gets a risk level from deterministic rules, optionally raised by an LLM review.

| Signal | Points |
|---|---|
| Change of more than 80 lines / more than 20 lines | +2 / +1 |
| Sensitive path: auth/security, secrets, `.env`, config, CI workflows, Docker/Make, migrations, dependency manifests, lockfiles | +3 |
| Risky added code, each: `eval`/`exec`, shell commands, file deletion, disabled TLS checks, hard-coded secrets, unsafe deserialization, permission changes, new network calls | +2 |
| Deletes a whole file | +4 |
| Mostly deletions | +1 |
| Edits a test file | +2 |
| No test appears to cover the file | +1 |
| Part of a wide change (more than 3 files) | +1 |

**4+ points = high**, **2–3 = medium**, **0–1 = low**. Diffs at or below `AUTO_APPROVE_MAX_RISK`
are applied automatically; the rest go to you.

---

## Project structure

```
.
├── web.py              # Starts the web UI: backend + frontend, one command
├── cli.py              # Terminal interface
├── api.py              # FastAPI backend for the web UI
├── graph.py            # The LangGraph pipeline: nodes, prompts, routing
├── llm.py              # Provider clients and retry/fallback wrapper
├── reviewer.py         # Risk scoring and the auto-approve policy
├── tools.py            # Workspace tools: list, read, search, propose diffs
├── sandbox.py          # Runs tests in E2B (or locally)
├── github_ops.py       # Issues, cloning, command detection, PRs
├── config.py           # Settings from .env
├── banner.py           # Terminal banner
├── demo_data.py        # The bundled demo task
├── sample_workspace/   # Demo project with two planted bugs
├── tests/              # Offline test suite (fake LLM, no network)
├── docs/               # Images for this README
├── runs/               # Working copies created by runs (not committed)
└── web/                # Next.js 16 + Tailwind CSS v4 + shadcn/ui frontend
```

---

## HTTP API

The backend serves a small JSON API, used by the web UI. The web app proxies `/api/*` to it,
so the browser needs no CORS setup.

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Liveness check |
| `GET` | `/api/config` | Defaults, available providers, and which keys are configured (booleans only) |
| `POST` | `/api/runs` | Start a run |
| `GET` | `/api/runs` | List runs |
| `GET` | `/api/runs/{id}` | Run details: status, events, diffs, reviews, test results |
| `POST` | `/api/runs/{id}/resume` | Answer a pause: diff decisions or the PR confirmation |

Interactive API docs are available at `http://localhost:8000/docs` while the backend is running.

To run the two servers separately instead of with `web.py`:

```bash
uv run uvicorn api:app --port 8000     # terminal 1 (don't add --reload, see Troubleshooting)
cd web && npm run dev                  # terminal 2
```

---

## Development

```bash
uv sync                                 # Python dependencies
cd web && npm install                   # frontend dependencies
```

**Tests.** The suite runs fully offline: a scripted fake LLM, the local test runner, and stubbed GitHub calls.

```bash
uv run pytest tests -q
```

Run `pytest tests`, not plain `pytest`: the `runs/` folder contains cloned repositories with their own tests.

**Frontend checks**

```bash
cd web
npx tsc --noEmit
npm run lint
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| *"Can't reach the Patch Pilot API"* in the browser | The backend isn't running. Start everything with `python web.py`. |
| *"No API key for …"* | Set `LLM_API_KEY` (or the provider's own variable) in `.env`, or paste the key into the web form. |
| *"The model stayed overloaded …"* | The provider is busy. Wait and retry, or set `LLM_FALLBACK_MODEL`. |
| *"Could not detect how to run this repo's tests"* | Pass `--test-command` (and `--install-command` if needed). |
| Runs disappear | Runs are kept in memory; restarting the backend clears them. |
| Backend restarts during a run | Don't start uvicorn with `--reload`: runs write files into `runs/`, which triggers a reload. If you need reload while developing, set `RUNS_DIR` to a folder outside the project. |
| A run failed and you need details | See `runs/last-error.txt`, or rerun the CLI with `--debug`. |

---

## Limitations

- **Single user, local use.** There is no authentication and runs are stored in memory. Don't expose
  the backend to the internet as-is.
- **Whole-file edits.** The coder replaces whole files, which suits small and medium files best.
- **Test command detection is best-effort.** Covers Python, Node.js, Go and Rust; override it for anything else.
- **The project's own test suite needs a path without spaces.** A few tests fail if the project folder's
  path contains spaces.

---

<div align="center">

Developed by **Tahmid**

</div>

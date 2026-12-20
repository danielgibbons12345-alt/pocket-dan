# Autonomous agent

A standalone Python agent powered by Claude (`claude-opus-5-5`). You give it a goal and it keeps working on its own until the job is finished. It plans the work, runs shell commands, creates and edits files, searches and reads the web, tests its own results and fixes what fails. When it's done it writes a final report.

## Setup

```bash
cd agent
pip install -r requirements.txt
ant auth login              # or: export ANTHROPIC_API_KEY=sk-ant-...
```

## Run

```bash
python agent.py "Write a Python script that downloads today's weather for London and saves it as CSV, with tests"
python agent.py --workspace ~/projects/site "Find and fix the broken links in this website"
python agent.py --approve "Tidy this folder"     # asks you before each shell command
```

| Option | Default | Meaning |
|---|---|---|
| `--workspace` | `./workspace` | The only folder the agent may read, write and run commands in |
| `--max-turns` | 60 | Safety cap on how many steps it may take |
| `--effort` | high | How hard Claude thinks: low, medium, high, xhigh or max |
| `--approve` | off | Ask before running each shell command |

Every run is logged to `<workspace>/.agent_logs/`.

## Run it sandboxed (recommended)

The shell tool runs **real commands**. Some dangerous ones are always refused, such as `sudo`, `rm -rf /` and disk formatting. The file editor can't leave the workspace. Even so, for fully unattended runs, use the container:

```bash
docker build -t claude-agent .
docker run --rm -it -e ANTHROPIC_API_KEY -v "$PWD/workspace:/work" claude-agent "your goal here"
```

## How it works

- A manual agent loop on the Claude Messages API. Claude chooses its tools, the script runs them, and the loop repeats until Claude stops calling tools.
- Tools: bash (a persistent shell), the text editor, web search and web fetch. Web search and web fetch run on Anthropic's side.
- Adaptive thinking with summaries, so you can watch it reason.
- Prompt caching, to make long runs cheaper.
- Server-side compaction (beta). It summarises old context automatically so long jobs don't run out of room.
- Server-side refusal fallbacks (beta). If the request is declined, it is retried on a fallback model.

Costs are per token: Opus 5.5 is $4 per million input tokens and $20 per million output tokens, plus web search fees. Lower `--effort` or `--max-turns` to spend less.

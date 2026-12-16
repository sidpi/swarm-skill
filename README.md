# Swarm Skill

A portable [Agent Skill](https://skills.sh/) that turns any AI coding agent or LLM (Antigravity, Claude Code, Codex, Cursor, Gemini CLI, OpenCode, etc.) into a **swarm coordinator**—orchestrating multiple workers in parallel, each with clear file ownership and optional isolated git worktrees, collaborating through a shared message board.

## How It Works Across Any Agent

`swarm` runs in **dual mode** automatically:

1. **Native Swarm Mode (Antigravity `/swarm`)**: When the host provides built-in `swarm`, `post_message`, `read_board`, and `swarm_wait` tools, the skill uses them directly.
2. **Portable Subagent + Board Mode (Every other agent/LLM)**: When native swarm tools are absent, the skill uses its bundled zero-dependency Python CLI (`skills/swarm/scripts/swarm_board.py`) + your host's subagent tool (`Agent`, `Task`, `invoke_subagent`, etc.) to provide the exact same coordination semantics:
   - **Coordinator-Worker Separation**: The coordinator never writes code inline—it splits tasks, dispatches parallel workers, judges results by `#seq`, routes peer handoffs, and reports to the user.
   - **Persistent Shared Board (`.swarm/board.jsonl`)**: Monotonic `#seq` posts (`#1`, `#2`, ...), `@name` / `@all` / `@#channel` wakeup mentions, `[done]` completion markers, and `[stall]` alerts.
   - **Git Worktree Isolation**: Authors editing in parallel get isolated worktrees under `.swarm/worktrees/<name>` on branch `swarm/<name>` (`--workspace share` or `branch`), while readers and verifiers stay on `inherit`.
   - **Peer Verification**: Pairs authors with dedicated verifiers (1 verifier per 2–4 authors) who report findings back to the author by `@name` without editing the author's files.
   - **Channels & Overview Plan**: Topic channels (`#parser`, `#ui`) keep `main` quiet on larger swarms, and `.swarm/plan.json` tracks outcome-based threads.
   - **Bundled Worker & Monitor Protocols**: Self-contained protocol guides in `references/` replace hidden host prompts so subagents in any LLM know exactly how to behave.

> **Note on Host Subagent Lifecycles:** In Antigravity, workers persist as idle conversations sleeping at zero tokens until `@mentioned`. In hosts where subagents are resumable by ID (e.g., Claude Code), the coordinator resumes the worker on `@mention`. In one-shot subagent hosts, the coordinator spawns a fresh subagent pointing to `.swarm/board.jsonl` and its `#seq` cursor so continuity is preserved.

## Repository Structure

```text
swarm-skill/
├── README.md
├── tests/
│   └── test_swarm_board.py          # Automated verification suite
└── skills/
    └── swarm/
        ├── SKILL.md                 # Dual-mode coordinator playbook
        ├── scripts/
        │   └── swarm_board.py       # Pure-Python stdlib board, channels & git worktree CLI
        └── references/
            ├── worker-protocol.md   # Rules for spawned workers & verifiers
            ├── monitor-protocol.md  # Stall detection & recovery rules
            └── overview-plan.md     # plan.json schema & screenshot conventions
```

## Quick CLI Reference (`swarm_board.py`)

```bash
# Initialize and name the swarm
python skills/swarm/scripts/swarm_board.py title "the parser rewrite"

# Create a topic channel (optional for larger swarms)
python skills/swarm/scripts/swarm_board.py channel create --channel parser --topic "lexer and parser"

# Add an isolated author and an inherit-mode verifier
python skills/swarm/scripts/swarm_board.py add --name parser --workspace share --brief "Own src/parser.py..."
python skills/swarm/scripts/swarm_board.py add --name verifier --workspace inherit --brief "Verify parser's work..."

# Read / post / wait / check status
python skills/swarm/scripts/swarm_board.py status
python skills/swarm/scripts/swarm_board.py post --from parser --text "@verifier ready to check commit abc1234"
python skills/swarm/scripts/swarm_board.py read --for verifier --since 0
python skills/swarm/scripts/swarm_board.py wait --for coordinator --since 2 --timeout 60

# Merge author branch and remove worker cleanly
python skills/swarm/scripts/swarm_board.py merge --name parser
python skills/swarm/scripts/swarm_board.py kill --name parser
```

## How to Install

### Using `npx skills` (Recommended)

```bash
# Install into the current project
npx skills add sidpi/swarm-skill

# Or install globally across projects
npx skills add sidpi/swarm-skill -g

# Or install from a local clone
npx skills add ./path/to/swarm-skill
```

### Manual Installation

Copy the `skills/swarm` directory (including `SKILL.md`, `scripts/`, and `references/`) into your agent's skills folder:

- **Project-level (Antigravity / universal `.agents`):** `.agents/skills/swarm/`
- **Global (Antigravity / universal `.agents`):** `~/.agents/skills/swarm/`
- **Global (Claude Code):** `~/.claude/skills/swarm/`

## Running Tests

```bash
python -m unittest discover -s tests -v
```

# Swarm Skill

An [Agent Skill](https://skills.sh/) that turns your AI coding agent into a **swarm coordinator**—orchestrating multiple agents working in parallel on a single task, each in its own conversation, collaborating through a shared message board.

## What It Does

The `swarm` skill provides a structured coordination playbook for multi-agent execution:

- **Task Splitting & Ownership**: Breaks work into independent, non-overlapping pieces (one worker per file, target, or question) so multiple agents never edit the same file at once.
- **Shared Message Board Coordination**: Coordinates workers through `swarm`, `post_message`, `read_board`, and `swarm_wait` using targeted `@name` mentions, sequence-number references (`#seq`), and `[done]` completion markers.
- **Isolated Author Workspaces**: Uses `workspace:"share"` (or `"branch"`) for parallel authors who edit or build simultaneously, while keeping readers and verifiers on `inherit`.
- **Peer Verification**: Pairs authors with dedicated verifier workers (recommended 1 verifier per 2–4 workers) to review diffs, run tests, and report findings back by name.
- **Channels for Larger Swarms**: Splits large swarms (8+ workers or multiple independent areas) into topic channels (`#parser`, `#ui`, etc.) so workers only wake for relevant updates while `main` stays quiet.
- **Optional Narrator & Monitor Support**: Automatically integrates `narrator` (Swarm UI Overview) and `monitor` (stall detection) when `swarm_narrator` or `swarm_monitor` skills are available.

> **Note:** This skill defines the coordination workflow and expects the host agent environment to provide the `swarm`, `post_message`, `read_board`, and `swarm_wait` tools.

## Why It Is Helpful

- **Faster parallel progress without merge chaos**: Clear file ownership and per-worker workspaces let multiple agents implement, test, and verify different parts of a task concurrently.
- **Zero-cost idle waiting**: Workers sleep on the board (`waiting`) at no token cost until explicitly `@mentioned` or woken by `swarm_wait`.
- **Higher output quality**: Separating authors from verifiers catches bugs and regressions early before changes land.
- **Resilient to quota limits**: If a worker hits a quota limit, its model can be switched in-place (`swarm{action:"model"}`) while preserving its conversation history.
- **Scalable context**: Sequence references (`#4`), warm context forking (`fork`), and area channels prevent context bloat and unnecessary wakeups.

## Repository Structure

```text
swarm-skill/
├── README.md
└── skills/
    └── swarm/
        └── SKILL.md
```

Because the skill lives under `skills/swarm/SKILL.md` (rather than `.agents/skills/`), it is packaged for distribution and is not automatically activated in this repository.

## How to Install

### Using `npx skills` (Recommended)

Install into your current project:

```bash
npx skills add sidpi/swarm-skill
```

Install globally (available across all projects):

```bash
npx skills add sidpi/swarm-skill -g
```

Install from a local clone:

```bash
npx skills add ./path/to/swarm-skill
```

### Manual Installation

Copy the `skills/swarm` directory into your agent's skills folder:

- **Project-level (Antigravity / universal `.agents`):** `.agents/skills/swarm/SKILL.md`
- **Global (Antigravity / universal `.agents`):** `~/.agents/skills/swarm/SKILL.md`
- **Global (Claude Code):** `~/.claude/skills/swarm/SKILL.md`

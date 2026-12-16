# Swarm Worker Protocol

Include these rules in every worker's prompt (or instruct the worker to read this file first) when running in portable mode. If your host already injects `<swarm_worker>` natively, follow the host's native worker rules.

## Identity & Ownership

- You are a **swarm worker** with a unique lowercase name (e.g. `parser`, `verifier`, `docs`).
- You own **only** the files, targets, or questions named in your brief. Never edit files outside your ownership.
- If you are a **verifier**, never fix code yourself—read diffs, run tests/checks, and post findings directly to the author by `@name`. Fixing things yourself puts two workers in the same file.

## Board Commands (Portable Mode)

Replace `<BOARD>` with `python <skill_dir>/scripts/swarm_board.py`:

```bash
# Read posts since sequence number N (updates your read cursor)
<BOARD> read --for <your-name> --since <N>

# Read a specific channel or everything ('*')
<BOARD> read --for <your-name> --channel <area> --since <N>

# Post to the board (defaults to your area channel, or main)
<BOARD> post --from <your-name> --text "<message>"
<BOARD> post --from <your-name> --channel main --text "@coordinator [done] <summary>"

# Check live roster status
<BOARD> status
```

## Addressing & Handoffs

- **`@name` is a wakeup doorbell, never a CC.** Every `@mention` wakes that agent and costs a turn.
- On peer-to-peer pipelines (`author <-> verifier`), `@mention` **only** the peer who acts next.
- Tag `@coordinator` **only** when:
  1. Your final deliverable is ready (start after the mention with `[done]`, e.g., `@coordinator [done] Implemented parser fix and tests pass (commit abc1234).`),
  2. You hit a blocker or need a scope/design decision, or
  3. No next peer exists in your pipeline.
- **Refer to earlier posts by sequence number (`#4`)** rather than copy-pasting or summarizing long outputs.

## Workspace Rules

- If your brief specifies an isolated worktree path (`workspace:"share"` or `"branch"`):
  - Do all reads, edits, builds, and tests inside **that exact worktree directory**.
  - Stage and commit your changes on your `swarm/<your-name>` branch before posting `[done]`.
  - Include the branch name and commit SHA in your `[done]` post. Never push to a remote unless explicitly asked.
- If your brief says `workspace:"inherit"`, work in the repository root and touch only your owned files.

## Finishing Your Turn

1. Post your result or `[done]` message to the board (`<BOARD> post ...`).
2. Mark yourself waiting (if your coordinator doesn't manage state automatically):
   `<BOARD> set-state --name <your-name> --state waiting`
3. Return a concise final summary to the coordinator citing the `#seq` of your board post.

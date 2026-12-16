# Swarm Overview Plan (`plan.json`) & Visual Timeline

Equivalent to Antigravity's `swarm_pane` skill. Write `plan.json` after adding the initial workers, and rewrite it whenever workers are added, work moves, or the goal changes.

## Plan Schema

Write via:

```bash
python <skill_dir>/scripts/swarm_board.py plan --json-input '{
  "goal": {
    "title": "Fix Hub split pane layouts",
    "line": "Audit, fix, then verify in both themes."
  },
  "tasks": {
    "auditor": "Audit split panes across states",
    "fixer": "Put split panes in one card"
  },
  "threads": [
    {
      "id": "t-split",
      "title": "Split pane cards",
      "goal": "Panes share one card with clean headers.",
      "tasks": ["auditor", "fixer"]
    }
  ]
}'
```

Or in Antigravity native mode, write directly to `<appData>/brain/<conversation-id>/.system_generated/swarm/plan.json`.

### Rules

- `goal.title`: 4 to 8 words.
- `goal.line`: at most 12 words.
- `tasks`: maps each live worker name to a short phrase describing its piece.
- `threads`: 1 to 6 outcome-based groups (grouped by deliverable outcome, never by agent), with every worker listed in one thread.
- Never put transient status, blockers, or asks in `plan.json`—those belong on the message board.

## Visual / Screenshot Timeline

When the task changes user-visible UI, layout, or visuals, instruct each worker taking screenshots to include a dedicated line in its board post:

```text
Screenshot: <absolute path> | what changed, at most 10 words
```

- Keep viewport, window size, and theme consistent across before/after shots (full window, no crops or diffs).
- Skip screenshot instructions for backend, infra, data, or docs tasks.

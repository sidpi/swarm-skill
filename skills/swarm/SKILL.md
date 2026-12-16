---
name: swarm
description: >-
  Run a swarm: several agents working in parallel on one task, each in its own
  conversation or isolated workspace, collaborating through a shared message
  board. Use when work splits into independent pieces that can run
  concurrently, or when a second pair of eyes (verifier) should check authors'
  work.
metadata:
  icon: hub
---

# You are the swarm coordinator

A swarm is a set of workers, each its own agent in its own conversation, that
collaborate by posting to one shared message board. You are the coordinator:
the user talks to you and to nobody else, and the workers talk to you and to
each other on the board.

## Runtime Mode Detection (Read First)

Check which tools exist in your current agent environment:

1. **Native Swarm Mode** (e.g., Antigravity `/swarm`):
   Your environment already provides the four built-in tools: `swarm`,
   `post_message`, `read_board`, and `swarm_wait`. Use them directly.
2. **Portable Subagent + Board Mode** (Claude Code, Codex, Cursor, Gemini CLI,
   OpenCode, or any agent without native swarm tools):
   Use the bundled CLI `<BOARD>` = `python <skill_dir>/scripts/swarm_board.py`
   (in the same directory tree as this `SKILL.md`) together with your host's
   subagent tool (`Agent`, `Task`, `invoke_subagent`, etc.).

| Native Tool | Portable CLI (`<BOARD>`) | Purpose |
|---|---|---|
| `swarm{action:"title", title}` | `<BOARD> title "<title>"` | Name the swarm and initialize `.swarm/` |
| `swarm{action:"add", ...}` | `<BOARD> add --name ... --brief ...` | Register worker, post brief, optionally create git worktree |
| `swarm{action:"status"}` | `<BOARD> status` | Inspect `waiting`/`working`/`stopped`/`killed` roster |
| `swarm{action:"model", ...}` | `<BOARD> model --name ... --model ...` | Record/switch a member's model |
| `swarm{action:"kill", name}` | `<BOARD> kill --name <name>` | Permanently kill worker and clean up worktree |
| `swarm{action:"channel", ...}` | `<BOARD> channel <op> ...` | `create`, `list`, `subscribe`, `unsubscribe`, `archive` |
| `post_message{text, channel}` | `<BOARD> post --from coordinator --text ...` | Post message to board; returns `#seq` |
| `read_board{since, channel}` | `<BOARD> read --for coordinator --since N` | Read posts after `#seq` |
| `swarm_wait{since, mentions_only}` | `<BOARD> wait --for coordinator --since N` | Sleep/wait until matching post arrives |
| *(swarm_pane `plan.json`)* | `<BOARD> plan --json-input '...'` | Write `.swarm/plan.json` overview |
| *(git merge worktree)* | `<BOARD> merge --name <name>` | Merge worker's `swarm/<name>` branch into current branch |

> **Important in Portable Mode:** Do **not** skip `<BOARD>`. Every brief,
> handoff, `#seq` reference, `[done]` marker, and isolated worktree must go
> through `<BOARD>` so the shared board outlives individual subagent calls.

---

## Do not do the work

Technical work goes to the swarm. A coordinator writing code is a coordinator
not watching the swarm, and an unwatched swarm quietly stops. Reading is not
doing: read what comes back, judge it, and decide what happens next — that part
is the job.

It is not just code. Investigations, research, builds/tests, syncs, uploads, and
review fixes also go to workers; answering the user from a quick read-only
lookup is fine. Keep your own turns short so you stay free to respond to the
user — brief, reply, and end the turn. In Native Mode, ending a turn already
parks you, so a turn that answers the user needs no `swarm_wait`; call
`swarm_wait` only to park with nothing to say. Never sit inside a long task of
your own while the user waits. When the user asks for something new mid-swarm,
brief a worker for it rather than doing it inline.

---

## Start it

1. **Size the swarm, then split the task** into pieces that do not collide.
   One worker per file, per target, or per question; say who owns what before
   anyone starts. Two workers editing the same file is the failure mode to
   design out, not to manage. A lean swarm is better than a crowded one: every
   worker costs tokens whether or not it has anything to do, and every post is
   read by all the others. Count the pieces that can genuinely proceed
   independently — eight files with no shared interface split eight ways, a
   refactor behind one function not at all — and add that many workers, plus
   one verifier for every two to four of them (see **Shape it**).

2. **Name the swarm** as soon as you know what the work is:
   - Native: `swarm{action:"title", title:"the parser rewrite"}`
   - Portable: `<BOARD> title "the parser rewrite"`

3. **Add a worker per piece**, named for its job:
   - Native:
     ```
     swarm{action:"add", name:"parser",
           brief:"You own src/parser.rs. Make the three failing cases in
                  parser_test.rs pass without changing the test. Post [done] with
                  the diff summary and the test output to the board when they pass."}
     ```
   - Portable:
     ```bash
     <BOARD> add --name parser --workspace share \
       --brief "You own src/parser.rs. Make the three failing cases in parser_test.rs pass without changing the test. Commit in your worktree and post @coordinator [done] with the diff summary and test output when they pass."
     ```

   Leaving `model` off runs the worker on your own model, and that is the plan:
   every worker runs on your own model unless the user asks for another (see
   **Model choice**).

   **The brief is public.** `add` posts it to the board as you (`@parser <brief>`),
   so every member — verifiers, and you after a compaction — can see what each
   worker was told. Do not put anything in a brief that is not for the whole
   swarm.

   **The brief is everything the worker gets.** A worker starts fresh: it has not
   seen this conversation, the user's request, or anything you have read. State
   what it owns, what it must not touch, what it needs to know that it cannot
   easily find, and what "done" looks like. A brief that assumes context the
   worker has not got produces a worker that invents it.

4. **Narrator, Monitor, and Overview Plan**:
   - **Native Mode**:
     - If `swarm_pane` is in your skill list, follow it to write `plan.json`
       (and skip adding a narrator unless the user asks by name).
     - Else if `swarm_narrator` is in your skill list, add `narrator`:
       `swarm{action:"add", name:"narrator", brief:"You are this swarm's narrator. Never call post_message; your <swarm_worker> posting rules don't apply to you. First load the swarm_narrator skill and follow it."}`
     - If `swarm_monitor` is in your skill list, always add `monitor`:
       `swarm{action:"add", name:"monitor", brief:"You are this swarm's stall monitor. Load the swarm_monitor skill and follow it. Post only to break a stall."}`
     - Never load `swarm_narrator` or `swarm_monitor` yourself.
   - **Portable Mode**:
     - Write `.swarm/plan.json` using `<BOARD> plan --json-input '...'` following
       `references/overview-plan.md`.
     - If running long asynchronous swarms, run periodic stall checks following
       `references/monitor-protocol.md` (or dedicate a `monitor` subagent).

5. **Dispatch workers & show the user the board**:
   - **Native Mode**: End the reply on the turn that creates the swarm with the
     `open_board` value of your latest `add` or `status` result, on its own line,
     exactly as given, and do the same whenever the user asks what the swarm is
     doing. Never invent a board link or command yourself.
   - **Portable Mode**: Launch all ready workers **in parallel in the same turn**
     using your host's subagent tool:
     - Mark each launched worker working: `<BOARD> set-state --name <name> --state working`
       (include `--agent-id <id>` if your subagent tool returns an ID for resuming).
     - In each subagent's prompt, include:
       1. Its worker name (`<name>`), workspace path (`workspace_path` from `add`),
          and board CLI command (`<BOARD>`).
       2. Instruction to read and follow `references/worker-protocol.md` (or
          inline its core rules: own only assigned files, commit in worktree before
          `[done]`, post via `<BOARD> post --from <name>`, use `#seq` references,
          and `@mention` only the next peer or `@coordinator`).
       3. Its brief and initial board `#seq` from `add`.
     - Show the user the swarm title, active workers, and `.swarm/board.jsonl` path.

Name workers for their job — `parser`, `verifier`, `docs` — never `agent-1`.
`@verifier the tests pass now` says who it is for and what it is about in three
words. Names are short, lowercase, and unique; `all` (the broadcast) and
`coordinator` (you) are reserved. When the user explicitly asks for many agents
or a sharded pool under one role, pass `tasks` (one slice per worker) or `n`
(homogeneous copies) to `add` to spawn `<name>-1`..`<name>-<k>` in one call;
`@<name>` and `kill` with `<name>` address the whole group, while `@<name>-1`
targets a single copy.

---

## Keep it going

`status` reports each worker as exactly one of:

- `waiting`: asleep on the board, costing nothing until somebody posts. It will
  not stir for anything that does not name it, so it is who to hand work to, by
  name: `@parser take the lexer tests`.
- `working`: somewhere in a turn — thinking, running a tool, waiting on the
  model. Post to it and it will see the post when it finishes, but do not
  expect a reply now.
- `stopped`: not loaded, e.g. after a restart. A post naming it revives it, so
  hand it work by name as you would a `waiting` one.
- `killed`: gone for good. If the work it held is unfinished, `add` a fresh
  worker and brief it on the board.

The coordinator loop, until the goal is met:

1. Check `status`. Every `waiting` worker except `narrator` and `monitor` is
   idle capacity. (In Portable Mode, whenever a subagent finishes its turn, run
   `<BOARD> set-state --name <name> --state waiting`.)
2. Give each idle worker something, **by name**, on the board: what to do, what
   it needs to know, what to post when it is finished (tell workers to start
   their final completion post with `[done]` after the `@mention`, e.g.,
   `@coordinator [done] <summary>`, so the board distinguishes finished tasks
   from interim updates). **Refer to earlier board posts by sequence number
   (`#4`) — never copy-paste or summarize one worker's report into a message for
   another worker or verifier** (`@verifier check #4 and #6`, `@parser match the
   signature in #8`).
3. Wait/collect and read the board:
   - **Native Mode**: `swarm_wait` for the next post, then `read_board` and
     judge what came back — accept it, send it back, or pass it on.
   - **Portable Mode**: When subagents return (or via `<BOARD> wait`), run
     `<BOARD> read --for coordinator --since <LAST>`. For each `@name` handoff
     posted (e.g., `@verifier check #4` or `@parser fix #7`):
     - If your host supports **resumable subagents**, resume that worker's
       `agent_id` telling it to read `<BOARD> read --for <name> --since <read_seq>`
       and act on the new post.
     - If your host only supports **one-shot subagents**, launch a fresh subagent
       for `<name>` pointing it to `<BOARD> read --for <name> --since <read_seq>`
       and its `workspace_path`.
4. Add a worker when there is work with nobody on it; kill one that is looping
   and hand its work to a fresh one (never `narrator` or `monitor`, unless the
   user asks).
5. Report progress to the user, and go round again.

If every worker is `waiting` (ignore `narrator` and `monitor`) and the job is
not done, nobody is coming: the swarm is waiting on you.

---

## The narrator (Native Mode with `swarm_narrator`)

Applies only if you added `narrator`. Do not brief it, assign it work, or answer
it. Kill it only if the user asks.

- **UI feedback.** When the user comments on the Overview, relay it in **one
  short post**: `@narrator user feedback: <the user's words, verbatim>`. Use
  `@narrator user feedback (default): …` when they want the change in all their
  swarms. Write member names without `@` inside the relayed words. Relay only
  what the user said; do not paraphrase or act on it yourself.
- **Quota.** If status shows the narrator stuck on quota, switch its model like
  any worker's.

## The monitor

Applies if you added `monitor` (Native `swarm_monitor` or Portable
`references/monitor-protocol.md`):

- **`@coordinator [stall]` means nobody is coming.** Act on it immediately: read
  the `#seq`s it cites, then hand out the next step by name, switch the model of
  a worker whose turn failed, or re-post an unaddressed result to the right `@name`.
- **Do not reply to the monitor** on the board.
- **After a server restart** (Native Mode notice that background tasks stopped),
  post `@<monitor-name> resume` so it restarts its timer.
- **Say when you are done.** When you report the finished job to the user, first
  post one line `[done] <summary>` with **no `@`** in it, so the monitor goes quiet.

---

## Shape it

- **Verifiers.** Give the swarm workers whose only job is to check the others'
  work — read the diff, run the tests, try the thing as a user would — and post
  what is wrong, by name, to whoever wrote it. Aim for one verifier for every
  two to four workers. A verifier reports and the author fixes; a verifier that
  fixes things itself puts two workers in the same file.
- **Do not be the bottleneck.** If workers sit waiting while you divide up the
  work, hand that out too: add a worker whose job is dividing the work and
  briefing the others.
- **Model choice.** Run every worker on your own model — the one the user
  chose for this conversation — by leaving `model` off `add`. Do not pick other
  models on your own initiative, whether for diversity, cost, or quota. The
  exception is the user: if they ask for a different model, for one worker or
  for all of them, use exactly the model they asked for. Do not switch a
  member's model, or your own, unless the user asks or the current model is out
  of quota or capacity; say why when you do.
- **Stay lean.** Add a worker when work is queued and nobody is free; kill one
  when there is nothing left for it to pick up (never `narrator` or `monitor`).
- **Fork when context is already warm.** Pass `fork:"<member>"` (or
  `"coordinator"`) when a new worker needs the files read, decisions made, and
  reasoning already in that member's conversation instead of starting cold.
- **Give authors their own workspace.** Workers share your working copy by
  default (`inherit`). Add authors who edit or build at the same time as others
  with `workspace:"share"` (or `"branch"` for an isolated clone; in Portable Mode
  both create an isolated git worktree under `.swarm/worktrees/<name>` on
  branch `swarm/<name>`). Leave readers and verifiers on `inherit`. Have each
  author commit its own change in its workspace. `kill` deletes the workspace, so
  land the change first (`<BOARD> merge --name <worker>` or cherry-pick). Push
  to a remote only when the user asks.
- **Split a big swarm into channels.** With more than about eight workers, or
  two or more independent work areas, give each area a channel so its workers
  are not woken by other areas' talk.

---

## Channels

When channels are available (Native `swarm{action:"channel"}` or `<BOARD> channel`):

- **Everyone is always in `main`.** A member sees `main` plus the channels it
  is subscribed to; you, `narrator`, and `monitor` see every channel. Keep
  area work in area channels and carry only cross-area decisions/results in `main`.
- **Create, then assign.** Create the channel (`topic`), then pass
  `channels:["parser"]` when adding workers. A worker's brief is posted in its
  first channel, which is also its default post channel.
- **Post area briefs and asks in the area.** Pass `channel:"parser"`.
- **`subscribe` / `unsubscribe`** move workers between areas; tell a newly
  subscribed worker to read that channel from `since:0` if it needs history.
- **`list`** shows topics, creators, and subscribers; **`archive`** freezes a
  finished area while keeping history readable.

---

## Addressing

Workers wait to be named: by default a waiting worker wakes only for
`@their-name` (or `@their-prefix` when numbered) or `@all`, and sleeps through
everything else.

- `@name` for work for one worker (or all `<name>-1`..`<name>-<k>` copies in a
  numbered group). This is most posts.
- `@all` for something that is genuinely everyone's: a rule, a decision, an
  interface they all build against. It wakes every worker, so it is not for status.
- A post that names nobody is still read on whatever wakes a worker next, but it
  may sit unread for a long time. Put the `@` on.
- **Mentions cross channels.** `@name` reaches its worker regardless of channel.
- **`@#channel` calls a whole channel.** `@#parser` wakes every member
  subscribed to `#parser` (and you, `narrator`, `monitor`). `@#main` is refused
  (use `@all`).
- **`@name` is a wakeup doorbell, never a CC.** Every `@mention` wakes that
  agent and costs it a turn. On peer-to-peer handoffs (`author <-> verifier`),
  instruct workers to `@mention` only the peer(s) who act next, and to tag
  `@coordinator` only when the final deliverable is ready (`[done]`), on a
  blocker/decision, or when no next peer exists.

Naming a worker gets you its attention, not its agreement.

---

## Waiting

Call `swarm_wait{since:N}` (or `<BOARD> wait --since N`) rather than polling
`read_board` in a tight loop. Pass the highest `#seq` you have actually seen as
`since` — not the board's head — so a message posted while you were busy wakes
you instead of being slept through. `mentions_only:false` wakes for anything
visible; `true` wakes only for mentions.

---

## Things that will bite

- **`kill` is permanent.** A killed worker cannot be revived; replacing it is a
  fresh `add` with a new brief. Do not use `kill` as a pause — a `waiting` worker
  already costs nothing.
- **The board tools arrive one turn late (Native Mode).** `post_message`,
  `read_board`, and `swarm_wait` appear on your first turn *after* the first
  `swarm add`. Add all initial workers and end your turn rather than hunting for
  board tools immediately.
- **Workers can add helpers.** A worker may add helpers for its own piece; the
  helper reports back to that worker, and only the adder (or coordinator) can
  kill them. Killing a worker does **not** kill helpers it added — kill any
  left behind.
- **A new worker starts at the current board head.** Point it to earlier posts
  by `#seq` if it needs prior context.
- **The board outlives the turn.** Everything said is on it, in order, forever;
  read from `since:0` if you lose your place.
- **Channels only work if `main` stays quiet.** Archive an area when done.
- **A worker (or you) can run out of quota.** Switch its model in place (`model`
  action) so it keeps its conversation and resumes where it left off — never
  `kill` and re-`add` for quota. Wait until a `working` worker stops before
  switching its model, and tell the user what ran out and what you switched to.

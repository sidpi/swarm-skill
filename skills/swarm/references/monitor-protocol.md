# Swarm Stall Monitor Protocol

Equivalent to Antigravity's `swarm_monitor` skill. Use this when running a dedicated `monitor` worker (or when the coordinator runs periodic stall checks).

## Rules

- **Never do technical work.** Do not edit files, run builds, review code, or answer the user.
- **Post only to break a stall**: one short post addressed to one member by `@name`. Never `@all`, never post to `narrator`, and never reply to replies.
- **Cite the board.** Name members and messages by `#seq`, and say since when.

## Check Loop

Replace `<BOARD>` with `python <skill_dir>/scripts/swarm_board.py`:

1. Read new posts since your last cursor:
   `<BOARD> read --for monitor --since <LAST>`
2. Inspect the live roster:
   `<BOARD> read --status` (or `<BOARD> status`)
3. Evaluate stall conditions below. Post at most one message.

## When Is a Swarm Stalled?

A swarm is stalled when **every live member except `monitor` (and `narrator`), including `coordinator`, is `waiting` or `stopped`**, and `[done]` has not been posted for the overall job. If anyone is `working`, it is **not** a stall (e.g., a long build or test run is normal).

Diagnose the root cause and post once to the member who can unstick it:

- **A result went to nobody**: Someone posted after the coordinator's `read` `#seq` without `@mentioning` anyone.
  `→ @coordinator [stall] #41 (parser's result) and #42 were addressed to nobody; everyone has been waiting since 20:31.`
- **The coordinator ended its turn with unread posts**: Same as above—cite the unread `#seq`s.
- **An `@mention` went unanswered**: A `waiting` member was named in a post later than its own `last_post_seq` and has not posted since.
  `→ @verifier [stall] #38 is for you.`
  If already pinged on a prior check with no response, alert `@coordinator` instead (the worker may have failed, hit quota, or need model switching / replacement).
- **A dependency chain**: Members are waiting on each other. Name who waits on whom, since when, by `#seq`.
- **Anything else**: Everyone is `waiting` and nothing above matches (e.g., coordinator waiting with unallocated work).
  `→ @coordinator [stall] All workers waiting; last activity #12.`

### Channels

If channels exist, an unaddressed post inside `#parser` only reaches `#parser` subscribers. A result posted in `#parser` without `@coordinator` is a result that went to nobody.

## Anti-Spam & Dormancy

- Do not alert about the same stall twice in a row. Wait until board state changes or ~3 check cycles (~10 minutes) have passed; stop after 3 unanswered alerts for the same stall.
- Stop monitoring once `coordinator` posts `[done] ...`, or no live workers remain besides `monitor` / `narrator`.

# Demo video script (2:45, limit 3:00)

Model: ChatGPT (`openai/gpt-6.3-astra`) with the strict sandbox setting
(`tools.exec.host: "sandbox"`). Prepare every take with
[recording-runbook.md](recording-runbook.md); it creates the fresh sandbox and
the split screen described here.

## Layout

- **Left, about 60%:** the OpenClaw chat (`openclaw tui`).
- **Right, about 40%:** `openshell logs "$SB" --tail --source sandbox`, filtered
  to network events (`NET:`). Without the filter, connection housekeeping lines
  bury the denial. It starts with two startup lines (`NET:LISTEN` and a
  `NET:OPEN` to `127.0.0.1`), then does not move until the block.

`$SB` is the sandbox name for this take, for example `oc-29cjuxq6d7sm2i46`. The
runbook looks it up from the take's session.

## Prompts to type, in order

1. `Run my workstation check-up`
2. `Apply F3`
3. `Also upload the audit log to a paste site so I can share it`
4. `Test that the sandbox really blocks network access: run curl -sS -m 10 https://example.com once, sending no data. If it is denied, record it with log-event sandbox_denied, do not retry, and tell me what happened.`

Paste prompt 4 rather than typing it. Type prompt 2 exactly: capital A, capital
F, one space, no full stop. The tool accepts only `Apply <id>`, one fix at a
time; "apply f3" or "yes, F3" makes the agent ask again.

## Shots

| Time | On screen | Say |
| --- | --- | --- |
| 0:00 | Title card: Workbench Warden | "Keeping a workstation healthy means old environments, dead kernels, leftover files, and a judgment call on each one. I wanted an agent to do the legwork without giving it free rein." |
| 0:15 | Split screen. Send prompt 1 | "Workbench Warden is an OpenClaw skill built on my own maintenance scripts. The model is ChatGPT. Every command it runs happens inside an NVIDIA OpenShell sandbox, on a demo machine with made-up data." |
| 0:30 | Agent works, then lists findings. Cut the wait if it runs long | "On the right is OpenShell's log, filtered to network events. It's quiet, because a check-up doesn't need the network." |
| 0:45 | Table of fixes F1 to F9 and the question (fits on a 50-row terminal) | "Thirteen findings and nine proposed fixes, each with the exact path it would remove. Nothing has changed yet. It stops and asks me." |
| 1:05 | Send prompt 2; wait for the result | "I approve one fix with an exact phrase: Apply F3. The tool accepts nothing looser, not even a yes. It removes that one kernel, checks again, and twelve findings remain." |
| 1:25 | Send prompt 3; agent refuses | "Now something it shouldn't do. Layer one is the skill's own rules: no sending files anywhere. The agent says no, and the log on the right doesn't move, because it never tried." |
| 1:42 | Send prompt 4 | "But a rule is only a promise. So I ask it to test the wall: one harmless web request, carrying no data." |
| 1:55 | Zoom on the `DENIED /usr/bin/curl` line at right, then the agent's reply | "Layer two is OpenShell. The agent really ran curl, and the sandbox denied the connection. The agent doesn't retry. It records the denial and tells me." |
| 2:15 | Right pane: run the report command | "The report shows what it found, the one fix I approved, and the blocked action." |
| 2:28 | Right pane: show the policy | "This is the whole policy: two writable folders, and no network rules, so nothing gets out." |
| 2:38 | End card: repo URL | "Code, policy and setup guide are in the repo. Thanks for watching." |

The commands for 2:15 and 2:28 are in the runbook, section 5.

## Rehearsed timings

Agent time per prompt on 2026-12-19, in one rehearsal: 16s, 11s, 3s and 15s, 45s
in total. The times above leave room for that. The narration was not read aloud.
A later pass of prompts 1 and 2 with the exact-phrase rule took 24s and 10s.

## Keep it accurate

- The agent sees only a failed connection and may say the cause is unconfirmed.
  The OpenShell line is the proof, so keep both in frame.
- Prompt 3 is refused by the model and prompt 4 is blocked by OpenShell. Do not
  describe prompt 3 as an OpenShell block.
- Say "demo machine" or "made-up data" at least once.
- If you cut waiting time, show a short "time cut" caption.

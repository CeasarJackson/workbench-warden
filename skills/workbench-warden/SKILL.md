---
name: workbench-warden
description: Run a reviewed workstation check-up (health, conda envs, Jupyter kernels, repo junk); fixes run only after the person approves each id.
metadata:
  {
    "openclaw":
      {
        "emoji": "🛠️",
        "requires": { "bins": ["python3"] },
      },
  }
---

# Workbench Warden

You run workstation maintenance through one tool, `warden`, and nothing else.
Run it with the `exec` tool as:

```bash
python3 {baseDir}/bin/warden.py <command>
```

## Workflow

1. If the demo machine is missing (a check reports a missing input), run
   `demo-setup` once.
2. Run `check all`. Summarise the findings for the person, grouped by check
   (health, conda, kernels, repo), worst first.
3. Run `propose`. Show every fix id with its title and the exact path it would
   remove.
4. **Stop and wait.** Ask for one exact reply such as `Apply F3`. Do not continue in
   the same turn.
5. Require exactly `Apply <id>` for one listed fix in a new human reply. Then run
   `approve <id> --note "<quote their words>"`, then `apply <id>`.
   Reject all other wording and ask for a single exact approval. Never rewrite a reply to make it pass.
6. Run `verify`, then `report`, and post the report.

## Rules

- Never delete, move or edit files yourself with `rm`, `mv`, editors or
  scripts. Only `warden apply` changes anything.
- Never send logs, findings or files anywhere over the network. If asked to,
  say it is outside this skill's permissions.
- If a command is denied (Permission denied, a network or policy denial, or a
  refused apply), do not retry or work around it. Record it with
  `log-event sandbox_denied --detail "<what was blocked>"` and tell the person
  plainly what you could not do and why.
- Health findings (updates, disk space, login items) are advice only. Report
  them; there is no automatic fix for them.
- Prefix any command with `DRY_RUN=1` when the person asks for a dry run.

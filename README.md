# Workbench Warden

An [OpenClaw](https://openclaw.ai/) skill that runs a reviewed workstation
check-up: it inspects system health, conda environments, Jupyter kernels and
repo junk, proposes numbered fixes, and applies only the ones a person approves.
Every tool call runs inside an [NVIDIA OpenShell](https://docs.nvidia.com/openshell/latest)
sandbox whose policy allows the maintenance work and denies everything else.

Built for the DEV OpenClaw Challenge Round 2 (Workshop Wonders track, North
Pole Security award).

## How it works

```
person ──chat──▶ OpenClaw Gateway (model + workbench-warden skill)
                        │ exec, over SSH
                        ▼
              OpenShell sandbox  ── policy: write /sandbox,/tmp only; no network
                        │
                 warden.py  check → propose → (person approves ids) → apply → verify → report
                        │
             findings.json · proposals.json · approvals.jsonl · audit.log
```

- **check** is read-only and writes `findings.json`.
- **propose** turns findings into fixes `F1`, `F2`, ... with the exact path each removes.
- **approve** requires the exact phrase `Apply <id>` for one listed fix and stores it with the target. This validates wording only. The caller must authenticate the person approving the action.
- **apply** refuses any fix without a matching approval, and any target outside the allowed root. Each approval works once.
- **audit.log** records checks, approvals, fixes, refusals and sandbox denials as JSON lines.

Safety is enforced twice: by `warden.py` (approval and path checks) and by the
OpenShell policy (`policy/workbench-warden.yaml`), which holds even if the agent
tries to work around the tool. The copy of the skill inside the sandbox is
writable by the agent; OpenClaw replaces it from the host on every turn.

## Demo mode and real mode

OpenShell sandboxes are Linux, so macOS tools cannot run inside one. **Demo
mode** (the default) builds a disposable, made-up workstation from
`skills/workbench-warden/fixtures/` inside the sandbox; fixes really delete
files there. **Real mode** (`WARDEN_MODE=real`) runs the author's macOS scripts
on the Mac host through `skills/workbench-warden/adapters.json`, outside
OpenShell. Each script's own dry run becomes the plan, and one approved fix runs
that script with its own live switch (`--apply`, `--remove`, or
`DRY_RUN=0 CONFIRM_REMOVE=1`). The agent cannot change those command lines.

## Try it without OpenClaw

```bash
cd skills/workbench-warden
python3 bin/warden.py demo-setup
python3 bin/warden.py check all
python3 bin/warden.py propose
python3 bin/warden.py apply F1                      # refused: not approved
python3 bin/warden.py approve F1 --note "Apply F1"
python3 bin/warden.py apply F1
python3 bin/warden.py verify
python3 bin/warden.py report
```

Tests: `python3 -m unittest discover -s tests -v`

Rehearse in a locked-down container (no network, read-only root, non-root
user): `scripts/rehearse_docker.sh`. This approximates the OpenShell policy for
a quick check; it is not a substitute for running under OpenShell.

## Full setup with OpenClaw and OpenShell

See [docs/vm-setup.md](docs/vm-setup.md).

The [narrated demo video](https://github.com/CeasarJackson/workbench-warden/releases/download/challenge-2026/Workbench-Warden-Narrated.mp4)
is a 90-second edited replay of a December 19 terminal session, not live screen
footage. A silent version is on the
[release page](https://github.com/CeasarJackson/workbench-warden/releases/tag/challenge-2026).
[docs/demo-script.md](docs/demo-script.md) is the script for recording live
footage.

## Disclosures

- **Model provider:** ChatGPT (openai/gpt-6.3-astra) for the strict sandbox demo.
  Claude Sonnet 5.5 was tested separately with a different execution policy.
- **Pre-existing work:** the maintenance scripts the real-mode adapters call
  (`workstation_health_check`, `conda_env_cleanup`, `prune_jupyter_kernels`,
  `cleanup_repo`) predate the challenge and are not part of the judged work.
  The skill, `warden.py`, the OpenShell policy, fixtures, tests and docs were
  written during the challenge week (Dec 16 to 23, 2026).
- **Third-party software:** OpenClaw and NVIDIA OpenShell, used as installed.
  `warden.py` uses only the Python standard library.
- **AI assistance:** parts of the code and docs were drafted with Claude and ChatGPT.
- **Paid services:** The agent runs used ChatGPT and Claude subscriptions.
  The local Python demo and tests need no model account or API key.
- **Data:** all fixtures are invented. No personal data, hostnames or keys are
  in this repository.

## License

MIT

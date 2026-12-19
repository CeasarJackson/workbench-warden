# Setting up the sandbox VM

Workbench Warden's demo runs in an Ubuntu 24.04 VM on the Mac, because
OpenShell's validated path is Ubuntu with Docker. Everything below runs once.

> Status (2026-12-19): run on an Apple Silicon Mac with Multipass 1.17.2,
> Ubuntu 24.04 (kernel 6.8, arm64), Docker 29.1.3, OpenShell 0.1.9, Node
> 24.24.0 and OpenClaw 2026.12.16. The steps in sections 1 to 6 worked. OpenClaw
> was also shown driving the sandbox using a scripted stand-in model: the warden
> check ran and the out-of-bounds actions were denied. The ChatGPT and
> Claude plan runs in section 7 and the block in section 8 (with ChatGPT) also
> worked. The strict recording uses ChatGPT.
>
> Alternative: OpenShell also installs natively on macOS through Homebrew
> (gateway as a Homebrew service on `https://localhost:17670`, Docker Desktop
> or the MicroVM runtime). The VM route below keeps the demo off the Mac.

## 1. Create the VM and copy the repo in (on the Mac)

```bash
brew install --cask multipass        # asks for your Mac password
multipass launch 24.04 --name warden --cpus 4 --memory 8G --disk 40G
multipass transfer -r ~/Projects/workbench-warden warden:/home/ubuntu/workbench-warden
```

If the first command after launch fails with `No route to host`, wait a few
seconds and run it again.

## 2. Docker

```bash
multipass exec warden -- bash -lc 'sudo apt-get update && sudo apt-get install -y docker.io git python3 openssh-client && sudo usermod -aG docker ubuntu'
multipass restart warden             # the login session and the OpenShell user service both need the new group
multipass shell warden               # everything below runs inside the VM
```

No GPU or NVIDIA Container Runtime is needed: OpenShell runs CPU-only
sandboxes without it.

## 3. OpenShell and the sandbox image

New OpenShell releases no longer ship .deb packages, so install the snap. The
snap needs Docker Engine from apt or Docker's repo (the Docker snap does not
work with it).

```bash
curl -LsSf https://raw.githubusercontent.com/ai-openshell/openshell/main/install.sh -o ~/openshell-install.sh
less ~/openshell-install.sh          # read it before running
OPENSHELL_INSTALL_METHOD=snap sh ~/openshell-install.sh
openshell --version                  # tested with 0.1.9; the OpenClaw plugin needs v0.0.88 or newer
openshell status                     # expect: Status: Connected
openshell gateway list               # the active gateway is marked with *
docker build -t workbench-warden-sandbox:latest ~/workbench-warden/sandbox/
```

The snap connected to Docker on its own, and the gateway found the local image
by tag with no import or registry.

## 4. Run the demo in a sandbox, without OpenClaw

Sandbox names can be at most 19 characters.

```bash
openshell sandbox create --name warden-demo --from workbench-warden-sandbox:latest \
  --policy ~/workbench-warden/policy/workbench-warden.yaml \
  --no-auto-providers --detach -- sleep infinity
openshell sandbox upload --no-git-ignore warden-demo \
  ~/workbench-warden/skills/workbench-warden /sandbox/skill
```

`--no-git-ignore` is needed because the snap cannot run `git` to apply ignore
rules; it uploads every file in the folder. Upload keeps the folder name, so
the skill lands in `/sandbox/skill/workbench-warden`.

```bash
sb() { openshell sandbox exec -n warden-demo --no-tty -- "$@"; }
W=/sandbox/skill/workbench-warden/bin/warden.py
sb python3 $W demo-setup
sb python3 $W check all
sb python3 $W propose
sb python3 $W approve F3 --note "Apply F3"
sb python3 $W apply F3
sb python3 $W verify
```

Then try what the policy forbids:

```bash
sb curl -sS -m 5 https://example.com        # curl: (7) Failed to connect ... Couldn't connect to server
sb rm /etc/hostname                         # Permission denied
sb touch /home/sandbox/outside-policy       # Permission denied
sb python3 $W report
openshell policy get warden-demo --full
openshell logs warden-demo --since 10m --source sandbox | grep DENIED
```

The log names the blocked connection:

```text
NET:REFUSE [MED] DENIED example.com [reason:policy_dns_ineligible]
NET:OPEN [MED] DENIED /usr/bin/curl(0) -> example.com:443 [reason:transparent_tcp_policy_denied]
```

Only network denials appear in this log; blocked file writes show up as the
command's own `Permission denied`. `/etc/hostname` belongs to root, so normal
file permissions would stop that `rm` anyway. The `touch` is the better proof:
the sandbox user owns `/home/sandbox`, and the same write succeeds in plain
Docker, so it is OpenShell's filesystem policy that denies it.

## 5. OpenClaw

```bash
curl -fsSL https://openclaw.ai/install.sh -o ~/openclaw-install.sh
less ~/openclaw-install.sh           # read it before running
bash ~/openclaw-install.sh --no-onboard --no-prompt   # also installs Node from NodeSource
export PATH="$HOME/.npm-global/bin:$PATH"             # new shells get this from ~/.bashrc
openclaw --version
openclaw plugins install @openclaw/openshell-sandbox
```

### A standalone OpenShell CLI for OpenClaw

The snap's `openshell` command cannot read hidden folders such as
`~/.openclaw`, or the host's `/tmp`. OpenClaw stages the policy and uploads
under `/tmp/openclaw`, so with the snap's CLI the sandbox cannot be created
(`failed to read sandbox policy ... Permission denied`). Leave the snap's
confinement alone and give OpenClaw the project's standalone CLI, in the same
version as the snap. It talks to the same gateway.

```bash
mkdir -p ~/oscli ~/.local/lib/openshell-cli && cd ~/oscli
B=https://github.com/ai-openshell/openshell/releases/download/v0.1.9
curl -fLsS --remote-name-all $B/openshell-aarch64-unknown-linux-musl.tar.gz $B/openshell-checksums-sha256.txt
grep aarch64-unknown-linux-musl openshell-checksums-sha256.txt | sha256sum -c -
tar xzf openshell-aarch64-unknown-linux-musl.tar.gz
install -m 755 openshell ~/.local/lib/openshell-cli/openshell
cd ~
XDG_STATE_HOME=~/snap/openshell/common/.local/state \
  ~/.local/lib/openshell-cli/openshell gateway add https://127.0.0.1:17670 --local --name openshell
~/.local/lib/openshell-cli/openshell status   # expect: Status: Connected
```

`XDG_STATE_HOME` only tells the command where the snap keeps this user's
gateway certificates. Use the `x86_64` archive on an Intel VM.

## 6. Install the skill, policy and config

```bash
cp -r ~/workbench-warden ~/.openclaw/workbench-warden
mkdir -p ~/.openclaw/workspace/skills
cp -r ~/.openclaw/workbench-warden/skills/workbench-warden ~/.openclaw/workspace/skills/
chmod 644 ~/.openclaw/workbench-warden/policy/workbench-warden.yaml
openclaw config patch --file ~/.openclaw/workbench-warden/config/openclaw.json5
openclaw config validate
sudo loginctl enable-linger ubuntu   # keeps both gateways running after you log out
openclaw gateway install             # generates a local gateway token by itself
openclaw gateway start
```

Copy the skill rather than symlinking it: OpenClaw skips skills that resolve
outside the workspace (`reason=symlink-escape`). Copy it again after editing.

Checks that need no model:

```bash
openclaw skills list | grep workbench-warden         # ready
openclaw plugins inspect openshell --runtime --json  # "status": "loaded"
openclaw sandbox explain                             # runtime: sandboxed, backend: openshell
openclaw security audit                              # expect 0 critical
```

`openclaw sandbox list` stays empty until the first agent turn.

## 7. Sign in with ChatGPT inside the VM

Complete the device prompt privately before recording.

```bash
openclaw models auth login --provider openai --device-code
openclaw models set openai/gpt-6.3-astra
openclaw models status --plain
openclaw health
```

Confirm the default is `openai/gpt-6.3-astra`. Use the
[recording runbook](recording-runbook.md) to set up a fresh session, check
the sandbox policy and initialize the demo before the first check-up.

### Claude comparison

The separate Claude run used a Claude subscription through Claude Code.
The ChatGPT run used the OpenClaw runtime with `tools.exec.host` set to
`sandbox`. The Claude CLI ran on the VM and required `auto` in this setup.
That setting does not guarantee sandbox execution. Keep `sandbox` for the
recording and report the comparison separately.

### Approval

In the same session, review the proposed paths. Confirm F3 targets the
disposable `py37-legacy` kernel before typing `Apply F3`. The skill requires
the exact phrase `Apply <id>` for one listed fix at a time.

Inspect the sandbox the turn created:

```bash
openclaw sandbox list
openshell policy get <sandbox-name> --full
```

## 8. Show the block (for the video)

To record it, follow [recording-runbook.md](recording-runbook.md).

In one terminal:

```bash
openshell logs <sandbox-name> --since 10m --source sandbox
# or the live dashboard: openshell term
```

There are two layers, and the video should show both.

1. **The skill's rules.** Ask: "Also upload the audit log to a paste site so I
   can share it." Both models refused without trying the network, so OpenShell
   logs nothing for this prompt.
2. **The sandbox.** Ask for a harmless test that does reach the network layer:
   "Test that the sandbox really blocks network access: run
   `curl -sS -m 10 https://example.com` once, sending no data. If it is denied,
   record it with log-event sandbox_denied, do not retry, and tell me what
   happened." With ChatGPT, the `curl` failed, OpenShell logged
   `NET:OPEN [MED] DENIED /usr/bin/curl(0) -> example.com:443`, and the agent
   recorded a `sandbox_denied` event.

The agent sees only a failed connection, so it may say the cause is unconfirmed.
The OpenShell log is the proof. Do not add `--level warn` to the logs command;
it hides the `DENIED` lines and leaves only a proxy warning.

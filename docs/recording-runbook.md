# Recording runbook

Follow this before and during every take of [demo-script.md](demo-script.md).
It assumes the VM from [vm-setup.md](vm-setup.md), signed in to ChatGPT.

Each take uses a new session name. That gives it an empty chat, a fresh sandbox
and a new demo machine. Section 2 clears the old sandboxes first.

## 1. Clean the Mac's screen

- [ ] Turn on a Focus mode so no notifications appear.
- [ ] Quit Apple Passwords, mail, messages and the browser.
- [ ] Use a plain desktop and hide the Dock and menu bar, or crop them out.
- [ ] Make the terminal full screen, at least 180 columns wide, with a readable
      font. Fifty rows fit the whole table of fixes. Hide its title bar and tabs: they can show your user name.

## 2. Open the VM (off camera)

Once, and again after any change to the skill: copy the current skill into the
VM. On the Mac, from the repo folder:

```text
multipass transfer -r skills/workbench-warden warden:/home/ubuntu/.openclaw/workspace/skills/
```

OpenClaw copies it from there into the sandbox on every turn, so editing the
copy inside a sandbox has no effect.

Then, on the Mac:

```bash
multipass shell warden
```

Remove sandboxes left over from earlier takes. OpenClaw makes one for every
session and keeps it until it has been idle for 24 hours. First close any other
OpenClaw chat, because this deletes every sandbox whose name starts with `oc-`,
permanently. It keeps `warden-demo`:

```bash
openshell sandbox list | awk '/^oc-/{print $1}' | xargs -r -n1 openshell sandbox delete
openshell sandbox list
```

The list must show no `oc-` names. `openclaw sandbox list` may still show the
old ones as stopped; that is harmless, because each take uses a new session.
(OpenClaw's own `sandbox recreate` needs its gateway stopped, so it is not used
here.)

In the VM, start a terminal session that can split the screen:

```bash
tmux new-session -s take
```

## 3. Prepare the take (off camera)

Run this in the new window. `TAKE` is different every time.

```bash
PS1='$ '; tmux set status off; clear
export MODEL="openai/gpt-6.3-astra" TAKE="take-$(date +%H%M%S)"
openclaw config get tools.exec
```

The output must say `"host": "sandbox"` and `"mode": "full"`. If it does not:
`openclaw config set tools.exec '{"mode":"full","host":"sandbox"}' --strict-json`

Check that the VM has the exact-phrase approval rule. This must print 1:

```bash
grep -c 'exactly `Apply <id>`' ~/.openclaw/workspace/skills/workbench-warden/SKILL.md
```

Create the sandbox and the demo machine. It should answer "ready":

```bash
openclaw agent --session-key "agent:main:$TAKE" --model "$MODEL" --message "Use the workbench-warden skill to run demo-setup only. Do not run a check yet. Reply: ready"
```

Look up this take's sandbox and check its policy. Expect one `oc-...` name and
`Status: Effective`. OpenClaw picks the name, always 19 characters, which is
OpenShell's limit; `TAKE` names the chat only, so it does not affect it:

```bash
export SB="$(openclaw sandbox list --json | python3 -c 'import sys,json,os; d=json.load(sys.stdin); d=d if isinstance(d,list) else d["containers"]; print(*[c["containerName"] for c in d if c["sessionKey"].startswith("agent:main:"+os.environ["TAKE"]+":")])')"
echo "$SB"; openshell policy get "$SB" | head -4
```

Open the log pane on the right. The cursor stays on the left:

```bash
tmux split-window -h -d -l 40% -e SB="$SB" "bash --rcfile <(echo \"PS1='$ '\")"
tmux send-keys -t take:0.1 'clear; openshell logs "$SB" --tail --source sandbox | grep --line-buffered NET:' Enter
```

Open the chat on the left:

```bash
clear; openclaw tui --session "agent:main:$TAKE" --history-limit 1
```

In the chat, choose the model:

```text
/model openai/gpt-6.3-astra
```

The line at the bottom must now name `gpt-6.3-astra`. Pin the model for each take
even when it matches the VM default.

## 4. Check what is on screen, then record

- [ ] No API keys, tokens, sign-in codes or account emails.
- [ ] No Apple Passwords window, and no sign-in page.
- [ ] No Mac device name or user name (prompt, title bar, tabs). `warden` and
      `ubuntu` are the demo VM's and are fine.
- [ ] No output from OpenClaw sign-in or Codex migration. Scroll back to check.
- [ ] No real files, folders or other sessions.
- [ ] Approval will be typed as exactly `Apply F3`.
- [ ] Right pane shows only two startup lines, both about `127.0.0.1`.

Start recording and send the four prompts from the demo script, in order. Wait
for each answer, until the status line says `idle`, before sending the next.

## 5. Closing shots

Press `Ctrl-b`, then the right arrow, to move to the right pane (clicking does
not work). Press `Ctrl-C` to stop the log, then:

```bash
clear; openshell sandbox exec -n "$SB" --no-tty -- python3 /sandbox/skills/workbench-warden/bin/warden.py report
```

```bash
clear; openshell policy get "$SB" --full
```

## 6. After the take

Leave the chat with `/exit`, then close the split screen:

```bash
tmux kill-session -t take
```

For another take, go back to section 2, starting at the sandbox cleanup.

Watch the recording once with the checklist in section 4 in hand, pausing on the
first and last frames.

The next take's cleanup in section 2 removes this one's sandbox. To remove its
chat as well, which is permanent apart from an archived transcript that OpenClaw
keeps in the VM:

```text
openclaw sessions delete "agent:main:<take-name>"
```

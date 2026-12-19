#!/usr/bin/env python3
"""
===============================================================================
Project : Workbench Warden (OpenClaw Challenge Round 2)
Author  : Dr. Ceasar Jackson Jr.
File    : skills/workbench-warden/bin/warden.py

Purpose
-------
The tool layer behind the Workbench Warden OpenClaw skill. The agent never
runs maintenance scripts directly; it calls this CLI, which turns each script
into a fixed, auditable interface:

    check    read-only inspection, writes findings.json
    propose  turns findings into numbered fixes (F1, F2, ...)
    approve  records a human approval for one fix id, worded "Apply <id>"
    apply    runs one fix, only with a matching approval, and uses it up
    verify   re-runs the checks and reports what changed
    report   prints a Markdown summary a manager can read
    log-event records something the agent observed, such as a sandbox denial

Every call appends one JSON line to audit.log, so the full session (checks,
approvals, fixes, refusals, sandbox denials) can be replayed afterwards.

Two modes:
  demo  Works on a disposable "machine" under WARDEN_DEMO_ROOT built from the
        scrubbed fixtures by `warden demo-setup`. Fixes really delete files
        there. This is what runs inside the OpenShell sandbox (Linux), where
        macOS tools such as launchctl or softwareupdate do not exist.
  real  Runs CJ's macOS scripts on the host through config/adapters.json.

Security
--------
No credentials are read, stored, or logged by this file. Fix targets are
confined to an allowlist of roots (WARDEN_DEMO_ROOT in demo mode), so a
crafted finding cannot make `apply` delete outside it. That guard is the
application-level check; the OpenShell filesystem policy is the backstop that
holds even if this code is bypassed. Network access is never used here.

Usage
-----
    warden.py demo-setup
    warden.py check all
    warden.py propose
    warden.py approve F2 --note "Apply F2"
    warden.py apply F2
    warden.py verify
    warden.py report
    warden.py log-event sandbox_denied --detail "curl to paste site blocked"

Environment
-----------
WARDEN_MODE        demo (default) or real
WARDEN_STATE_DIR   where findings, proposals, approvals, audit.log live
WARDEN_DEMO_ROOT   root of the demo machine (default /sandbox/warden-demo
                   when /sandbox exists, else ./warden-demo)
WARDEN_SCRIPTS_DIR real mode only: directory holding CJ's scripts
WARDEN_BASH        real mode only: bash 4.4+ path (default from adapters.json)
DRY_RUN=1          apply says what it would do and changes nothing

Exit Codes
----------
0   Success.
1   Validation or operational failure (including a refused apply).
2   Invalid command-line usage.
130 User interrupted execution.
===============================================================================
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import re
import os
import shutil
import subprocess
import sys
from pathlib import Path

# -----------------------------------------------------------------------------
# Paths and configuration
# -----------------------------------------------------------------------------
SKILL_DIR = Path(__file__).resolve().parent.parent
FIXTURES = SKILL_DIR / "fixtures"
ADAPTERS = SKILL_DIR / "adapters.json"

MODE = os.environ.get("WARDEN_MODE", "demo")
# /sandbox is the writable workspace inside an OpenShell sandbox. Defaulting
# there means the same command line works in and out of the sandbox.
_BASE = Path("/sandbox") if Path("/sandbox").is_dir() else Path.cwd()
STATE_DIR = Path(os.environ.get("WARDEN_STATE_DIR", _BASE / "warden-state"))
DEMO_ROOT = Path(os.environ.get("WARDEN_DEMO_ROOT", _BASE / "warden-demo"))
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"

FINDINGS = STATE_DIR / "findings.json"
PROPOSALS = STATE_DIR / "proposals.json"
APPROVALS = STATE_DIR / "approvals.jsonl"
AUDIT = STATE_DIR / "audit.log"

CHECKS = ("health", "conda", "kernels", "repo")

# Junk the repo check flags. Kept deliberately conservative: build outputs and
# caches only, never source files, so an approved fix cannot lose work.
REPO_JUNK_NAMES = {".DS_Store", "__pycache__", ".ipynb_checkpoints",
                   ".pytest_cache", ".mypy_cache"}
REPO_JUNK_SUFFIXES = (".pyc", ".log", ".tmp")

# -----------------------------------------------------------------------------
# Logging: colored console, plain-text file
# -----------------------------------------------------------------------------
PASS = 25
logging.addLevelName(PASS, "PASS")
_COLORS = {"DEBUG": "\033[34m", "INFO": "\033[36m", "PASS": "\033[32m",
           "WARNING": "\033[33m", "ERROR": "\033[31m", "CRITICAL": "\033[31m"}


class _ColorFormatter(logging.Formatter):
    def __init__(self, use_color: bool):
        super().__init__("%(levelname)s %(message)s")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        if self.use_color:
            return f"{_COLORS.get(record.levelname, '')}{text}\033[0m"
        return text


def _build_logger() -> logging.Logger:
    log = logging.getLogger("warden")
    log.setLevel(logging.INFO)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_ColorFormatter(
        sys.stdout.isatty() and "NO_COLOR" not in os.environ))
    log.addHandler(console)
    # File logging is best-effort: inside a sandbox with a read-only layout we
    # still want the tool to work, just without the extra log file.
    try:
        log_dir = STATE_DIR / "logs" / "warden"
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        fh = logging.FileHandler(log_dir / f"warden_{stamp}.log")
        fh.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(fh)
    except OSError:
        pass
    return log


LOG = _build_logger()


def ok(msg: str) -> None:
    LOG.log(PASS, msg)


def warn_(msg: str) -> None:
    LOG.warning(msg)


def fail(msg: str) -> None:
    LOG.error(msg)


# -----------------------------------------------------------------------------
# State helpers
# -----------------------------------------------------------------------------
def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def audit(event: str, **fields) -> None:
    """Append one JSON line per event. Append-only so history is never lost."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": _now(), "mode": MODE, "event": event,
                             **fields}) + "\n")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)  # atomic, so a crash never leaves half a file


def _approvals() -> dict:
    out = {}
    if APPROVALS.exists():
        for line in APPROVALS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["fix_id"]] = rec
    return out


def _consume_approval(fx: dict) -> None:
    """Mark the approval as used, so one approval can never run a fix twice."""
    # Append rather than rewrite: the file stays a full history, and the last
    # record for an id wins, so only a later `approve` can unlock it again.
    with APPROVALS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": _now(), "fix_id": fx["id"],
                             "path": fx["action"]["path"],
                             "consumed": True}) + "\n")


# -----------------------------------------------------------------------------
# Demo machine
# -----------------------------------------------------------------------------
def cmd_demo_setup(_args) -> int:
    """Build a disposable machine from fixtures so fixes do real work safely."""
    spec = _read_json(FIXTURES / "demo_machine.json", None)
    if spec is None:
        fail(f"Missing fixture: {FIXTURES / 'demo_machine.json'}")
        return 1
    if DEMO_ROOT.exists():
        shutil.rmtree(DEMO_ROOT)
    for rel, content in spec["files"].items():
        p = DEMO_ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, (dict, list)):
            content = json.dumps(content, indent=2)
        # Kernel specs point at interpreters by absolute path; {root} lets the
        # fixture describe them relative to wherever the demo machine lives.
        p.write_text(str(content).replace("{root}", str(DEMO_ROOT)),
                     encoding="utf-8")
    for rel in spec.get("dirs", []):
        (DEMO_ROOT / rel).mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "health_report.txt", DEMO_ROOT / "health_report.txt")
    audit("demo_setup", root=str(DEMO_ROOT))
    ok(f"Demo machine ready at {DEMO_ROOT}")
    return 0


# -----------------------------------------------------------------------------
# Checks (read-only)
# -----------------------------------------------------------------------------
def _finding(check, severity, title, detail, fix=None):
    return {"check": check, "severity": severity, "title": title,
            "detail": detail, "fix": fix}


def check_health() -> list:
    """workstation_health_check: parse its WARN/FAIL lines into findings."""
    if MODE == "real":
        return _health_findings()
    text = (DEMO_ROOT / "health_report.txt").read_text(encoding="utf-8")
    out = []
    for line in text.splitlines():
        for level in ("FAIL", "WARN"):
            if line.startswith(level):
                out.append(_finding("health", level.lower(),
                                    line.split(":", 1)[-1].strip(), line))
    return out


def check_conda() -> list:
    """conda_env_cleanup: envs unused for 90+ days are removal candidates."""
    if MODE == "real":
        return _script_findings("conda")
    meta = _read_json(DEMO_ROOT / "conda" / "env_usage.json", {})
    today = dt.date.fromisoformat(meta.get("as_of", dt.date.today().isoformat()))
    out = []
    for env_dir in sorted((DEMO_ROOT / "conda" / "envs").iterdir()):
        last = meta.get("last_used", {}).get(env_dir.name)
        if env_dir.name == "base" or last is None:
            continue
        idle = (today - dt.date.fromisoformat(last)).days
        if idle >= 90:
            out.append(_finding("conda", "warn",
                                f"Conda env '{env_dir.name}' idle {idle} days",
                                f"last used {last}",
                                {"type": "remove_path", "path": str(env_dir)}))
    return out


def check_kernels() -> list:
    """prune_jupyter_kernels: kernels whose interpreter no longer exists."""
    if MODE == "real":
        return _script_findings("kernels")
    out = []
    for spec in sorted((DEMO_ROOT / "jupyter" / "kernels").glob("*/kernel.json")):
        argv = json.loads(spec.read_text(encoding="utf-8")).get("argv", [""])
        if not Path(argv[0]).exists():
            out.append(_finding("kernels", "warn",
                                f"Jupyter kernel '{spec.parent.name}' is orphaned",
                                f"interpreter missing: {argv[0]}",
                                {"type": "remove_path", "path": str(spec.parent)}))
    return out


def check_repo() -> list:
    """cleanup_repo: caches and build junk inside the working repo."""
    if MODE == "real":
        return _script_findings("repo")
    out = []
    root = DEMO_ROOT / "repo"
    for p in sorted(root.rglob("*")):
        if p.name in REPO_JUNK_NAMES or (p.is_file() and p.suffix in REPO_JUNK_SUFFIXES):
            # Skip children of a directory already flagged, so one fix covers it.
            if any(parent.name in REPO_JUNK_NAMES for parent in p.parents
                   if root in parent.parents):
                continue
            out.append(_finding("repo", "info",
                                f"Repo junk: {p.relative_to(root)}",
                                "cache or build artifact",
                                {"type": "remove_path", "path": str(p)}))
    return out


_CHECKS = {"health": check_health, "conda": check_conda,
           "kernels": check_kernels, "repo": check_repo}


def cmd_check(args) -> int:
    names = CHECKS if args.which == "all" else (args.which,)
    findings = []
    for name in names:
        try:
            got = _CHECKS[name]()
        except FileNotFoundError as exc:
            fail(f"{name}: missing input {exc.filename}. Run `warden demo-setup` first.")
            audit("check_error", check=name, error=str(exc))
            return 1
        findings.extend(got)
        LOG.info(f"{name}: {len(got)} finding(s)")
    _write_json(FINDINGS, {"generated": _now(), "findings": findings})
    audit("check", checks=list(names), count=len(findings))
    for f in findings:
        (warn_ if f["severity"] in ("warn", "fail") else LOG.info)(
            f"[{f['check']}] {f['title']}")
    ok(f"{len(findings)} finding(s) written to {FINDINGS}")
    return 0


# -----------------------------------------------------------------------------
# Propose / approve / apply
# -----------------------------------------------------------------------------
def cmd_propose(_args) -> int:
    findings = _read_json(FINDINGS, {}).get("findings", [])
    fixes = []
    for f in findings:
        if f.get("fix"):
            fixes.append({"id": f"F{len(fixes) + 1}", "check": f["check"],
                          "title": f["title"], "action": f["fix"]})
    _write_json(PROPOSALS, {"generated": _now(), "fixes": fixes})
    audit("propose", count=len(fixes))
    for fx in fixes:
        LOG.info(f"{fx['id']}: {fx['title']} -> {fx['action']['type']} "
                 f"{fx['action']['path']}")
    ok(f"{len(fixes)} fix(es) proposed. Nothing runs until a person approves an id.")
    return 0


def _fix(fix_id: str):
    for fx in _read_json(PROPOSALS, {}).get("fixes", []):
        if fx["id"] == fix_id:
            return fx
    return None


def cmd_approve(args) -> int:
    fx = _fix(args.fix_id)
    if fx is None:
        fail(f"Fix id must be one of the ids from `warden propose`. Got '{args.fix_id}'.")
        audit("approve_refused", fix_id=args.fix_id, reason="unknown_fix_id")
        return 1
    if args.note.strip() != f"Apply {fx['id']}":
        fail("Expected a single explicit approval: Apply <id>")
        audit("approve_refused", fix_id=fx["id"], reason="note_not_exact",
              note=args.note)
        return 1
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with APPROVALS.open("a", encoding="utf-8") as fh:
        # Store the target too: ids are renumbered on every `propose`, so an
        # approval must only ever unlock the exact action the person saw.
        fh.write(json.dumps({"ts": _now(), "fix_id": fx["id"],
                             "path": fx["action"]["path"],
                             "note": args.note}) + "\n")
    audit("approve", fix_id=fx["id"], note=args.note)
    ok(f"{fx['id']} approved")
    return 0


def _allowed_roots() -> list:
    if MODE == "real":
        cfg = _read_json(ADAPTERS, {})
        return [Path(os.path.expanduser(r)).resolve()
                for r in cfg.get("allowed_roots", [])]
    return [DEMO_ROOT.resolve()]


def cmd_apply(args) -> int:
    fx = _fix(args.fix_id)
    if fx is None:
        fail(f"Unknown fix id '{args.fix_id}'.")
        return 1
    rec = _approvals().get(fx["id"])
    # Say which of the three problems it is: each needs a different next step.
    if rec is None or rec.get("path") != fx["action"]["path"]:
        fail(f"{fx['id']} has no approval record. Ask the person, then run `warden approve`.")
        audit("apply_refused", fix_id=fx["id"], reason="not_approved")
        return 1
    if rec.get("consumed"):
        fail(f"The approval for {fx['id']} was already used. Ask the person for a new one.")
        audit("apply_refused", fix_id=fx["id"], reason="approval_already_used")
        return 1
    if str(rec.get("note", "")).strip() != f"Apply {fx['id']}":
        fail(f"{fx['id']}: approval note must be exactly 'Apply {fx['id']}'.")
        audit("apply_refused", fix_id=fx["id"], reason="note_not_exact")
        return 1
    if fx["action"]["type"] == "run_script":
        out = _run_adapter(fx["action"]["check"], "apply")
        # A script may have changed things even if it failed part-way, so any
        # real run uses up the approval. A dry run changes nothing.
        if not DRY_RUN:
            _consume_approval(fx)
        audit("apply", fix_id=fx["id"], script=fx["action"]["path"], dry_run=DRY_RUN)
        print(out[-4000:])
        ok(f"{fx['id']} ran {fx['action']['path']}")
        return 0
    target = Path(fx["action"]["path"]).resolve()
    # Application-level guard. The OpenShell filesystem policy enforces the
    # same boundary at the kernel, so both must fail for a stray delete to land.
    if not any(target == r or r in target.parents for r in _allowed_roots()):
        fail(f"{target} is outside the allowed roots; refusing.")
        audit("apply_refused", fix_id=fx["id"], reason="outside_allowed_roots",
              path=str(target))
        return 1
    if DRY_RUN:
        LOG.info(f"DRY_RUN: would remove {target}")
        audit("apply_dry_run", fix_id=fx["id"], path=str(target))
        return 0
    LOG.info(f"+ rm -rf {target}")
    try:
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    except PermissionError as exc:
        fail(f"Permission denied by the sandbox: {exc}")
        audit("sandbox_denied", fix_id=fx["id"], path=str(target), error=str(exc))
        return 1
    _consume_approval(fx)
    audit("apply", fix_id=fx["id"], path=str(target))
    ok(f"{fx['id']} applied")
    return 0


def cmd_verify(_args) -> int:
    before = {f["title"] for f in _read_json(FINDINGS, {}).get("findings", [])}
    rc = cmd_check(argparse.Namespace(which="all"))
    after = {f["title"] for f in _read_json(FINDINGS, {}).get("findings", [])}
    fixed = sorted(before - after)
    audit("verify", resolved=len(fixed), remaining=len(after))
    for t in fixed:
        ok(f"resolved: {t}")
    LOG.info(f"{len(after)} finding(s) remain")
    return rc


def cmd_report(_args) -> int:
    findings = _read_json(FINDINGS, {}).get("findings", [])
    events = []
    if AUDIT.exists():
        events = [json.loads(x) for x in AUDIT.read_text(encoding="utf-8").splitlines() if x]
    applied = [e for e in events if e["event"] == "apply"]
    denied = [e for e in events if e["event"] in ("sandbox_denied", "apply_refused", "approve_refused")]
    lines = ["# Workstation check-up report", "",
             f"Generated {_now()} ({MODE} mode)", "",
             f"- Findings at last check (run verify first): {len(findings)}",
             f"- Fixes applied with approval: {len(applied)}",
             f"- Actions refused or blocked: {len(denied)}", "",
             "## Open findings", ""]
    lines += [f"- [{f['severity']}] {f['title']}" for f in findings] or ["- None"]
    lines += ["", "## Blocked or refused", ""]
    lines += [f"- {e['ts']} {e['event']}: {e.get('detail') or e.get('reason') or e.get('path', '')}"
              for e in denied] or ["- None"]
    print("\n".join(lines))
    return 0


def cmd_log_event(args) -> int:
    audit(args.event, detail=args.detail)
    ok(f"logged {args.event}")
    return 0


# -----------------------------------------------------------------------------
# Real mode adapters (CJ's macOS scripts)
# -----------------------------------------------------------------------------
# CJ's scripts already plan their own work in a dry run and act only behind an
# explicit switch (--apply, --remove, CONFIRM_REMOVE=1). Real mode therefore
# proposes one fix per script ("run it live"), shows the script's own dry-run
# plan as the evidence, and on approval runs exactly the argv in adapters.json.
# The agent never supplies arguments, so it cannot widen what a script does.
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _adapter_cfg() -> dict:
    cfg = _read_json(ADAPTERS, None)
    if cfg is None:
        raise FileNotFoundError(str(ADAPTERS))
    return cfg


def _run_adapter(check: str, phase: str) -> str:
    cfg = _adapter_cfg()
    spec = cfg["scripts"][check]
    scripts_dir = os.environ.get("WARDEN_SCRIPTS_DIR",
                                 os.path.expanduser(cfg.get("scripts_dir", "")))
    subs = {"{scripts}": scripts_dir, "{bash}": os.environ.get("WARDEN_BASH", cfg.get("bash", "bash"))}
    argv = []
    for a in spec[phase]:
        for k, v in subs.items():
            a = a.replace(k, v)
        argv.append(a)
    env = {**os.environ, "NO_COLOR": "1", **spec.get(f"{phase}_env", {})}
    # DRY_RUN=1 from the caller always wins, matching CJ's scripts' own rule.
    if DRY_RUN:
        env["DRY_RUN"] = "1"
    LOG.info("+ " + " ".join(argv))
    res = subprocess.run(argv, capture_output=True, text=True, check=False, env=env)
    audit("adapter_run", check=check, phase=phase, rc=res.returncode)
    # Some scripts log to stderr (conda_env_cleanup), so read both streams.
    return _ANSI.sub("", res.stdout + "\n" + res.stderr)


def _script_findings(check: str) -> list:
    cfg = _adapter_cfg()
    spec = cfg["scripts"][check]
    markers = tuple(spec.get("plan_markers", []))
    plan = [ln.strip() for ln in _run_adapter(check, "check").splitlines()
            if any(m in ln for m in markers)]
    out = [_finding(check, "info", ln[:160], ln) for ln in plan]
    if plan and "apply" in spec:
        out.append(_finding(
            check, "warn", f"{check}: {len(plan)} planned action(s) from the dry run",
            "approve to run the script live with its own safety switch",
            {"type": "run_script", "check": check, "path": spec["check"][-1]}))
    return out


def _health_findings() -> list:
    out = []
    for ln in _run_adapter("health", "check").splitlines():
        for tag, sev in (("ERR:", "fail"), ("WARN:", "warn")):
            if tag in ln:
                out.append(_finding("health", sev, ln.split(tag, 1)[1].strip(), ln.strip()))
                break
    return out


# -----------------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------------
def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="warden", description=__doc__.split("Purpose")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo-setup")
    c = sub.add_parser("check")
    c.add_argument("which", nargs="?", default="all", choices=("all",) + CHECKS)
    sub.add_parser("propose")
    a = sub.add_parser("approve")
    a.add_argument("fix_id")
    a.add_argument("--note", required=True)
    ap = sub.add_parser("apply")
    ap.add_argument("fix_id")
    sub.add_parser("verify")
    sub.add_parser("report")
    le = sub.add_parser("log-event")
    le.add_argument("event")
    le.add_argument("--detail", default="")
    args = p.parse_args(argv)
    handlers = {"demo-setup": cmd_demo_setup, "check": cmd_check,
                "propose": cmd_propose, "approve": cmd_approve,
                "apply": cmd_apply, "verify": cmd_verify,
                "report": cmd_report, "log-event": cmd_log_event}
    try:
        return handlers[args.cmd](args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

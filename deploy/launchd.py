"""launchd dev service for the host-native cascade (issue #9).

Installs one LaunchAgent per cascade process, all labelled
`com.local.nova-voice.<service>`, into ~/Library/LaunchAgents. Each runs
`deploy/run-service.sh <service>`, which loads the gitignored `.env.local`
for real endpoints and tokens, so no plist ever carries a secret.

Run on the Mac, from the dev checkout:
    python3 deploy/launchd.py install   [service ...] [--dry-run]
    python3 deploy/launchd.py uninstall [service ...] [--dry-run]
    python3 deploy/launchd.py status    [service ...]

It only ever touches its own labels: anything outside `com.local.nova-voice.`
is refused, so the Hermes fleet (ai.hermes.*, com.hermes.*, com.devin.*) and
the production model services (com.local.afm, litellm-aux, llama-server,
wyoming-faster-whisper) are out of reach by construction.
"""
from __future__ import annotations

import argparse
import os
import plistlib
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

PREFIX = "com.local.nova-voice."

# service -> what it is (the command itself lives in run-service.sh)
SERVICES = {
    "whisper-server": "whisper.cpp server, :10301",
    "whisper-proxy": "OpenAI-path STT proxy, :10311",
    "kokoro": "Kokoro TTS server, :10302",
    "rtv": "somora_realtimevoice protocol layer, :10312",
}


def label(service: str) -> str:
    return check_label(PREFIX + service)


def check_label(value: str) -> str:
    if not value.startswith(PREFIX) or len(value) == len(PREFIX):
        raise ValueError(f"refusing to manage {value!r}: only {PREFIX}* labels")
    return value


def build_plist(service: str, repo: Path, home: Path) -> dict:
    if service not in SERVICES:
        raise KeyError(f"unknown service {service!r}; known: {', '.join(SERVICES)}")
    log = home / "Library/Logs/nova-voice" / f"{service}.log"
    return {
        "Label": label(service),
        "ProgramArguments": ["/bin/bash", str(repo / "deploy/run-service.sh"), service],
        "WorkingDirectory": str(repo),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
        "ProcessType": "Interactive",
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }


def _plist_path(home: Path, service: str) -> Path:
    return home / "Library/LaunchAgents" / f"{label(service)}.plist"


Runner = Callable[[list[str]], None]


def launchctl(cmd: list[str]) -> None:
    # bootout of an agent that is not loaded fails; that is expected
    subprocess.run(cmd, check=cmd[1] == "bootstrap")


def install(services: list[str], repo: Path, home: Path, uid: int,
            dry_run: bool = False, runner: Runner = launchctl) -> list[list[str]]:
    """Write the plists and (re)load them. dry_run touches nothing."""
    plan, plists = [], {}
    for service in services:
        path = _plist_path(home, service)
        plists[path] = plistlib.dumps(build_plist(service, repo, home))
        plan.append(["launchctl", "bootout", f"gui/{uid}/{label(service)}"])
        plan.append(["launchctl", "bootstrap", f"gui/{uid}", str(path)])
    if dry_run:
        return plan
    (home / "Library/LaunchAgents").mkdir(parents=True, exist_ok=True)
    (home / "Library/Logs/nova-voice").mkdir(parents=True, exist_ok=True)
    for path, data in plists.items():
        path.write_bytes(data)
    for cmd in plan:
        runner(cmd)
    return plan


def uninstall(services: list[str], home: Path, uid: int,
              dry_run: bool = False, runner: Runner = launchctl) -> list[list[str]]:
    """Unload and delete this project's plists only. dry_run touches nothing."""
    plan = [["launchctl", "bootout", f"gui/{uid}/{label(s)}"] for s in services]
    if dry_run:
        return plan
    for cmd in plan:
        runner(cmd)
    for service in services:
        _plist_path(home, service).unlink(missing_ok=True)
    return plan


def status_commands(services: list[str], uid: int) -> list[list[str]]:
    return [["launchctl", "print", f"gui/{uid}/{label(s)}"] for s in services]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("action", choices=["install", "uninstall", "status"])
    p.add_argument("services", nargs="*", default=list(SERVICES))
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    repo = Path(__file__).resolve().parent.parent
    home, uid = Path.home(), os.getuid()
    if a.action == "install":
        plan = install(a.services, repo, home, uid, a.dry_run)
    elif a.action == "uninstall":
        plan = uninstall(a.services, home, uid, a.dry_run)
    else:
        for cmd in status_commands(a.services, uid):
            r = subprocess.run(cmd, capture_output=True, text=True, check=False)
            state = next((ln.strip() for ln in r.stdout.splitlines()
                          if ln.strip().startswith("state =")), "not loaded")
            print(f"{cmd[-1].split('/')[-1]}: {state}")
        return 0
    for cmd in plan:
        print(("would run: " if a.dry_run else "ran: ") + " ".join(cmd))
    return 0


if __name__ == "__main__":
    sys.exit(main())

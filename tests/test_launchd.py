"""launchd dev service (#9): plists for the host-native cascade on the mini."""
import plistlib
from pathlib import Path

import pytest

from deploy import launchd

REPO = Path("/opt/nova-voice-dev")
HOME = Path("/opt/home")


def test_every_service_label_uses_the_nova_prefix():
    for name in launchd.SERVICES:
        assert launchd.label(name).startswith("com.local.nova-voice.")


@pytest.mark.parametrize("bad", ["ai.hermes.gateway", "com.hermes.x", "com.devin.y",
                                 "com.local.afm", "com.local.litellm-aux"])
def test_guard_refuses_labels_outside_the_nova_prefix(bad):
    with pytest.raises(ValueError):
        launchd.check_label(bad)


def test_plist_runs_the_service_wrapper_with_the_service_name():
    p = launchd.build_plist("kokoro", REPO, HOME)
    assert p["Label"] == "com.local.nova-voice.kokoro"
    assert p["ProgramArguments"] == ["/bin/bash", str(REPO / "deploy/run-service.sh"), "kokoro"]
    assert p["WorkingDirectory"] == str(REPO)


def test_plist_restarts_on_crash_and_runs_at_interactive_priority():
    p = launchd.build_plist("rtv", REPO, HOME)
    assert p["RunAtLoad"] is True
    assert p["KeepAlive"] == {"SuccessfulExit": False}
    assert p["ThrottleInterval"] >= 5
    # Interactive keeps the latency path out of background QoS / App Nap
    assert p["ProcessType"] == "Interactive"


def test_plist_logs_under_the_users_library():
    p = launchd.build_plist("whisper-proxy", REPO, HOME)
    assert p["StandardOutPath"] == str(HOME / "Library/Logs/nova-voice/whisper-proxy.log")
    assert p["StandardErrorPath"] == p["StandardOutPath"]


def test_plist_carries_no_secrets_or_endpoints():
    blob = repr(launchd.build_plist("rtv", REPO, HOME))
    for needle in ("TOKEN", "http://", "ws://", "EnvironmentVariables"):
        assert needle not in blob


def test_unknown_service_is_refused():
    with pytest.raises(KeyError):
        launchd.build_plist("llama-server", REPO, HOME)


def test_install_dry_run_touches_nothing(tmp_path):
    ran = []
    plan = launchd.install(["kokoro"], REPO, tmp_path, uid=501, dry_run=True,
                           runner=ran.append)
    assert len(plan) == 2
    assert ran == []
    assert list(tmp_path.iterdir()) == []


def test_install_writes_plists_and_reloads_them(tmp_path):
    agents = tmp_path / "Library/LaunchAgents"
    ran = []
    plan = launchd.install(["kokoro", "rtv"], REPO, tmp_path, uid=501, runner=ran.append)
    assert ran == plan
    assert (tmp_path / "Library/Logs/nova-voice").is_dir()
    files = sorted(f.name for f in agents.iterdir())
    assert files == ["com.local.nova-voice.kokoro.plist", "com.local.nova-voice.rtv.plist"]
    loaded = plistlib.loads((agents / files[0]).read_bytes())
    assert loaded["Label"] == "com.local.nova-voice.kokoro"
    assert plan == [
        ["launchctl", "bootout", "gui/501/com.local.nova-voice.kokoro"],
        ["launchctl", "bootstrap", "gui/501", str(agents / files[0])],
        ["launchctl", "bootout", "gui/501/com.local.nova-voice.rtv"],
        ["launchctl", "bootstrap", "gui/501", str(agents / files[1])],
    ]


def test_uninstall_unloads_and_removes_only_nova_plists(tmp_path):
    agents = tmp_path / "Library/LaunchAgents"
    agents.mkdir(parents=True)
    (agents / "com.local.nova-voice.kokoro.plist").write_bytes(b"x")
    (agents / "ai.hermes.gateway.plist").write_bytes(b"x")
    ran = []
    plan = launchd.uninstall(["kokoro"], tmp_path, uid=501, runner=ran.append)
    assert ran == plan
    assert plan == [["launchctl", "bootout", "gui/501/com.local.nova-voice.kokoro"]]
    assert sorted(f.name for f in agents.iterdir()) == ["ai.hermes.gateway.plist"]


def test_status_plan_reads_only_nova_labels():
    assert launchd.status_commands(["kokoro"], uid=501) == [
        ["launchctl", "print", "gui/501/com.local.nova-voice.kokoro"],
    ]


def test_wrapper_script_knows_every_service():
    script = (Path(__file__).parent.parent / "deploy/run-service.sh").read_text()
    for name in launchd.SERVICES:
        assert f"  {name})" in script
    assert ".env.local" in script

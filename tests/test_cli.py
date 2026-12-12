"""Exercise the CLI and its file protocol without a running app instance."""

import fcntl
import json
import math
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from vroid_cli.rpc import PROTOCOL
from vroid_cli.schema import json_schema
from vroid_cli.session import BRIDGE_LOADED, OUTDATED_INTEROP

SOURCE = Path(__file__).resolve().parent.parent


def run_cli(
    tmp_path: Path,
    *args: str,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    state: bool = True,
    stdin: str | None = None,
    stdout: int | None = None,
    close_stdout: bool = False,
) -> subprocess.CompletedProcess[str]:
    environment = {k: v for k, v in os.environ.items() if k != "VROID_STATE_DIR"}
    # Keep the inherited path, which provides dependencies in the Nix build.
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(SOURCE), environment.get("PYTHONPATH")])
    )
    if state:
        environment["VROID_STATE_DIR"] = str(tmp_path / "state")
    return subprocess.run(
        [sys.executable, "-m", "vroid_cli", *args],
        cwd=cwd or tmp_path,
        env=environment | (env or {}),
        input=stdin,
        text=True,
        stdout=subprocess.PIPE if stdout is None else stdout,
        stderr=subprocess.PIPE,
        preexec_fn=(lambda: os.close(1)) if close_stdout else None,
        timeout=20,
    )


def invoke(
    tmp_path: Path,
    method: str,
    /,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    state: bool = True,
    **fields: Any,
) -> subprocess.CompletedProcess[str]:
    """Run one request against session `test`."""
    request = json.dumps({"method": method} | fields)
    return run_cli(tmp_path, "test", request, env=env, cwd=cwd, state=state)


def write_status(rpc: Path, **fields: Any) -> dict[str, Any]:
    status = {
        "app_instance": "test-instance",
        "protocol": PROTOCOL,
        "heartbeat": time.time() * 1000,
        "main": True,
        "unsaved_changes": False,
    } | fields
    temporary = rpc / "status.tmp"
    temporary.write_text(json.dumps(status))
    temporary.replace(rpc / "status.json")
    return status


PREFERENCES = "wine/drive_c/users/user/AppData/LocalLow/pixiv/VRoid Studio/preferences"


def bridge(tmp_path: Path, *, terms: bool = True, **fields: Any) -> Path:
    """Act as a running bridge. Without `terms`, VRoid has no preferences yet."""
    rpc = tmp_path / "state/test/rpc"
    (rpc / "results").mkdir(parents=True)
    write_status(rpc, **fields)
    if terms:
        (rpc.parent / PREFERENCES).mkdir(parents=True)
        (rpc.parent / PREFERENCES / "editoroption.xml").touch()
    return rpc


@contextmanager
def heartbeats(rpc: Path) -> Generator[None]:
    """Write fresh heartbeats like a running bridge during the block."""
    done = threading.Event()

    def beat() -> None:
        while not done.is_set():
            write_status(rpc)
            done.wait(0.2)

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def fake_framewisp(tmp_path: Path, script: str) -> dict[str, str]:
    """Put a stand-in framewisp on PATH. `script` sees argv as `args`."""
    binary = tmp_path / "bin"
    binary.mkdir(exist_ok=True)
    program = binary / "framewisp"
    program.write_text(
        f"#!{sys.executable}\nimport json, sys, time\nfrom pathlib import Path\n"
        f"args = sys.argv[1:]\n{script}\n"
    )
    program.chmod(0o755)
    return {"PATH": f"{binary}{os.pathsep}{os.environ['PATH']}"}


def running_display(tmp_path: Path) -> dict[str, str]:
    display = tmp_path / "state/test/desktop"
    display.mkdir(parents=True, exist_ok=True)
    (display / "session.json").write_text("{}")
    log = tmp_path / "framewisp.log"
    return fake_framewisp(
        tmp_path,
        f"open({str(log)!r}, 'a').write(args[1] + '\\n')\n"
        "if args[1] == 'stop': Path(args[0], 'session.json').unlink()\n"
        "print(json.dumps({'app': {'running': True}}))",
    )


@contextmanager
def answer(
    rpc: Path,
    reply: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    removal_delay: float = 0,
) -> Generator[list[dict[str, Any]]]:
    """Act as the bridge for requests sent in the block, and any left after it."""
    received: list[dict[str, Any]] = []
    done = threading.Event()

    def peer() -> None:
        request = rpc / "request.json"
        while True:
            if request.exists():
                packet = json.loads(request.read_text())
                received.append(packet)
                response = rpc / "results" / f"{packet['id']}.json"
                response.with_suffix(".tmp").write_text(json.dumps(reply(packet)))
                response.with_suffix(".tmp").replace(response)
                time.sleep(removal_delay)
                request.unlink()
            elif done.is_set():
                return
            else:
                time.sleep(0.01)

    thread = threading.Thread(target=peer, daemon=True)
    thread.start()
    try:
        yield received
    finally:
        done.set()
        thread.join()


def applied(
    rpc: Path,
    packet: dict[str, Any],
    *,
    changed: int,
    discarded: list[str] | None = None,
) -> dict[str, Any]:
    """Answer an apply as the bridge does, after writing its undo file first."""
    undo = rpc / "undo" / f"{packet['id']}.json"
    undo.parent.mkdir(exist_ok=True)
    undo.write_text('{"method": "apply"}')
    result = {"changed": changed, "discarded": discarded or []}
    return {"ok": True, "result": result, "error": None}


APPLY = '{"method": "apply", "Body": {"Whole Body": {"Head Size": %s}}}'


def test_nonfinite_values_are_refused_without_state(tmp_path: Path) -> None:
    # R-EDIT-2
    for value in ["NaN", "Infinity", "-Infinity", "1e999", "[0.5, NaN]"]:
        result = run_cli(tmp_path, "test", APPLY % value)
        assert result.returncode == 2
        assert "Body.Whole Body.Head Size" in result.stderr
        assert "finite" in result.stderr
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize(
    "entry",
    [
        '"position": [0, NaN, 0]',
        '"rotation": [0, 0, 0, Infinity]',
        '"rotation": {"degrees": [0, NaN, 0]}',
        '"scale": [1, 1e999, 1]',
        '"Ear Size (Bigger)": NaN',
    ],
)
def test_non_finite_accessory_values_are_refused_without_state(
    tmp_path: Path, entry: str
) -> None:
    # R-EDIT-2
    request = '{"method": "apply", "Accessories": [{"item": "CatEar", %s}]}' % entry
    result = run_cli(tmp_path, "test", request)
    assert result.returncode == 2
    assert "Accessories.0." in result.stderr
    assert "finite" in result.stderr
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize(
    "color", ['"#12345"', '"123456"', '"#12345678"', '"#GGGGGG"', '"#FAEBDE\\n"']
)
def test_malformed_colours_are_refused_without_state(
    tmp_path: Path, color: str
) -> None:
    # R-EDIT-2
    request = '{"method": "apply", "Face": {"Irises": {"R Eye": %s}}}' % color
    result = run_cli(tmp_path, "test", request)
    assert result.returncode == 2
    assert "Face.Irises.R Eye: " in result.stderr
    assert 'is neither a number nor a colour as "#RRGGBB"' in result.stderr
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize(
    "colors", ['["#FFFFFF", "#12345"]', '["#FFFFFF", 0.5]', '[0.5, "#FFFFFF"]']
)
def test_malformed_colour_arrays_are_refused_without_state(
    tmp_path: Path, colors: str
) -> None:
    # R-EDIT-2: an array holds only numbers or only colours.
    request = '{"method": "apply", "Outfit": {"Tops": {"Base Color": %s}}}' % colors
    result = run_cli(tmp_path, "test", request)
    assert result.returncode == 2
    assert "Outfit.Tops.Base Color: " in result.stderr
    assert "an array of numbers or of colours" in result.stderr
    assert not (tmp_path / "state").exists()


def test_colour_labels_may_repeat_across_categories(tmp_path: Path) -> None:
    # "Color" names a different colour in each category, and each outfit
    # item's parts have their own colours; only the bridge knows which colours
    # are shared.
    rpc = bridge(tmp_path)
    face = {"Eyebrows": {"Color": "#8f5836"}, "Eyelashes": {"Color": "#6E5B4D"}}
    outfit = {
        "Tops": {"Base Color": ["#B22222", "#FFFFFF"]},
        "Shoes": {"Base Color": "#000000"},
    }
    with answer(rpc, lambda packet: applied(rpc, packet, changed=5)) as received:
        result = invoke(tmp_path, "apply", Face=face, Outfit=outfit)
    assert result.returncode == 0, result.stderr
    assert received[0]["Face"] == face
    assert received[0]["Outfit"] == outfit


def test_bridge_from_an_older_protocol_is_refused(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    # Another protocol's status need not name the other fields as this one does.
    status = {"protocol": PROTOCOL - 1, "heartbeat": time.time() * 1000, "main": True}
    (rpc / "status.json").write_text(json.dumps(status))
    result = invoke(tmp_path, "dump")
    assert result.returncode == 1
    assert "incompatible" in result.stderr
    assert not (rpc / "request.json").exists()
    # R-SES-4
    env = running_display(tmp_path)
    assert '"force": true' in invoke(tmp_path, "stop", env=env).stderr
    assert invoke(tmp_path, "stop", force=True, env=env).returncode == 0


@pytest.mark.parametrize("status", ["[]", "null", "{}", "not JSON"])
def test_unreadable_status_gets_no_request(tmp_path: Path, status: str) -> None:
    # R-RPC-4
    rpc = bridge(tmp_path)
    (rpc / "status.json").write_text(status)
    result = invoke(tmp_path, "dump")
    assert result.returncode == 1
    assert "not running or not responding" in result.stderr
    assert not (rpc / "request.json").exists()


@pytest.mark.parametrize(
    ("request_text", "reason"),
    [
        (APPLY % "true", "Body.Whole Body.Head Size: expected a finite number"),
        (
            APPLY % '"0.5"',
            "Body.Whole Body.Head Size: '0.5' is neither a number nor a colour",
        ),
        ('{"method": "launch", "timout": 5}', "timout: Extra inputs"),
        ('{"method": "stop", "force": 1}', "force: Input should be a valid boolean"),
        ('{"method": "Apply"}', "does not match any of the expected tags"),
        ('{"method": "apply", "Body": {}, "Body": {}}', "duplicate keys: Body"),
        (
            '{"method": "apply", "Face": {"A": {"x": 0}, "B": {"y": 0, "x": 1}}}',
            "Face/B/x is the same parameter as Face/A/x; set it once",
        ),
        ('{"method": "status"', "Invalid JSON"),
        # Python's or pydantic's recursion limit refuses it, depending on the host.
        ('{"method": "apply", "Face": ' + "[" * 100_000, "invalid request:"),
        (
            '{"method": "apply", "Hairstyle": {"Front": {"item": 48}}}',
            "Hairstyle.Front.item",
        ),
        (
            '{"method": "apply", "Hairstyle": {"Front": {"item": "../x"}}}',
            "Hairstyle.Front.item",
        ),
        ('{"method": "apply", "Accessories": [{"Color": "#FFFFFF"}]}', "item"),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "Color": "red"}]}',
            "Accessories.0.Color",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "position": [0, 0]}]}',
            "Accessories.0.position: List should have at least 3 items",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "rotation": [0, 0, 1]}]}',
            'Accessories.0.rotation: expected a unit quaternion [x, y, z, w], or angles as {"degrees": [x, y, z]}',
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "rotation": {"degrees": [0, 0, 0], "w": 1}}]}',
            "Accessories.0.rotation: expected a unit quaternion",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "scale": "1"}]}',
            "Accessories.0.scale",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "position": null}]}',
            "Accessories.0.position: give a value, or omit it",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "hidden": null}]}',
            "Accessories.0.hidden: give a value, or omit it",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "locked": 1}]}',
            "Accessories.0.locked: Input should be a valid boolean",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "name": 3}]}',
            "Accessories.0.name: Input should be a valid string",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "bone": 3}]}',
            "Accessories.0.bone",
        ),
        (
            '{"method": "apply", "Accessories": [{"item": "CatEar", "bone": ""}]}',
            "Accessories.0.bone",
        ),
        ('{"method": "apply", "discard_custom": 1}', "discard_custom"),
        ('{"method": "items", "section": "Shoes", "category": "x"}', "section"),
        ('{"method": "new"}', "base: Field required"),
        (
            '{"method": "new", "base": "Preset_N"}',
            "base: Input should be 'Preset_F' or 'Preset_M'",
        ),
        ("status", "REQUEST must be a JSON object, @PATH, or -"),
    ],
)
def test_invalid_requests_are_refused_without_state(
    tmp_path: Path, request_text: str, reason: str
) -> None:
    # R-CLI-3
    result = run_cli(tmp_path, "test", request_text)
    assert result.returncode == 2
    assert result.stdout == ""
    assert reason in result.stderr
    assert "Traceback" not in result.stderr
    assert "errors.pydantic.dev" not in result.stderr
    assert not (tmp_path / "state").exists()


def test_requests_are_read_from_files_and_stdin(tmp_path: Path) -> None:
    (tmp_path / "status.json").write_text('{"method": "status"}')
    for result in [
        run_cli(tmp_path, "test", "@status.json"),
        run_cli(tmp_path, "test", "-", stdin='{"method": "status"}'),
    ]:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["session"] == "test"
    missing = run_cli(tmp_path, "test", "@missing.json")
    assert missing.returncode == 2
    assert "cannot read missing.json" in missing.stderr


def test_agent_skill_includes_the_request_and_result_schema(tmp_path: Path) -> None:
    skill = SOURCE / ".agents/skills/vroid-cli/SKILL.md"
    result = run_cli(tmp_path, "--agent-skill", env={"VROID_CLI_SKILL": str(skill)})
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(skill.read_text().rstrip())
    text = result.stdout.split("```json\n", 1)[1].rsplit("```", 1)[0]
    generated = json.loads(text)
    assert set(generated["results"]) >= {"dump", "apply", "launch"}
    assert "apply" in generated["request"]["discriminator"]["mapping"]


def test_help_is_short_and_lists_every_method(tmp_path: Path) -> None:
    for flag in ["--help", "-h"]:
        result = run_cli(tmp_path, flag)
        assert result.returncode == 0, result.stderr
        assert len(result.stdout.splitlines()) < 30
        assert "--agent-skill prints the full guide" in result.stdout
        listed = result.stdout.split("Methods:\n", 1)[1].split("\n\n", 1)[0]
        methods = json_schema()["request"]["discriminator"]["mapping"]
        assert sorted(listed.replace(",", " ").split()) == sorted(methods)


@pytest.mark.parametrize(
    "args", [["--agent-skill"], ["--help"], ["test", '{"method": "status"}']]
)
def test_a_closed_stdout_leaves_a_success_quiet(
    tmp_path: Path, args: list[str]
) -> None:
    # R-CLI-4
    skill = SOURCE / ".agents/skills/vroid-cli/SKILL.md"
    read, write = os.pipe()
    os.close(read)  # Every write to stdout now fails with EPIPE.
    try:
        result = run_cli(
            tmp_path, *args, env={"VROID_CLI_SKILL": str(skill)}, stdout=write
        )
    finally:
        os.close(write)
    assert (result.returncode, result.stderr) == (0, "")


def test_a_reset_socket_leaves_a_success_quiet(tmp_path: Path) -> None:
    # R-CLI-4
    skill = SOURCE / ".agents/skills/vroid-cli/SKILL.md"
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()) as stdout:
            reader, _ = server.accept()
            # Closing with a zero linger time resets the connection, as a
            # reader that closes with unread data does.
            reader.setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)
            )
            reader.close()
            result = run_cli(
                tmp_path,
                "--agent-skill",
                env={"VROID_CLI_SKILL": str(skill)},
                stdout=stdout.fileno(),
            )
    assert (result.returncode, result.stderr) == (0, "")


def test_a_result_that_cannot_be_written_fails_clearly(tmp_path: Path) -> None:
    with open("/dev/full", "w") as full:
        result = run_cli(tmp_path, "test", '{"method": "status"}', stdout=full.fileno())
    assert result.returncode == 1
    assert result.stderr == (
        "vroid-cli: the command finished, but its output could not be written: "
        "No space left on device\n"
    )


def test_a_missing_stdout_leaves_a_success_quiet(tmp_path: Path) -> None:
    result = run_cli(tmp_path, "--help", close_stdout=True)
    assert (result.returncode, result.stderr) == (0, "")


def test_existing_save_destination_is_preserved(tmp_path: Path) -> None:
    # R-EDIT-4
    rpc = bridge(tmp_path)
    saved = tmp_path / "saved.vroid"
    saved.write_bytes(b"deliverable")
    result = invoke(tmp_path, "save", path="saved.vroid")
    assert result.returncode == 2
    assert saved.read_bytes() == b"deliverable"
    assert not (rpc / "request.json").exists()


def test_stale_bridge_receives_no_requests(tmp_path: Path) -> None:
    # R-RPC-4
    rpc = bridge(tmp_path, heartbeat=(time.time() - 30) * 1000)
    result = invoke(tmp_path, "categories", section="Face")
    assert result.returncode == 1
    assert "not responding" in result.stderr
    assert not (rpc / "request.json").exists()


def test_pending_request_is_never_replaced(tmp_path: Path) -> None:
    # R-RPC-3
    rpc = bridge(tmp_path)
    request = rpc / "request.json"
    request.write_text('{"unfinished":true}')
    result = invoke(tmp_path, "apply", Body={"Whole Body": {"Head Size": 0.5}})
    assert result.returncode == 1
    assert "pending" in result.stderr
    assert request.read_text() == '{"unfinished":true}'


@pytest.mark.parametrize(
    "body",
    [
        {"method": "categories", "section": "Face"},
        {"method": "launch", "timeout": 1},
        {"method": "stop"},
    ],
)
def test_competing_controller_is_refused(tmp_path: Path, body: dict[str, Any]) -> None:
    # R-SES-1
    rpc = bridge(tmp_path)
    env = fake_framewisp(tmp_path, "raise SystemExit('framewisp must not run')")
    with (rpc.parent / "command.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = run_cli(tmp_path, "test", json.dumps(body), env=env)
    assert result.returncode == 1
    assert "Another command controls" in result.stderr
    assert not (rpc / "request.json").exists()
    assert not (rpc.parent / "runner.log").exists()


def test_launch_ignores_a_heartbeat_from_before_launch(tmp_path: Path) -> None:
    # R-SES-2
    rpc = bridge(tmp_path, app_instance="old-instance")
    marker = tmp_path / "started"
    env = fake_framewisp(
        tmp_path, f"Path({str(marker)!r}).write_text(' '.join(args))\ntime.sleep(5)"
    )

    def new_app_instance() -> None:
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.5)
        write_status(rpc, app_instance="new-instance")

    thread = threading.Thread(target=new_app_instance)
    thread.start()
    result = invoke(tmp_path, "launch", timeout=8, env=env)
    thread.join()
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["bridge"]["app_instance"] == "new-instance"
    assert marker.read_text().endswith(
        "run --x11 --width 2560 --height 1440 -- vroid-studio"
    )


def test_launch_ignores_the_last_heartbeat_of_a_hung_app_instance(
    tmp_path: Path,
) -> None:
    # R-SES-2: recent enough to look alive, but from before this launch.
    bridge(tmp_path, heartbeat=time.time() * 1000 - 2000)
    result = invoke(tmp_path, "launch", timeout=1, env=running_display(tmp_path))
    assert result.returncode == 1
    assert "not ready after 1s" in result.stderr


def test_launch_reports_an_app_instance_an_older_build_left_at_the_terms(
    tmp_path: Path,
) -> None:
    # R-SES-8
    rpc = bridge(tmp_path, terms=False)
    env = running_display(tmp_path)
    with heartbeats(rpc):
        launched = invoke(tmp_path, "launch", timeout=8, env=env)
    assert launched.returncode == 1
    assert "started by an older vroid-cli" in launched.stderr
    assert "run stop, then launch" in launched.stderr
    assert "stop" not in (tmp_path / "framewisp.log").read_text().split()


def test_launch_reports_why_vroid_exited(tmp_path: Path) -> None:
    # R-SES-11
    env = fake_framewisp(
        tmp_path,
        "Path(args[0]).mkdir(parents=True)\n"
        "Path(args[0], 'app.log').write_text('wine: cannot find VRoidStudio.exe\\n')\n"
        "Path(args[0], '../bepinex').mkdir()\n"
        "Path(args[0], '../bepinex/LogOutput.log').write_text('[Fatal] no core\\n')\n"
        "Path(args[0], 'app-exit.json').write_text('{}')\n"
        "sys.exit(1)",
    )
    result = invoke(tmp_path, "launch", timeout=8, env=env)
    assert result.returncode == 1
    assert "wine: cannot find VRoidStudio.exe" in result.stderr
    assert "[Fatal] no core" in result.stderr


@pytest.mark.parametrize(
    "log, shown",
    [
        (
            "[Error  :   BepInEx] plugin failed\n",
            ["not ready after 2s", "plugin failed", "Direct3D:", "keeps starting"],
        ),
        (f"[Warning:InteropManager] {OUTDATED_INTEROP}.\n", ["do not match its VRoid"]),
    ],
)
def test_launch_timeout_explains_the_logs(
    tmp_path: Path, log: str, shown: list[str]
) -> None:
    # R-SES-11
    session = tmp_path / "state/test"
    env = fake_framewisp(
        tmp_path,
        f"session = Path({str(session)!r})\n"
        "(session / 'bepinex').mkdir(parents=True, exist_ok=True)\n"
        f"(session / 'bepinex/LogOutput.log').write_text({log!r})\n"
        "(session / 'player.log').write_text('GfxDevice: creating device\\nDirect3D:\\n')\n"
        "time.sleep(4)",
    )
    result = invoke(tmp_path, "launch", timeout=2, env=env)
    assert result.returncode == 1
    for text in shown:
        assert text in result.stderr
    if "do not match" in shown[0]:
        # Waiting longer never fixes a mismatch.
        assert "keeps starting" not in result.stderr


def test_launch_timeout_tells_a_stalled_app_instance_from_a_slow_one(
    tmp_path: Path,
) -> None:
    # R-SES-11: an app instance whose logs stopped changing will not become ready.
    session = tmp_path / "state/test"
    env = fake_framewisp(
        tmp_path,
        "import os\n"
        f"session = Path({str(session)!r})\n"
        "(session / 'bepinex').mkdir(parents=True, exist_ok=True)\n"
        "quiet = time.time() - 40\n"
        "for name in ['player.log', 'bepinex/LogOutput.log']:\n"
        "    (session / name).write_text('Direct3D:\\n')\n"
        "    os.utime(session / name, (quiet, quiet))\n"
        "time.sleep(4)",
    )
    result = invoke(tmp_path, "launch", timeout=2, env=env)
    assert result.returncode == 1
    assert "probably stalled. Run stop, then launch" in result.stderr
    assert str(session / "previous") in result.stderr
    assert "Direct3D:" in result.stderr
    assert "keeps starting" not in result.stderr


def test_launch_drops_the_previous_status(tmp_path: Path) -> None:
    # R-SES-4: a later stop must not refuse over what an earlier bridge reported.
    rpc = bridge(tmp_path, unsaved_changes=True)
    env = fake_framewisp(tmp_path, "time.sleep(4)")
    assert invoke(tmp_path, "launch", timeout=1, env=env).returncode == 1
    assert not (rpc / "status.json").exists()


def test_launch_fails_at_once_when_bepinex_fails_to_start(tmp_path: Path) -> None:
    # R-SES-11: BepInEx then shows a dialog and VRoid never becomes ready.
    preloader = tmp_path / "state/test/bepinex/preloader.log"
    env = fake_framewisp(
        tmp_path,
        f"preloader = Path({str(preloader)!r})\n"
        "preloader.parent.mkdir(parents=True, exist_ok=True)\n"
        "preloader.write_text('UnauthorizedAccessException\\n')\n"
        "time.sleep(10)",
    )
    started = time.monotonic()
    result = invoke(tmp_path, "launch", timeout=30, env=env)
    assert time.monotonic() - started < 8
    assert result.returncode == 1
    assert "BepInEx failed to start" in result.stderr
    assert "UnauthorizedAccessException" in result.stderr


def test_resumed_launch_reports_the_running_app_instances_bepinex_failure(
    tmp_path: Path,
) -> None:
    # R-SES-11: a launch after a timeout still explains the same app instance's failure.
    rpc = bridge(tmp_path, heartbeat=0)
    preloader = rpc.parent / "bepinex/preloader.log"
    preloader.parent.mkdir()
    preloader.write_text("UnauthorizedAccessException\n")
    old = time.time() - 600
    os.utime(preloader, (old, old))
    result = invoke(tmp_path, "launch", timeout=30, env=running_display(tmp_path))
    assert result.returncode == 1
    assert "BepInEx failed to start" in result.stderr
    assert "UnauthorizedAccessException" in result.stderr
    assert preloader.exists()


def test_launch_keeps_only_the_previous_app_instances_logs(tmp_path: Path) -> None:
    rpc = bridge(tmp_path, app_instance="old-instance")
    session = rpc.parent
    root = session / "bepinex"
    root.mkdir()
    (session / "desktop").mkdir()
    (session / "previous/bepinex").mkdir(parents=True)
    (session / "previous/bepinex/ErrorLog.log").write_text("older app instance\n")
    (session / "player.log").write_text("previous app instance\n")
    (session / "desktop/app.log").write_text("previous app instance\n")
    (root / "preloader.log").write_text("earlier failure\n")
    (root / "LogOutput.log").write_text(
        f"[Warning:InteropManager] {OUTDATED_INTEROP}.\n"
        f"[Info   :VroidBridge] {BRIDGE_LOADED.format(app_instance='new-instance')}\n"
    )
    marker = tmp_path / "started"
    env = fake_framewisp(tmp_path, f"Path({str(marker)!r}).touch()\ntime.sleep(5)")

    def new_app_instance() -> None:
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        write_status(rpc, app_instance="new-instance")

    thread = threading.Thread(target=new_app_instance)
    thread.start()
    result = invoke(tmp_path, "launch", timeout=8, env=env)
    thread.join()
    assert result.returncode == 0, result.stderr
    assert not (root / "preloader.log").exists()
    assert not (root / "LogOutput.log").exists()
    previous = session / "previous"
    assert (previous / "player.log").read_text() == "previous app instance\n"
    assert (previous / "desktop/app.log").read_text() == "previous app instance\n"
    assert (previous / "bepinex/preloader.log").read_text() == "earlier failure\n"
    assert OUTDATED_INTEROP in (previous / "bepinex/LogOutput.log").read_text()
    assert not (previous / "bepinex/ErrorLog.log").exists()


@pytest.mark.parametrize("logged", ["test-instance", "old-instance"])
def test_launch_refuses_outdated_interop_from_this_app_instance_only(
    tmp_path: Path, logged: str
) -> None:
    # The CLI recognizes this app instance's BepInEx log by the bridge's load message.
    source = (SOURCE / "plugin/Plugin.cs").read_text()
    assert BRIDGE_LOADED.format(app_instance="{rpc.AppInstance}") in source
    rpc = bridge(tmp_path)
    (rpc.parent / "bepinex").mkdir()
    (rpc.parent / "bepinex/LogOutput.log").write_text(
        f"[Warning:InteropManager] {OUTDATED_INTEROP}. To disable this message, "
        "create file X with the following contents: Y\n"
        f"[Info   :VroidBridge] {BRIDGE_LOADED.format(app_instance=logged)}\n"
    )
    env = running_display(tmp_path)
    with heartbeats(rpc):
        result = invoke(tmp_path, "launch", timeout=8, env=env)
    if logged == "test-instance":
        assert result.returncode == 1
        assert "do not match its VRoid" in result.stderr
    else:
        assert result.returncode == 0, result.stderr


def test_launch_reports_a_private_display_that_failed_before_vroid(
    tmp_path: Path,
) -> None:
    display = tmp_path / "state/test/desktop"
    display.mkdir(parents=True)
    (display / "app.log").write_text("previous app instance\n")
    (display / "app-exit.json").write_text("{}")
    old = time.time() - 60
    os.utime(display / "app-exit.json", (old, old))
    env = fake_framewisp(tmp_path, "print('sway exited', file=sys.stderr)\nsys.exit(1)")
    result = invoke(tmp_path, "launch", timeout=8, env=env)
    assert result.returncode == 1
    assert "sway exited" in result.stderr
    assert "previous app instance" not in result.stderr


def test_exited_vroid_blocks_launch_and_stop_waits_for_the_private_display(
    tmp_path: Path,
) -> None:
    bridge(tmp_path, unsaved_changes=True)
    display = tmp_path / "state/test/desktop"
    display.mkdir(parents=True)
    (display / "session.json").write_text("{}")
    (display / "app-exit.json").write_text("{}")
    env = fake_framewisp(tmp_path, "raise SystemExit('framewisp must not run')")
    launched = invoke(tmp_path, "launch", env=env)
    assert launched.returncode == 1
    assert "Wait for the private display to close" in launched.stderr

    def close() -> None:
        time.sleep(0.5)
        (display / "session.json").unlink()

    closing = threading.Thread(target=close)
    closing.start()
    stopped = invoke(tmp_path, "stop", env=env)
    assert not (display / "session.json").exists()
    closing.join()
    assert stopped.returncode == 0, stopped.stderr
    assert json.loads(stopped.stdout)["stopped"] is True


def test_abandoned_private_display_asks_for_recovery(tmp_path: Path) -> None:
    display = tmp_path / "state/test/desktop"
    display.mkdir(parents=True)
    (display / ".headless-owner.json").write_text("{}")
    (display / "app-exit.json").write_text("{}")
    for command in ["status", "launch", "stop"]:
        result = invoke(tmp_path, command)
        assert result.returncode == 1
        assert "recover" in result.stderr


def test_state_ignores_itself_inside_another_repository(tmp_path: Path) -> None:
    # R-SES-3
    repository = tmp_path / "repo"
    (repository / "sub").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    env = fake_framewisp(tmp_path, "sys.exit(1)")
    result = invoke(tmp_path, "launch", env=env, cwd=repository / "sub", state=False)
    assert result.returncode == 1
    assert (repository / ".vroid/test/runner.log").exists()
    untracked = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    )
    assert untracked.stdout == ""


def test_state_dir_hides_only_session_state(tmp_path: Path) -> None:
    # R-SES-3
    repository = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    (repository / "important.py").write_text("")
    env = fake_framewisp(tmp_path, "sys.exit(1)") | {"VROID_STATE_DIR": str(repository)}
    result = invoke(tmp_path, "launch", env=env)
    assert result.returncode == 1
    assert (repository / "test/runner.log").exists()
    untracked = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    )
    assert untracked.stdout == "?? important.py\n"


@pytest.mark.parametrize("cause", ["unsaved", "pending"])
def test_stop_refuses_to_discard_work_unless_forced(tmp_path: Path, cause: str) -> None:
    # R-SES-4
    rpc = bridge(tmp_path, unsaved_changes=cause == "unsaved")
    if cause == "pending":
        (rpc / "request.json").write_text("{}")
    env = running_display(tmp_path)
    refused = invoke(tmp_path, "stop", env=env)
    assert refused.returncode == 1
    assert '"force": true' in refused.stderr
    assert "stop" not in (tmp_path / "framewisp.log").read_text().split()
    forced = invoke(tmp_path, "stop", force=True, env=env)
    assert forced.returncode == 0, forced.stderr
    assert json.loads(forced.stdout)["stopped"] is True
    assert (tmp_path / "framewisp.log").read_text().split()[-1] == "stop"


@pytest.mark.parametrize("outcome", ["applied", "refused", "failed"])
def test_request_roundtrip(tmp_path: Path, outcome: str) -> None:
    # R-CLI-1, R-CLI-2, R-RPC-5, R-RPC-6, R-EDIT-11
    rpc = bridge(tmp_path)
    template = {"Whole Body": {"Head Size": -0.25}}

    def reply(packet: dict[str, Any]) -> dict[str, Any]:
        if outcome == "refused":
            return {"ok": False, "result": None, "error": "engine refused"}
        result = applied(rpc, packet, changed=1)
        if outcome == "failed":
            error = (
                "engine failed. Changed before the failure: Body/Whole Body/Head Size."
            )
            return {"ok": False, "result": None, "error": error}
        return result

    with answer(rpc, reply) as received:
        result = invoke(tmp_path, "apply", Body=template)
    assert len(received) == 1
    request = received[0]
    assert request["app_instance"] == "test-instance"
    assert request["method"] == "apply"
    assert (request["Face"], request["Hairstyle"], request["Body"]) == (
        {},
        {},
        template,
    )
    assert (rpc / "results" / f"{request['id']}.json").exists()
    undo = rpc.resolve() / "undo" / f"{request['id']}.json"
    if outcome == "applied":
        assert result.returncode == 0
        # A short result that names the undo file instead of holding it.
        assert json.loads(result.stdout) == {
            "changed": 1,
            "discarded": [],
            "undo": str(undo),
        }
        assert result.stderr == ""
        return
    assert result.returncode == 1
    assert result.stdout == ""
    if outcome == "refused":
        assert "engine refused" in result.stderr
        assert "undo" not in result.stderr
    else:
        assert f"Head Size. To undo any change, apply @{undo}" in result.stderr


# A template dumped before colours existed has no Hairstyle section or colours.
SLIDER_DUMP = {
    "method": "apply",
    "Face": {"Face Sets": {"Eye Size X": 0.1, "Nose Size": [0.25, -0.5]}},
    "Body": {"Whole Body": {"Head Size": 0.125}},
}
COLOUR_DUMP = {
    "method": "apply",
    "Face": {
        "Face Sets": {"Eye Size X": 0.1, "Nose Size": [0.25, -0.5]},
        "Irises": {"R Eye": "#9E6233", "L Eye": "#2E8B57"},
    },
    "Hairstyle": {"Front": {"Main Color": "#FF8C00", "Highlight Color": "#DB8A3B"}},
    "Body": {"Whole Body": {"Head Size": 0.125}},
}
ITEM_DUMP = {
    "method": "apply",
    "Face": {
        "Lips": {"item": None},
        "Eyebrows": {"item": "Preset_F", "Color": "#5C3A21"},
    },
    "Hairstyle": {"Front": {"item": "048"}, "Overall Hair": {"item": "custom"}},
    "Body": {"Whole Body": {"item": "Preset_F", "Head Size": 0.125}},
    "Outfit": {
        "Tops": {
            "item": "159",
            "Base Color": ["#B22222", "#FFFFFF"],
            "Shade Color": ["#CFD6F7", "#F7F6F8"],
        },
        "Dresses": {"item": None},
        "Shoes": {"item": "018", "Base Color": "#FFFFFF", "Shade Color": "#CFD6F7"},
    },
    "Accessories": [
        {
            "item": "CatEar",
            "Color": "#825A46",
            "Ear Size (Bigger)": 50.5,
            "bone": "J_Bip_C_Head",
            "position": [0.012345679, -0.0314159, 0],
            "rotation": [0.0871557, 0.0436194, -0.0038053, 0.9952465],
            "scale": [1.23456, 0.98765, 1],
            "name": "Left ear",
            "hidden": True,
            "locked": True,
        },
        {"item": "CatEar", "Color": "#FF0000", "name": "", "hidden": False},
        {
            "item": "FoxTail",
            "Color": "#FFFFFF",
            "Tail Base Thickness": [0, -12.5],
            "bone": None,
            "name": None,
            "locked": False,
        },
        {"item": "custom"},
    ],
}


@pytest.mark.parametrize("dump", [SLIDER_DUMP, COLOUR_DUMP, ITEM_DUMP])
def test_dump_output_is_valid_apply_input(tmp_path: Path, dump: dict[str, Any]) -> None:
    # R-EDIT-7
    rpc = bridge(tmp_path)
    with answer(
        rpc,
        lambda request: (
            {
                "ok": True,
                "result": dump,
                "error": None,
            }
            if request["method"] == "dump"
            else applied(rpc, request, changed=0)
        ),
    ) as received:
        dumped = invoke(tmp_path, "dump")
        assert dumped.returncode == 0, dumped.stderr
        sections: dict[str, Any] = {"Hairstyle": {}, "Outfit": {}}
        # Items, including null ones, and accessories pass through unchanged.
        assert json.loads(dumped.stdout) == sections | dump
        # Templates dumped before colours or items existed still apply unchanged.
        (tmp_path / "template.json").write_text(json.dumps(dump))
        reapplied = run_cli(tmp_path, "test", "@template.json")
    assert reapplied.returncode == 0, reapplied.stderr
    assert received[1] | {
        "id": "",
        "app_instance": "",
        "timeout_ms": 0,
    } == sections | dump | {
        "id": "",
        "app_instance": "",
        "timeout_ms": 0,
    }


def test_apply_sends_discard_custom_only_when_set(tmp_path: Path) -> None:
    # R-EDIT-10: the opt-in reaches the bridge, and the result names what it discarded.
    rpc = bridge(tmp_path)
    with answer(
        rpc,
        lambda packet: applied(
            rpc, packet, changed=2, discarded=["Hairstyle/Overall Hair"]
        ),
    ) as received:
        hair = {"Overall Hair": {"item": "215"}}
        plain = invoke(tmp_path, "apply", Hairstyle=hair)
        forced = invoke(tmp_path, "apply", Hairstyle=hair, discard_custom=True)
    assert plain.returncode == forced.returncode == 0, plain.stderr + forced.stderr
    assert "discard_custom" not in received[0]
    assert received[1]["discard_custom"] is True
    assert json.loads(forced.stdout)["discarded"] == ["Hairstyle/Overall Hair"]


def test_items_and_accessories_are_listed(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    items = {"selected": None, "removable": True, "set": False, "items": ["001", "159"]}
    accessories = {
        "worn": [
            {
                "item": "CatEar",
                "Color": "#825A46",
                "Fur Volume": 0,
                "bone": "J_Bip_C_Head",
                "position": [0, 0, 0],
                "rotation": [0, 0, 0, 1],
                "scale": [1, 1, 1],
            }
        ],
        "sliders": [[{"label": "Fur Volume", "value": 0, "min": 0, "max": 100}]],
        "available": [{"item": "CatEar", "name": "Cat Ears"}],
        "bones": ["J_Bip_C_Hips", "J_Bip_C_Head"],
    }
    with answer(
        rpc,
        lambda request: {
            "ok": True,
            "result": items if request["method"] == "items" else accessories,
            "error": None,
        },
    ) as received:
        listed = invoke(tmp_path, "items", section="Outfit", category="Tops")
        worn = invoke(tmp_path, "accessories")
    assert listed.returncode == worn.returncode == 0, listed.stderr + worn.stderr
    assert (received[0]["section"], received[0]["category"]) == ("Outfit", "Tops")
    assert json.loads(listed.stdout) == items
    assert json.loads(worn.stdout) == accessories


def test_parameters_list_numbers_and_colours(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    listed = [
        {"label": "Head Size", "value": 0.125, "min": -1.0, "max": 1.0},
        {"label": "Color", "value": "#FAEBDE"},
        # Each part of an outfit item has its own colours, listed in VRoid's order.
        {"label": "Base Color", "value": "#B22222"},
        {"label": "Base Color", "value": "#FFFFFF"},
    ]
    with answer(rpc, lambda _: {"ok": True, "result": listed, "error": None}):
        result = invoke(tmp_path, "parameters", section="Body", category="Whole Body")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == listed


def test_a_result_that_breaks_the_schema_is_an_error(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    with answer(
        rpc,
        lambda _: {"ok": True, "result": {"saved": "x", "bytes": "1"}, "error": None},
    ):
        (tmp_path / "saved.vroid").unlink(missing_ok=True)
        result = invoke(tmp_path, "save", path="saved.vroid")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "does not match the schema" in result.stderr
    assert "bytes: Input should be a valid integer" in result.stderr


def rotation_matrix(q: list[float]) -> list[list[float]]:
    x, y, z, w = q
    return [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]


def turn_matrix(axis: str, degrees: float) -> list[list[float]]:
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    matrices: dict[str, list[list[float]]] = {
        "x": [[1, 0, 0], [0, c, -s], [0, s, c]],
        "y": [[c, 0, s], [0, 1, 0], [-s, 0, c]],
        "z": [[c, -s, 0], [s, c, 0], [0, 0, 1]],
    }
    return matrices[axis]


def matmul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [
        [sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)
    ]


@pytest.mark.parametrize(
    "degrees",
    [[-20, 0, 0], [0, 30, 0], [0, 0, -45], [22, -30, 0], [10, 20, 30], [-170, 95, 400]],
)
def test_accessory_rotation_in_degrees_turns_about_z_then_x_then_y(
    tmp_path: Path, degrees: list[float]
) -> None:
    # R-EDIT-17: the bridge receives the quaternion of the z, then x, then y
    # turn about the bone's axes, checked against rotation matrices.
    rpc = bridge(tmp_path)
    entry = {"item": "CatTail", "rotation": {"degrees": degrees}}
    with answer(rpc, lambda packet: applied(rpc, packet, changed=1)) as received:
        result = invoke(tmp_path, "apply", Accessories=[entry])
    assert result.returncode == 0, result.stderr
    quaternion = received[0]["Accessories"][0]["rotation"]
    assert math.isclose(math.hypot(*quaternion), 1, abs_tol=1e-12)
    x, y, z = degrees
    want = matmul(turn_matrix("y", y), matmul(turn_matrix("x", x), turn_matrix("z", z)))
    got = rotation_matrix(quaternion)
    for want_row, got_row in zip(want, got):
        assert got_row == pytest.approx(want_row, abs=1e-12)


def test_accessory_sliders_must_match_the_worn_accessories(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    listed = {"worn": [{"item": "CatEar"}], "sliders": [], "available": [], "bones": []}
    with answer(rpc, lambda _: {"ok": True, "result": listed, "error": None}):
        result = invoke(tmp_path, "accessories")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "0 slider lists for 1 accessories" in result.stderr


def test_an_apply_without_a_result_names_its_undo_file(tmp_path: Path) -> None:
    # R-EDIT-11: the bridge wrote the undo file, then dropped the request.
    rpc = bridge(tmp_path)
    received: list[dict[str, Any]] = []

    def peer() -> None:
        request = rpc / "request.json"
        while not request.exists():
            time.sleep(0.01)
        packet = json.loads(request.read_text())
        received.append(packet)
        applied(rpc, packet, changed=1)
        request.unlink()

    thread = threading.Thread(target=peer, daemon=True)
    thread.start()
    result = invoke(tmp_path, "apply", Body={"Whole Body": {"Head Size": 0.5}})
    thread.join()
    undo = rpc.resolve() / "undo" / f"{received[0]['id']}.json"
    assert result.returncode == 1
    assert (
        f"without a result; see {rpc.resolve()}. To undo any change, apply @{undo}"
        in result.stderr
    )


@pytest.mark.parametrize(
    "request_",
    [APPLY % "0.5", '{"method": "import", "path": "ears.vroidcustomitem"}'],
)
def test_an_interrupted_edit_names_its_undo_file(tmp_path: Path, request_: str) -> None:
    # R-EDIT-11: the bridge keeps going, and may write the undo file later.
    rpc = bridge(tmp_path)
    (tmp_path / "ears.vroidcustomitem").write_bytes(b"item")
    environment = {k: v for k, v in os.environ.items() if k != "VROID_STATE_DIR"}
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(SOURCE), environment.get("PYTHONPATH")])
    )
    environment["VROID_STATE_DIR"] = str(tmp_path / "state")
    request = rpc / "request.json"
    process = subprocess.Popen(
        [sys.executable, "-m", "vroid_cli", "test", request_],
        cwd=tmp_path,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 10
    while not request.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    undo = rpc.resolve() / "undo" / f"{json.loads(request.read_text())['id']}.json"
    process.send_signal(signal.SIGINT)
    stdout, stderr = process.communicate(timeout=10)
    assert process.returncode == 1
    assert stdout == ""
    assert "Interrupted before the result; do not repeat the request" in stderr
    assert f"if {undo} appears, apply it to undo any change" in stderr


def test_an_undo_file_that_does_not_apply_is_an_error(tmp_path: Path) -> None:
    # R-EDIT-11: a result names only an undo file that parses as apply.
    rpc = bridge(tmp_path)

    def reply(packet: dict[str, Any]) -> dict[str, Any]:
        result = applied(rpc, packet, changed=1)
        (rpc / "undo" / f"{packet['id']}.json").write_text('{"method": "dump"}')
        return result

    with answer(rpc, reply) as received:
        result = invoke(tmp_path, "apply", Body={"Whole Body": {"Head Size": 0.5}})
    undo = rpc.resolve() / "undo" / f"{received[0]['id']}.json"
    assert result.returncode == 1
    assert result.stdout == ""
    assert "does not match the schema" in result.stderr
    assert f"{undo} is not an apply request" in result.stderr
    assert f"Its undo file is {undo}; check it before applying it" in result.stderr


def test_command_returns_after_the_bridge_removes_its_request(tmp_path: Path) -> None:
    # R-RPC-3
    rpc = bridge(tmp_path)
    with answer(
        rpc, lambda _: {"ok": True, "result": [], "error": None}, removal_delay=1
    ):
        result = invoke(tmp_path, "categories", section="Body")
        assert result.returncode == 0, result.stderr
        assert not (rpc / "request.json").exists()


def test_paths_are_sent_as_wine_paths(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    (tmp_path / "source.vroid").write_bytes(b"character")
    with answer(
        rpc, lambda r: {"ok": True, "result": {"opened": r["path"]}, "error": None}
    ) as received:
        result = invoke(tmp_path, "open", path="source.vroid")
    assert result.returncode == 0, result.stderr
    assert received[0]["path"] == f"Z:{tmp_path / 'source.vroid'}"
    assert json.loads(result.stdout) == {"opened": str(tmp_path / "source.vroid")}


def test_new_sends_the_base_and_prints_the_result(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)
    with answer(
        rpc, lambda r: {"ok": True, "result": {"created": r["base"]}, "error": None}
    ) as received:
        result = invoke(tmp_path, "new", base="Preset_M")
    assert result.returncode == 0, result.stderr
    assert received[0]["base"] == "Preset_M"
    assert json.loads(result.stdout) == {"created": "Preset_M"}


def test_status_of_a_new_session_is_one_json_value(tmp_path: Path) -> None:
    # R-CLI-1
    result = invoke(tmp_path, "status")
    assert result.returncode == 0, result.stderr
    status = json.loads(result.stdout)
    assert status["running"] is False and status["ready"] is False


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"path": "view.jpg"}, "path: image paths must end in .png"),
        ({"path": "missing/view.png"}, "is not a directory"),
        ({"path": "existing.png"}, "path: refusing to overwrite"),
        ({"view": "left"}, "view: expected one of front, three_quarter"),
        ({"frame": "face"}, 'frame: expected "body", "head", or a region'),
        ({"frame": {"center": [0, 1, 0]}}, "frame: expected"),
        ({"frame": {"center": [0, 1], "height": 1}}, "frame: expected"),
        ({"frame": {"center": [0, 11, 0], "height": 1}}, "from -10 to 10"),
        ({"frame": {"center": [0, 1, 0], "height": 0}}, "from 0.01 to 10"),
        (
            {"frame": {"center": [0, 1, 0], "height": 1}, "scale": 640},
            "for 640 pixels per metre set the region's height to 1.6",
        ),
        ({"width": 15}, "width: Input should be greater than or equal to 16"),
        ({"height": 4097}, "height: Input should be less than or equal to 4096"),
        ({"width": 512.0}, "width: Input should be a valid integer"),
        ({"angle": 30}, "angle: Extra inputs"),
        ({"view": []}, "view: expected one of front"),
        ({"view": ["front", "left"]}, "or a non-empty list of them"),
        ({"view": ["front"] * 5}, "the image would be 5120x1024 pixels"),
        ({"reference": "ref.png", "height": 2049}, "image would be 1024x4098"),
        ({"scale": 0.9}, "scale: Input should be greater than or equal to 1"),
        ({"scale": "500"}, "scale: Input should be a valid number"),
        ({"reference": "missing.png"}, "missing.png is not an existing file"),
        ({"reference": "notes.png"}, "notes.png is not a PNG or JPEG image"),
        ({"reference": "."}, "is not an existing file"),
    ],
)
def test_invalid_render_requests_are_refused_without_state(
    tmp_path: Path, fields: dict[str, Any], reason: str
) -> None:
    # R-CLI-3, R-VIEW-3, R-VIEW-5, R-VIEW-7
    (tmp_path / "existing.png").write_bytes(b"earlier image")
    (tmp_path / "ref.png").write_bytes(PNG_SIGNATURE)
    (tmp_path / "notes.png").write_text("not an image")
    request = {"method": "render", "path": "view.png", "view": "front"} | fields
    result = run_cli(tmp_path, "test", json.dumps(request))
    assert result.returncode == 2
    assert reason in result.stderr
    assert (tmp_path / "existing.png").read_bytes() == b"earlier image"
    assert not (tmp_path / "view.png").exists()
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"path": "tops.jpg"}, "path: image paths must end in .png"),
        ({"path": "existing.png"}, "path: refusing to overwrite"),
        ({"section": "Accessory"}, "section: Input should be 'Face'"),
        ({"category": None}, "category: Input should be a valid string"),
        ({"items": ["159"]}, "items: Extra inputs"),
    ],
)
def test_invalid_thumbnails_requests_are_refused_without_state(
    tmp_path: Path, fields: dict[str, Any], reason: str
) -> None:
    # R-CLI-3, R-VIEW-3
    (tmp_path / "existing.png").write_bytes(b"earlier image")
    request = {
        "method": "thumbnails",
        "section": "Outfit",
        "category": "Tops",
        "path": "tops.png",
    } | fields
    result = run_cli(tmp_path, "test", json.dumps(request))
    assert result.returncode == 2
    assert reason in result.stderr
    assert (tmp_path / "existing.png").read_bytes() == b"earlier image"
    assert not (tmp_path / "tops.png").exists()
    assert not (tmp_path / "state").exists()


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"view": "side"}, {"view": ["side"], "reference": None, "scale": None}),
        ({}, {"view": ["front"], "reference": None, "scale": None}),
        (
            {"view": ["back", "front"], "scale": 512.5},
            {"view": ["back", "front"], "reference": None, "scale": 512.5},
        ),
        (
            {"view": ["front"], "reference": "ref.jpg"},
            {"view": ["front"], "reference": "Z:{tmp}/ref.jpg", "scale": None},
        ),
        (
            {"view": "side", "frame": {"center": [0, 0.12, 0], "height": 0.4}},
            {
                "view": ["side"],
                "frame": {"center": [0, 0.12, 0], "height": 0.4},
                "reference": None,
                "scale": None,
            },
        ),
    ],
)
def test_render_sends_views_frames_and_a_wine_reference_path(
    tmp_path: Path, fields: dict[str, Any], expected: dict[str, Any]
) -> None:
    # R-VIEW-1, R-VIEW-5, R-VIEW-6, R-VIEW-7
    (tmp_path / "ref.jpg").write_bytes(b"\xff\xd8\xff\xe0 JFIF")
    rpc = bridge(tmp_path)
    with answer(rpc, writes_file(b"written")) as received:
        result = invoke(tmp_path, "render", path="views.png", **fields)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["scale"] == 512.5
    sent = {key: received[0][key] for key in expected}
    if isinstance(expected["reference"], str):
        expected = expected | {
            "reference": expected["reference"].format(tmp=tmp_path.as_posix())
        }
    assert sent == expected


def published_files(directory: Path) -> list[str]:
    return sorted(
        path.name
        for path in directory.iterdir()
        if path.suffix in (".png", ".vroidcustomitem", ".vrm")
    )


# Requests whose file the bridge writes and the CLI publishes, with their
# other fields and destination.
PUBLISHED: dict[str, tuple[dict[str, Any], str]] = {
    "render": ({"view": "front"}, "image.png"),
    "thumbnails": ({"section": "Outfit", "category": "Tops"}, "image.png"),
    "export": ({"index": 1}, "ears.vroidcustomitem"),
    "export_vrm": ({"title": "Alice", "author": "Sam"}, "alice.vrm"),
}


def published_result(request: dict[str, Any], size: int) -> dict[str, Any]:
    if request["method"] == "export":
        return {"exported": request["path"], "bytes": size}
    if request["method"] == "export_vrm":
        return {"exported": request["path"], "bytes": size, "vrm_version": "1.0"}
    result: dict[str, Any] = {"rendered": request["path"], "bytes": size}
    if request["method"] == "render":
        result["scale"] = 512.5
    if request["method"] == "thumbnails":
        result |= {"columns": 10, "items": ["159", "Default"]}
    return result


def writes_file(
    data: bytes, *, then: Callable[[], object] = lambda: None, error: str | None = None
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """A stand-in bridge reply that writes `data` where the request says."""

    def reply(request: dict[str, Any]) -> dict[str, Any]:
        assert request["path"].startswith("Z:")
        Path(request["path"][2:]).write_bytes(data)
        then()
        if error is not None:
            return {"ok": False, "result": None, "error": error}
        return {
            "ok": True,
            "result": published_result(request, len(data)),
            "error": None,
        }

    return reply


def publish(tmp_path: Path, method: str) -> subprocess.CompletedProcess[str]:
    fields, name = PUBLISHED[method]
    return invoke(tmp_path, method, path=name, **fields)


@pytest.mark.parametrize("method", PUBLISHED)
def test_files_are_published_at_the_callers_path(tmp_path: Path, method: str) -> None:
    # R-VIEW-3, R-EDIT-16, R-EDIT-19
    rpc = bridge(tmp_path)
    name = PUBLISHED[method][1]
    with answer(rpc, writes_file(b"written")) as received:
        result = publish(tmp_path, method)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == published_result(
        {"method": method, "path": str(tmp_path / name)}, 7
    )
    assert (tmp_path / name).read_bytes() == b"written"
    assert published_files(tmp_path) == [name]
    request = received[0]
    temporary = Path(request["path"][2:])
    assert temporary.parent == tmp_path
    assert temporary.suffix == Path(name).suffix
    if method == "export":
        assert temporary.name.startswith(".vroid-export-")
        assert request["index"] == 1
    elif method == "export_vrm":
        assert temporary.name.startswith(".vroid-vrm-")
        assert (request["title"], request["author"]) == ("Alice", "Sam")
        assert request["vrm_version"] == "1.0"
        assert request["include_covered"] is True
    else:
        assert temporary.name.startswith(".vroid-render-")
    if method == "render":
        assert (request["view"], request["frame"]) == (["front"], "body")
        assert (request["width"], request["height"]) == (1024, 1024)
    elif method == "thumbnails":
        assert (request["section"], request["category"]) == ("Outfit", "Tops")


@pytest.mark.parametrize("method", PUBLISHED)
def test_files_never_replace_a_destination_created_meanwhile(
    tmp_path: Path, method: str
) -> None:
    # R-VIEW-3, R-EDIT-16, R-EDIT-19
    rpc = bridge(tmp_path)
    destination = tmp_path / PUBLISHED[method][1]
    with answer(
        rpc,
        writes_file(b"new", then=lambda: destination.write_bytes(b"earlier file")),
    ):
        result = publish(tmp_path, method)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "refusing to overwrite" in result.stderr
    assert destination.read_bytes() == b"earlier file"
    assert published_files(tmp_path) == [destination.name]


@pytest.mark.parametrize("method", PUBLISHED)
def test_failed_files_leave_no_file(tmp_path: Path, method: str) -> None:
    # R-VIEW-3, R-EDIT-16, R-EDIT-19
    error = "Open or create a character first"
    rpc = bridge(tmp_path)
    with answer(rpc, writes_file(b"partial", error=error)):
        result = publish(tmp_path, method)
    assert result.returncode == 1
    assert error in result.stderr
    assert published_files(tmp_path) == []


@pytest.mark.parametrize("method", PUBLISHED)
def test_files_report_a_missing_bridge_file(tmp_path: Path, method: str) -> None:
    rpc = bridge(tmp_path)
    with answer(
        rpc, lambda r: {"ok": True, "result": published_result(r, 1), "error": None}
    ):
        result = publish(tmp_path, method)
    assert result.returncode == 1
    assert "cannot link .vroid-" in result.stderr
    assert "No such file or directory" in result.stderr
    assert "hard links" not in result.stderr
    assert published_files(tmp_path) == []


@pytest.mark.parametrize(
    ("request_", "reason"),
    [
        ({"method": "import", "path": "ears.zip"}, "path: custom item paths must end"),
        ({"method": "import", "path": "missing.vroidcustomitem"}, "is not an existing"),
        ({"method": "import", "path": "ears.vroidcustomitem", "index": 0}, "Extra"),
        (
            {"method": "export", "index": 0, "path": "existing.vroidcustomitem"},
            "path: refusing to overwrite",
        ),
        (
            {"method": "export", "index": 0, "path": "missing/x.vroidcustomitem"},
            "is not a directory",
        ),
        ({"method": "export", "index": -1, "path": "x.vroidcustomitem"}, "index"),
        ({"method": "export", "index": "0", "path": "x.vroidcustomitem"}, "index"),
        ({"method": "export", "path": "x.vroidcustomitem"}, "index: Field required"),
    ],
)
def test_invalid_custom_item_requests_are_refused_without_state(
    tmp_path: Path, request_: dict[str, Any], reason: str
) -> None:
    # R-CLI-3, R-EDIT-16
    (tmp_path / "ears.vroidcustomitem").write_bytes(b"item")
    (tmp_path / "existing.vroidcustomitem").write_bytes(b"earlier item")
    result = run_cli(tmp_path, "test", json.dumps(request_))
    assert result.returncode == 2
    assert reason in result.stderr
    assert (tmp_path / "existing.vroidcustomitem").read_bytes() == b"earlier item"
    assert not (tmp_path / "x.vroidcustomitem").exists()
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"path": "alice.glb"}, "path: VRM paths must end in .vrm"),
        ({"path": "existing.vrm"}, "path: refusing to overwrite"),
        ({"path": "missing/alice.vrm"}, "is not a directory"),
        ({"title": None}, "title: Input should be a valid string"),
        ({"title": ""}, "title: String should match pattern"),
        ({"author": " \t"}, "author: String should match pattern"),
        ({"author": ["Sam"]}, "author: Input should be a valid string"),
        ({"vrm_version": "1"}, "vrm_version: Input should be '1.0' or '0.0'"),
        ({"vrm_version": 1.0}, "vrm_version: Input should be '1.0' or '0.0'"),
        ({"include_covered": "no"}, "include_covered: Input should be a valid boolean"),
        ({"licence": "CC0"}, "licence: Extra inputs"),
    ],
)
def test_invalid_vrm_requests_are_refused_without_state(
    tmp_path: Path, fields: dict[str, Any], reason: str
) -> None:
    # R-CLI-3, R-EDIT-19
    (tmp_path / "existing.vrm").write_bytes(b"earlier export")
    request = {
        "method": "export_vrm",
        "path": "alice.vrm",
        "title": "Alice",
        "author": "Sam",
    } | fields
    result = run_cli(tmp_path, "test", json.dumps(request))
    assert result.returncode == 2
    assert reason in result.stderr
    assert (tmp_path / "existing.vrm").read_bytes() == b"earlier export"
    assert not (tmp_path / "alice.vrm").exists()
    assert not (tmp_path / "state").exists()


def test_export_vrm_sends_the_options_it_is_given(tmp_path: Path) -> None:
    rpc = bridge(tmp_path)

    def reply(request: dict[str, Any]) -> dict[str, Any]:
        Path(request["path"][2:]).write_bytes(b"glTF")
        result = {"exported": request["path"], "bytes": 4, "vrm_version": "0.0"}
        return {"ok": True, "result": result, "error": None}

    with answer(rpc, reply) as received:
        result = invoke(
            tmp_path,
            "export_vrm",
            path="alice.vrm",
            title="Alice",
            author="Sam",
            vrm_version="0.0",
            include_covered=False,
        )
    assert result.returncode == 0, result.stderr
    assert received[0]["vrm_version"] == "0.0"
    assert received[0]["include_covered"] is False
    assert json.loads(result.stdout) == {
        "exported": str(tmp_path / "alice.vrm"),
        "bytes": 4,
        "vrm_version": "0.0",
    }


IMPORTED = {
    "item": "custom",
    "bone": "J_Bip_C_Neck",
    "position": [0, 0.01, -0.005],
    "rotation": [0, 0, 0, 1],
    "scale": [1.25, 1.25, 1.25],
    "Color": "#3A2A20",
    "Ear Size (Bigger)": 50,
}


@pytest.mark.parametrize("outcome", ["imported", "refused"])
def test_import_names_its_undo_file(tmp_path: Path, outcome: str) -> None:
    # R-EDIT-11, R-EDIT-15
    rpc = bridge(tmp_path)
    (tmp_path / "ears.vroidcustomitem").write_bytes(b"item")

    def reply(packet: dict[str, Any]) -> dict[str, Any]:
        if outcome == "refused":
            return {"ok": False, "result": None, "error": "not an accessory"}
        undo = rpc / "undo" / f"{packet['id']}.json"
        undo.parent.mkdir(exist_ok=True)
        undo.write_text(
            json.dumps({"method": "apply", "Accessories": [], "discard_custom": True})
        )
        return {"ok": True, "result": {"imported": IMPORTED}, "error": None}

    with answer(rpc, reply) as received:
        result = invoke(tmp_path, "import", path="ears.vroidcustomitem")
    assert received[0]["path"] == f"Z:{tmp_path / 'ears.vroidcustomitem'}"
    if outcome == "refused":
        assert result.returncode == 1
        assert "import failed: not an accessory" in result.stderr
        assert "undo" not in result.stderr
        return
    assert result.returncode == 0, result.stderr
    undo = rpc.resolve() / "undo" / f"{received[0]['id']}.json"
    assert json.loads(result.stdout) == {"imported": IMPORTED, "undo": str(undo)}

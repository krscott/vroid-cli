"""The vroid-cli command. `vroid-cli --help` describes it."""

import errno
import json
import os
import sys
import textwrap
import uuid
from pathlib import Path
from typing import Any, NoReturn, cast

from pydantic import ValidationError

from . import rpc, schema
from . import session as sessions

USAGE = "usage: vroid-cli SESSION REQUEST\n       vroid-cli --help | --agent-skill"


def usage(reason: str) -> NoReturn:
    print(f"vroid-cli: {reason}\n{USAGE}", file=sys.stderr)
    raise SystemExit(2)


def help_text() -> str:
    methods = textwrap.fill(
        ", ".join(schema.RESULTS),
        width=78,
        initial_indent="  ",
        subsequent_indent="  ",
    )
    return f"""{USAGE}

Edit VRoid Studio characters on a private display. SESSION names a session,
which the first launch creates. REQUEST is a JSON object, @PATH to read one
from a file, or - to read stdin:

  vroid-cli alice '{{"method": "launch"}}'
  vroid-cli alice '{{"method": "new", "base": "Preset_F"}}'
  vroid-cli alice '{{"method": "render", "path": "./alice.png"}}'

Methods:
{methods}

A successful command prints one JSON value on stdout and exits 0. A failed
command prints its reason on stderr and exits nonzero, 2 for a usage error.

--agent-skill prints the full guide and the JSON Schema of every request and
result.
"""


def emit(text: str) -> int:
    """Print to stdout and return the exit status: 0 if the text was written
    or the reader closed stdout early, such as `head` (R-CLI-4); otherwise 1,
    with one line on stderr."""
    try:
        # print, unlike sys.stdout.write, does nothing when Python started
        # without a stdout.
        print(text, end="", flush=True)
        return 0
    except OSError as error:
        # Python flushes stdout again at exit and would report the same error;
        # send what is left to /dev/null instead.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        # A socket reader that closes early can reset the connection rather
        # than break the pipe.
        if isinstance(error, BrokenPipeError | ConnectionResetError):
            return 0
        print(
            "vroid-cli: the command finished, but its output could not be "
            f"written: {error.strerror}",
            file=sys.stderr,
        )
        return 1


def agent_skill() -> str:
    skill = os.environ.get("VROID_CLI_SKILL")
    if not skill:
        usage("VROID_CLI_SKILL is unset; run the vroid-cli command")
    return (
        f"{Path(skill).read_text().rstrip()}\n\n## JSON Schema\n\n"
        "Requests and results, generated from the validating models:\n\n"
        f"```json\n{json.dumps(schema.json_schema(), indent=2)}\n```\n"
    )


def read_request(argument: str) -> str:
    if argument == "-":
        return sys.stdin.read()
    if argument.startswith("@"):
        try:
            return Path(argument[1:]).read_text()
        except OSError as error:
            usage(f"cannot read {argument[1:]}: {error.strerror}")
    if argument.lstrip().startswith("{"):
        return argument
    usage("REQUEST must be a JSON object, @PATH, or -")


def bridge_args(request: schema.BridgeRequest) -> dict[str, Any]:
    args = request.model_dump(mode="json", exclude={"method"})
    if isinstance(request, schema.Open | schema.Save | schema.Import):
        args["path"] = rpc.wine_path(request.path)
    if isinstance(request, schema.Render):
        args["view"] = request.views
        if request.reference is not None:
            args["reference"] = rpc.wine_path(request.reference)
    return args


def with_path(result: Any, key: str, path: Path) -> Any:
    """Report the caller's path instead of the bridge's Wine path."""
    if not isinstance(result, dict):
        return result  # Result validation reports it.
    return cast(dict[str, Any], result) | {key: str(path)}


# os.link errors that mean the filesystem has no hard links.
NO_HARD_LINKS = {errno.EPERM, errno.EOPNOTSUPP, errno.ENOTSUP, errno.EXDEV}

Published = schema.Render | schema.Thumbnails | schema.Export | schema.ExportVrm
# Per method that publishes a file: the hidden file's kind and the result key
# that names the file.
PUBLISHED: dict[str, tuple[str, str]] = {
    "render": ("render", "rendered"),
    "thumbnails": ("render", "rendered"),
    "export": ("export", "exported"),
    "export_vrm": ("vrm", "exported"),
}


def publish(session: sessions.Session, request: Published) -> Any:
    """Have the bridge write a hidden file beside the destination, then link it.

    The link is atomic and never replaces an existing file (R-VIEW-3,
    R-EDIT-16, R-EDIT-19). The hidden file is removed when the command ends,
    but a CLI that is killed, interrupted, or timed out can leave one, named
    `.vroid-KIND-*` with the destination's suffix.
    """
    method = request.method
    kind, key = PUBLISHED[method]
    temporary = request.path.with_name(
        f".vroid-{kind}-{uuid.uuid4().hex}{request.path.suffix}"
    )
    args = bridge_args(request) | {"path": rpc.wine_path(temporary)}
    try:
        result = sessions.request(session, method=method, args=args)
        try:
            os.link(temporary, request.path)
        except FileExistsError:
            raise RuntimeError(
                f"refusing to overwrite {request.path}, created while writing it"
            ) from None
        except OSError as error:
            hint = (
                ". Write to a filesystem that supports hard links"
                if error.errno in NO_HARD_LINKS
                else ""
            )
            raise RuntimeError(
                f"cannot link {temporary.name} to {request.path}: "
                f"{error.strerror}{hint}"
            ) from None
    finally:
        temporary.unlink(missing_ok=True)
    return with_path(result, key, request.path)


def run(session: sessions.Session, request: schema.Request) -> Any:
    match request:
        case schema.Launch():
            return sessions.launch(session, timeout_s=request.timeout)
        case schema.Status():
            return sessions.summary(session)
        case schema.Stop():
            return sessions.stop(session, force=request.force)
        case schema.Open() | schema.Save():
            result = sessions.request(
                session, method=request.method, args=bridge_args(request)
            )
            key = "opened" if isinstance(request, schema.Open) else "saved"
            return with_path(result, key, request.path)
        case (
            schema.Render() | schema.Thumbnails() | schema.Export() | schema.ExportVrm()
        ):
            return publish(session, request)
        case _:
            return sessions.request(
                session, method=request.method, args=bridge_args(request)
            )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in {"-h", "--help"}:
        return emit(help_text())
    if args and args[0] == "--agent-skill":
        return emit(agent_skill())
    if len(args) != 2:
        usage("expected SESSION and REQUEST")
    name, argument = args
    try:
        request = schema.parse(read_request(argument))
    except ValueError as error:
        usage(f"invalid request:\n{error}")
    try:
        session = sessions.resolve(name, cwd=Path.cwd())
    except ValueError as error:
        usage(str(error))
    try:
        raw = run(session, request)
    except (RuntimeError, OSError) as error:
        print(f"vroid-cli: {error}", file=sys.stderr)
        return 1
    # Every result, the bridge's too, must match its model, so the JSON Schema
    # that --agent-skill prints describes what is actually printed.
    adapter = schema.RESULTS[request.method]
    try:
        result = adapter.validate_python(raw)
    except ValidationError as error:
        undo = cast(dict[str, Any], raw).get("undo") if isinstance(raw, dict) else None
        print(
            f"vroid-cli: {request.method} ran, but its result does not match the "
            f"schema; inspect the session before another edit:\n"
            f"{schema.describe(error)}"
            + (
                f"\nIts undo file is {undo}; check it before applying it"
                if isinstance(undo, str)
                else ""
            ),
            file=sys.stderr,
        )
        return 1
    # Indented so saved templates diff line by line.
    return emit(adapter.dump_json(result, indent=2).decode() + "\n")


if __name__ == "__main__":
    raise SystemExit(main())

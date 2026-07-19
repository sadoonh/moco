"""Command-line interface for moco."""

from __future__ import annotations

import argparse
import importlib.util
import os
from datetime import datetime
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Protocol, Sequence

import questionary
from dotenv import dotenv_values, set_key
from questionary import Choice

from moco.backends import BACKENDS, Backend, Field


class UserCancelled(Exception):
    """Raised when a user cancels an interactive prompt."""


class PromptAdapter(Protocol):
    """Small seam around the terminal prompt implementation."""

    def select(self, message: str, choices: Sequence[tuple[str, str]]) -> str: ...

    def text(
        self,
        message: str,
        *,
        default: str = "",
        secret: bool = False,
        validate: Callable[[str], bool | str] | None = None,
    ) -> str: ...

    def confirm(self, message: str, *, default: bool) -> bool: ...


class QuestionaryPrompts:
    """Questionary adapter used by the interactive CLI."""

    @staticmethod
    def _answer(value: object) -> object:
        if value is None:
            raise UserCancelled
        return value

    def select(self, message: str, choices: Sequence[tuple[str, str]]) -> str:
        answer = questionary.select(
            message,
            choices=[Choice(title=label, value=value) for label, value in choices],
        ).ask()
        return str(self._answer(answer))

    def text(
        self,
        message: str,
        *,
        default: str = "",
        secret: bool = False,
        validate: Callable[[str], bool | str] | None = None,
    ) -> str:
        prompt = questionary.password if secret else questionary.text
        answer = prompt(message, default=default, validate=validate).ask()
        return str(self._answer(answer))

    def confirm(self, message: str, *, default: bool) -> bool:
        answer = questionary.confirm(message, default=default).ask()
        return bool(self._answer(answer))


def load_configuration(
    backend: Backend,
    env_file: Path = Path(".env"),
) -> dict[str, str]:
    """Resolve and validate one backend's environment configuration."""
    values = dotenv_values(env_file) if env_file.is_file() else {}
    configuration = {
        key: os.environ.get(key, values.get(key, "")) for key in backend.keys
    }
    return backend.validate(configuration)


def save_configuration(
    backend: Backend,
    configuration: dict[str, str],
    env_file: Path = Path(".env"),
) -> None:
    """Update one backend's keys while preserving other dotenv content."""
    env_file.parent.mkdir(parents=True, exist_ok=True)
    if not env_file.exists():
        env_file.touch()
    for key in backend.keys:
        set_key(
            str(env_file),
            key,
            configuration[key],
            quote_mode="auto",
        )


def _field_validator(field: Field) -> Callable[[str], bool | str]:
    def validate(value: str) -> bool | str:
        try:
            field.normalize(value)
        except ValueError as exc:
            return str(exc)
        return True

    return validate


def prompt_configuration(
    backend: Backend,
    prompts: PromptAdapter,
    *,
    offer_save: bool = True,
    env_file: Path = Path(".env"),
) -> dict[str, str]:
    """Collect, validate, and optionally persist backend configuration."""
    values: dict[str, str] = {}
    for field in backend.fields:
        values[field.key] = prompts.text(
            field.label,
            default=field.default or "",
            secret=field.secret,
            validate=_field_validator(field),
        )
    configuration = backend.validate(values)

    if offer_save:
        print(f"\nUpdate {env_file} with:")
        for key in backend.keys:
            print(f"  {key}")
        if prompts.confirm(
            f"Save these settings to {env_file}?",
            default=True,
        ):
            save_configuration(backend, configuration, env_file)
    return configuration


def scaffold_notebook(
    output: Path,
    *,
    backend: Backend,
    configuration: dict[str, str],
    force: bool = False,
) -> Path:
    """Validate configuration and write a backend notebook."""
    output = Path(output)
    normalized = backend.validate(configuration)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite existing file: {output}")
    output.write_text(backend.renderer(normalized), encoding="utf-8")
    return output


def _marimo_command(path: Path) -> list[str]:
    if shutil.which("marimo") is not None:
        return ["marimo", "edit", "--sandbox", str(path)]
    if importlib.util.find_spec("marimo") is not None:
        return [sys.executable, "-m", "marimo", "edit", "--sandbox", str(path)]
    raise FileNotFoundError("marimo is not available as a command or Python module")


def launch_notebook(path: Path) -> int:
    """Open a generated notebook and run its cells in marimo's editor."""
    environment = os.environ.copy()
    environment["_MARIMO_CONFIG_OVERLOAD_RUNTIME_AUTO_INSTANTIATE"] = "true"
    try:
        completed = subprocess.run(
            _marimo_command(path),
            check=False,
            env=environment,
        )
    except OSError as exc:
        print(
            f"Unable to launch marimo; ensure the 'marimo' command is installed: {exc}",
            file=sys.stderr,
        )
        return 1
    return completed.returncode


def _timestamped_output(backend: Backend) -> Path:
    """Return the backend's default output path with a datetime suffix."""
    base = backend.default_output
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return base.with_name(f"{base.stem}_{timestamp}{base.suffix}")


def _add_backend_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    backend: Backend,
) -> None:
    default_output = _timestamped_output(backend)
    parser = subparsers.add_parser(
        backend.name,
        help=f"create a SQLAlchemy starter notebook for {backend.label}",
        description=(
            f"Create a SQLAlchemy starter notebook for {backend.label} and "
            "open it in marimo."
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=default_output,
        metavar="PATH",
        help=f"notebook path to create (default: {default_output})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing output file",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--env",
        action="store_true",
        help="read backend connection settings from .env (default)",
    )
    mode.add_argument(
        "--interactive",
        action="store_true",
        help="prompt for backend connection settings",
    )
    parser.add_argument(
        "--no-launch",
        action="store_true",
        help="only write the file; do not launch marimo",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="moco",
        description="Create database-connected marimo notebooks.",
    )
    subparsers = parser.add_subparsers(dest="command")
    for backend in BACKENDS.values():
        _add_backend_parser(subparsers, backend)
    return parser


def _is_interactive_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _write_and_maybe_launch(
    backend: Backend,
    configuration: dict[str, str],
    output: Path,
    *,
    force: bool,
    launch: bool,
) -> int:
    try:
        path = scaffold_notebook(
            output,
            backend=backend,
            configuration=configuration,
            force=force,
        )
    except (FileExistsError, OSError, ValueError) as exc:
        print(f"moco: {exc}", file=sys.stderr)
        return 1
    if launch:
        print(path)
        return launch_notebook(path)
    print(f"Created {path}. Run: uv run marimo edit {path}")
    return 0


def run_wizard(
    prompts: PromptAdapter,
    *,
    env_file: Path = Path(".env"),
) -> int:
    """Run the no-argument guided connection flow."""
    backend_name = prompts.select(
        "Choose a connection",
        [(backend.label, backend.name) for backend in BACKENDS.values()],
    )
    backend = BACKENDS[backend_name]

    configuration: dict[str, str] | None = None
    try:
        detected = load_configuration(backend, env_file)
    except ValueError as exc:
        print(f"No valid {backend.label} settings found in {env_file}: {exc}")
        detected = None
    if detected and prompts.confirm(
        f"Use the detected {backend.label} settings from {env_file}?",
        default=True,
    ):
        configuration = detected
    if configuration is None:
        configuration = prompt_configuration(
            backend,
            prompts,
            offer_save=True,
            env_file=env_file,
        )

    output = _timestamped_output(backend)
    launch = True
    print(f"\nConnection: {backend.label}")
    print(f"Output: {output}")
    print("Launch marimo: yes")
    if prompts.confirm("Customize output and launch options?", default=False):
        output = Path(prompts.text("Output path", default=str(output)))
        launch = prompts.confirm("Launch marimo after generation?", default=True)

    force = False
    if output.exists():
        force = prompts.confirm(f"Replace existing file {output}?", default=False)
        if not force:
            print("moco: generation cancelled", file=sys.stderr)
            return 1
    return _write_and_maybe_launch(
        backend,
        configuration,
        output,
        force=force,
        launch=launch,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    prompts: PromptAdapter | None = None,
) -> int:
    """Run moco and return its exit status."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        if prompts is None and not _is_interactive_terminal():
            parser.print_help()
            return 2
        try:
            return run_wizard(prompts or QuestionaryPrompts())
        except (KeyboardInterrupt, UserCancelled):
            print("moco: wizard cancelled", file=sys.stderr)
            return 1
        except (OSError, ValueError) as exc:
            print(f"moco: {exc}", file=sys.stderr)
            return 1

    backend = BACKENDS[args.command]
    try:
        if args.interactive:
            if prompts is None and not _is_interactive_terminal():
                raise ValueError("--interactive requires a terminal")
            configuration = prompt_configuration(
                backend,
                prompts or QuestionaryPrompts(),
                offer_save=True,
            )
        else:
            configuration = load_configuration(backend)
    except (KeyboardInterrupt, UserCancelled):
        print("moco: configuration input cancelled", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"moco: {exc}", file=sys.stderr)
        return 1

    return _write_and_maybe_launch(
        backend,
        configuration,
        args.output,
        force=args.force,
        launch=not args.no_launch,
    )


if __name__ == "__main__":
    raise SystemExit(main())

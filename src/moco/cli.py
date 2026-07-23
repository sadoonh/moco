"""Command-line interface for moco."""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol, Sequence

import questionary
from dotenv import dotenv_values, set_key
from questionary import Choice

from moco.backends import BACKENDS, Backend, Field
from moco.profiles import (
    default_profiles_file,
    list_profiles,
    load_profile,
    profile_exists,
    save_connections,
    validate_profile_name,
)
from moco.ui import PROMPT_STYLE, ProfileSummary, ReviewSummary, WizardUI


class UserCancelled(Exception):
    """Raised when a user cancels an interactive prompt."""


class PromptAdapter(Protocol):
    """Small seam around the terminal prompt implementation."""

    def select(self, message: str, choices: Sequence[tuple[str, str]]) -> str: ...

    def multi_select(
        self, message: str, choices: Sequence[tuple[str, str]]
    ) -> list[str]: ...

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
            style=PROMPT_STYLE,
        ).ask()
        return str(self._answer(answer))

    def multi_select(
        self, message: str, choices: Sequence[tuple[str, str]]
    ) -> list[str]:
        answer = questionary.checkbox(
            message,
            choices=[Choice(title=label, value=value) for label, value in choices],
            validate=lambda selected: (
                bool(selected) or "Select at least one connection"
            ),
            style=PROMPT_STYLE,
        ).ask()
        return [str(value) for value in self._answer(answer)]

    def text(
        self,
        message: str,
        *,
        default: str = "",
        secret: bool = False,
        validate: Callable[[str], bool | str] | None = None,
    ) -> str:
        prompt = questionary.password if secret else questionary.text
        answer = prompt(
            message,
            default=default,
            validate=validate,
            style=PROMPT_STYLE,
        ).ask()
        return str(self._answer(answer))

    def confirm(self, message: str, *, default: bool) -> bool:
        answer = questionary.confirm(
            message,
            default=default,
            style=PROMPT_STYLE,
        ).ask()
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
    ui: WizardUI | None = None,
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
        if ui is None:
            print(f"\nUpdate {env_file} with:")
            for key in backend.keys:
                print(f"  {key}")
        else:
            ui.settings_to_save(env_file, backend.keys)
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
    mode.add_argument(
        "--profile",
        metavar="NAME",
        help="read connection settings from a permanent profile",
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
    subparsers.add_parser(
        "init",
        help="create a permanent connection profile",
        description="Create a named, permanent moco connection profile.",
    )
    profile_parser = subparsers.add_parser(
        "profile",
        help="inspect permanent connection profiles",
        description="Inspect permanent moco connection profiles.",
    )
    profile_commands = profile_parser.add_subparsers(
        dest="profile_command", required=True
    )
    profile_commands.add_parser(
        "list",
        help="list profiles and their stored configuration",
        description="List all permanent profiles and their stored configuration.",
    )
    for backend in BACKENDS.values():
        _add_backend_parser(subparsers, backend)
    return parser


def _format_profiles(
    profiles: dict[str, dict[str, dict[str, str]]],
) -> str:
    blocks: list[str] = []
    for name, connections in profiles.items():
        lines = [f"Profile: {name}"]
        for backend_name, backend in BACKENDS.items():
            configuration = connections.get(backend_name)
            if configuration is None:
                continue
            lines.extend(("", f"  {backend.label}"))
            for field in backend.fields:
                value = "********" if field.secret else configuration[field.key]
                lines.append(f"    {field.key}={value}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _is_interactive_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _write_and_maybe_launch(
    backend: Backend,
    configuration: dict[str, str],
    output: Path,
    *,
    force: bool,
    launch: bool,
    ui: WizardUI | None = None,
) -> int:
    try:
        path = scaffold_notebook(
            output,
            backend=backend,
            configuration=configuration,
            force=force,
        )
    except (FileExistsError, OSError, ValueError) as exc:
        if ui is None:
            print(f"moco: {exc}", file=sys.stderr)
        else:
            ui.error(str(exc))
        return 1
    if ui is not None:
        ui.created(path, launch=launch)
    elif launch:
        print(path)
    else:
        print(f"Created {path}. Run: uv run marimo edit {path}")
    return launch_notebook(path) if launch else 0


def _customize_options(
    prompts: PromptAdapter,
    output: Path,
    launch: bool,
) -> tuple[Path, bool]:
    if prompts.confirm("Customize output and launch options?", default=False):
        output = Path(prompts.text("Output path", default=str(output)))
        launch = prompts.confirm(
            "Launch marimo after generation?",
            default=launch,
        )
    return output, launch


def _confirm_overwrite(
    prompts: PromptAdapter,
    output: Path,
    *,
    force: bool,
    ui: WizardUI,
) -> bool | None:
    if force or not output.exists():
        return force
    if prompts.confirm(f"Replace existing file {output}?", default=False):
        return True
    ui.cancelled()
    return None


def _confirm_review(
    prompts: PromptAdapter,
    ui: WizardUI,
    summary: ReviewSummary,
) -> bool:
    ui.review(summary)
    if prompts.confirm("Proceed with notebook generation?", default=True):
        return True
    ui.cancelled()
    return False


def run_wizard(
    prompts: PromptAdapter,
    *,
    env_file: Path = Path(".env"),
    ui: WizardUI | None = None,
) -> int:
    """Run the no-argument guided connection flow."""
    ui = ui or WizardUI()
    ui.header()
    ui.stage(1, 5, "Connection")
    backend_name = prompts.select(
        "Choose a connection",
        [(backend.label, backend.name) for backend in BACKENDS.values()],
    )
    backend = BACKENDS[backend_name]

    ui.stage(2, 5, "Configuration")
    configuration: dict[str, str] | None = None
    try:
        detected = load_configuration(backend, env_file)
    except ValueError as exc:
        ui.notice(f"No valid {backend.label} settings found in {env_file}: {exc}")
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
            ui=ui,
        )

    ui.stage(3, 5, "Options")
    output, launch = _customize_options(
        prompts,
        _timestamped_output(backend),
        True,
    )
    overwrite = _confirm_overwrite(prompts, output, force=False, ui=ui)
    if overwrite is None:
        return 1
    force = overwrite

    ui.stage(4, 5, "Review")
    if not _confirm_review(
        prompts,
        ui,
        ReviewSummary(
            backend=backend.label,
            output=output,
            launch=launch,
        ),
    ):
        return 1

    ui.stage(5, 5, "Generate")
    return _write_and_maybe_launch(
        backend,
        configuration,
        output,
        force=force,
        launch=launch,
        ui=ui,
    )


def run_init_wizard(
    prompts: PromptAdapter,
    *,
    profiles_file: Path | None = None,
    ui: WizardUI | None = None,
) -> int:
    """Run the guided permanent-profile creation flow."""
    ui = ui or WizardUI()
    path = profiles_file or default_profiles_file()
    ui.header()
    ui.stage(1, 4, "Profile")
    name = prompts.text(
        "Profile name", validate=lambda value: _profile_name_error(value)
    )
    name = validate_profile_name(name)
    if profile_exists(name, path) and not prompts.confirm(
        f'Replace existing profile "{name}"?', default=False
    ):
        ui.cancelled("No profile was saved.")
        return 1

    ui.stage(2, 4, "Connection")
    backend_names = prompts.multi_select(
        "Choose one or more connections",
        [(backend.label, backend.name) for backend in BACKENDS.values()],
    )
    if not backend_names:
        raise ValueError("Select at least one connection")
    connections: dict[str, dict[str, str]] = {}
    for backend_name in backend_names:
        backend = BACKENDS[backend_name]
        ui.notice(f"Enter settings for {backend.label}")
        connections[backend.name] = prompt_configuration(
            backend, prompts, offer_save=False
        )

    ui.stage(3, 4, "Review")
    ui.profile_review(
        ProfileSummary(
            name=name,
            backends=tuple(BACKENDS[item].label for item in backend_names),
            path=path,
        )
    )
    if not prompts.confirm(f'Save profile "{name}"?', default=True):
        ui.cancelled("No profile was saved.")
        return 1

    ui.stage(4, 4, "Save")
    saved_path = save_connections(name, connections, path)
    ui.profile_saved(name, saved_path)
    return 0


def _profile_name_error(value: str) -> bool | str:
    try:
        validate_profile_name(value)
    except ValueError as exc:
        return str(exc)
    return True


def run_backend_wizard(
    backend: Backend,
    prompts: PromptAdapter,
    *,
    output: Path,
    force: bool,
    launch: bool,
    env_file: Path = Path(".env"),
    ui: WizardUI | None = None,
) -> int:
    """Collect configuration for a preselected backend and generate it."""
    ui = ui or WizardUI()
    ui.header()
    ui.stage(1, 4, "Configuration")
    configuration = prompt_configuration(
        backend,
        prompts,
        offer_save=True,
        env_file=env_file,
        ui=ui,
    )

    ui.stage(2, 4, "Options")
    output, launch = _customize_options(prompts, output, launch)
    overwrite = _confirm_overwrite(prompts, output, force=force, ui=ui)
    if overwrite is None:
        return 1
    force = overwrite

    ui.stage(3, 4, "Review")
    if not _confirm_review(
        prompts,
        ui,
        ReviewSummary(
            backend=backend.label,
            output=output,
            launch=launch,
        ),
    ):
        return 1

    ui.stage(4, 4, "Generate")
    return _write_and_maybe_launch(
        backend,
        configuration,
        output,
        force=force,
        launch=launch,
        ui=ui,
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
        ui = WizardUI()
        try:
            return run_wizard(prompts or QuestionaryPrompts(), ui=ui)
        except (KeyboardInterrupt, UserCancelled):
            ui.cancelled()
            return 1
        except (OSError, ValueError) as exc:
            ui.error(str(exc))
            return 1

    if args.command == "profile":
        try:
            profiles = list_profiles()
        except (OSError, ValueError) as exc:
            print(f"moco: {exc}", file=sys.stderr)
            return 1
        if profiles:
            print(_format_profiles(profiles))
        else:
            print("No profiles found.")
        return 0

    if args.command == "init":
        if prompts is None and not _is_interactive_terminal():
            print("moco: init requires a terminal", file=sys.stderr)
            return 1
        ui = WizardUI()
        try:
            return run_init_wizard(prompts or QuestionaryPrompts(), ui=ui)
        except (KeyboardInterrupt, UserCancelled):
            ui.cancelled("No profile was saved.")
            return 1
        except (OSError, ValueError) as exc:
            ui.error(str(exc))
            return 1

    backend = BACKENDS[args.command]
    if args.interactive:
        if prompts is None and not _is_interactive_terminal():
            print("moco: --interactive requires a terminal", file=sys.stderr)
            return 1
        ui = WizardUI()
        try:
            return run_backend_wizard(
                backend,
                prompts or QuestionaryPrompts(),
                output=args.output,
                force=args.force,
                launch=not args.no_launch,
                ui=ui,
            )
        except (KeyboardInterrupt, UserCancelled):
            ui.cancelled()
            return 1
        except (OSError, ValueError) as exc:
            ui.error(str(exc))
            return 1

    try:
        configuration = (
            load_profile(args.profile, backend)
            if args.profile
            else load_configuration(backend)
        )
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

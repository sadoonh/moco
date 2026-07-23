"""Persistent named connection profiles for moco."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Mapping

from moco.backends import BACKENDS, Backend

_PROFILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def default_profiles_file() -> Path:
    """Return the per-user profile store path."""
    config_home = os.environ.get("XDG_CONFIG_HOME")
    root = Path(config_home).expanduser() if config_home else Path.home() / ".config"
    return root / "moco" / "profiles.json"


def validate_profile_name(name: str) -> str:
    """Normalize and validate a profile name suitable for CLI use."""
    name = name.strip()
    if not _PROFILE_NAME.fullmatch(name):
        raise ValueError(
            "Profile name must start with a letter or number and contain only "
            "letters, numbers, dots, underscores, or hyphens"
        )
    return name


def _read_profiles(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid profile store {path}: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Invalid profile store {path}")
    return value


def profile_exists(name: str, path: Path | None = None) -> bool:
    return validate_profile_name(name) in _read_profiles(
        path or default_profiles_file()
    )


def _validated_connections(
    name: str, entry: object
) -> dict[str, dict[str, str]]:
    """Normalize and validate connections from current or legacy profile data."""
    if not isinstance(entry, dict):
        raise ValueError(f'Profile "{name}" is invalid')

    stored_connections = entry.get("connections")
    if isinstance(stored_connections, dict):
        connections = stored_connections
    else:
        # Read profiles created by moco 0.2's single-connection format.
        backend_name = entry.get("backend")
        configuration = entry.get("configuration")
        if not isinstance(backend_name, str) or not isinstance(configuration, dict):
            raise ValueError(f'Profile "{name}" is invalid')
        connections = {backend_name: configuration}

    unknown = set(connections) - set(BACKENDS)
    if unknown:
        raise ValueError(
            f'Profile "{name}" uses an unknown backend: {sorted(unknown)[0]}'
        )

    validated: dict[str, dict[str, str]] = {}
    for backend_name, backend in BACKENDS.items():
        if backend_name not in connections:
            continue
        configuration = connections[backend_name]
        if not isinstance(configuration, dict):
            raise ValueError(f'Profile "{name}" has an invalid {backend.label} connection')
        try:
            validated[backend_name] = backend.validate(configuration)
        except ValueError as exc:
            raise ValueError(
                f'Profile "{name}" has an invalid {backend.label} connection: {exc}'
            ) from exc
    if not validated:
        raise ValueError(f'Profile "{name}" has no connections')
    return validated


def list_profiles(
    path: Path | None = None,
) -> dict[str, dict[str, dict[str, str]]]:
    """Return all stored profiles and their validated connections by name."""
    profiles = _read_profiles(path or default_profiles_file())
    listed: dict[str, dict[str, dict[str, str]]] = {}
    for name in sorted(profiles):
        validate_profile_name(name)
        listed[name] = _validated_connections(name, profiles[name])
    return listed


def save_connections(
    name: str,
    connections: Mapping[str, Mapping[str, str]],
    path: Path | None = None,
) -> Path:
    """Persist one or more validated connections under a profile name."""
    name = validate_profile_name(name)
    if not connections:
        raise ValueError("A profile must contain at least one connection")
    validated: dict[str, dict[str, str]] = {}
    for backend_name, configuration in connections.items():
        backend = BACKENDS.get(backend_name)
        if backend is None:
            raise ValueError(f"Unknown backend: {backend_name}")
        validated[backend_name] = backend.validate(configuration)
    profile_path = path or default_profiles_file()
    profiles = _read_profiles(profile_path)
    profiles[name] = {"connections": validated}
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = profile_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(profiles, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(profile_path)
    profile_path.chmod(0o600)
    return profile_path


def save_profile(
    name: str,
    backend: Backend,
    configuration: Mapping[str, str],
    path: Path | None = None,
) -> Path:
    """Persist a single connection; retained as a programmatic convenience."""
    return save_connections(name, {backend.name: configuration}, path)


def load_profile(
    name: str,
    backend: Backend,
    path: Path | None = None,
) -> dict[str, str]:
    """Load a named profile, checking its backend and environment overrides."""
    name = validate_profile_name(name)
    profile_path = path or default_profiles_file()
    entry = _read_profiles(profile_path).get(name)
    if not isinstance(entry, dict):
        raise ValueError(f'Profile "{name}" was not found in {profile_path}')
    connections = entry.get("connections")
    if isinstance(connections, dict):
        values = connections.get(backend.name)
        if not isinstance(values, dict):
            raise ValueError(f'Profile "{name}" has no {backend.label} connection')
    else:
        # Read profiles created by moco 0.2's single-connection format.
        stored_backend = entry.get("backend")
        if stored_backend != backend.name:
            label = BACKENDS.get(str(stored_backend))
            actual = label.label if label else str(stored_backend)
            raise ValueError(f'Profile "{name}" uses {actual}, not {backend.label}')
        values = entry.get("configuration")
        if not isinstance(values, dict):
            raise ValueError(f'Profile "{name}" is invalid')
    merged = {key: os.environ.get(key, values.get(key, "")) for key in backend.keys}
    return backend.validate(merged)

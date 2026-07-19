"""Command-line interface for generating database marimo notebooks."""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from dotenv import dotenv_values
from getpass import getpass
from pathlib import Path
from typing import Mapping, Sequence

CREDENTIAL_KEYS = ("HOST", "DATABASE", "PORT", "USERNAME", "PASSWORD")
ATHENA_REQUIRED_KEYS = (
    "AWS_REGION",
    "ATHENA_DATABASE",
    "ATHENA_S3_STAGING_DIR",
)
ATHENA_DEFAULTS = {
    "ATHENA_CATALOG": "AwsDataCatalog",
    "ATHENA_WORKGROUP": "primary",
}

POSTGRES_TEMPLATE = '''# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "marimo",
#     "sqlalchemy",
#     "psycopg2-binary",
#     "pandas",
#     "altair",
# ]
# ///

import marimo

__generated_with = "0.23.14"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import os
    import sqlalchemy

    _password = os.environ.get("POSTGRES_PASSWORD", "db_pass")
    DATABASE_URL = sqlalchemy.URL.create(
        drivername="postgresql+psycopg2",
        username="db_user",
        password=_password,
        host="db_host",
        port=5432,
        database="db",
    )
    engine = sqlalchemy.create_engine(DATABASE_URL)

    database_connection_string = (
        "-Connection-\\n"
        f"Database: {DATABASE_URL.database}\\n"
        f"Username: {DATABASE_URL.username}"
    )


@app.cell
def _(database_connection_string):
    import pandas as pd
    import altair as alt
    import marimo as mo
    print(database_connection_string)
    return


if __name__ == "__main__":
    app.run()
'''


def _validate_credentials(credentials: Mapping[str, str]) -> dict[str, str]:
    missing = []
    for key in CREDENTIAL_KEYS:
        value = credentials.get(key)
        if not isinstance(value, str) or not value.strip():
            missing.append(key)
    if missing:
        raise ValueError(
            "Missing PostgreSQL credential(s): " + ", ".join(missing)
        )

    normalized = {key: credentials[key] for key in CREDENTIAL_KEYS}
    try:
        port = int(normalized["PORT"])
    except ValueError as exc:
        raise ValueError("PORT must be a number between 1 and 65535") from exc
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be a number between 1 and 65535")
    normalized["PORT"] = str(port)
    return normalized


def load_env_credentials(env_file: Path = Path(".env")) -> dict[str, str]:
    """Load HOST, DATABASE, PORT, USERNAME, and PASSWORD from .env."""
    values = dotenv_values(env_file) if env_file.is_file() else {}
    credentials = {
        key: os.environ.get(key, values.get(key, ""))
        for key in CREDENTIAL_KEYS
    }
    return _validate_credentials(credentials)


def prompt_credentials() -> dict[str, str]:
    """Prompt for all PostgreSQL connection fields in the terminal."""
    credentials = {
        "HOST": input("Host: "),
        "DATABASE": input("Database: "),
        "PORT": input("Port: "),
        "USERNAME": input("Username: "),
        "PASSWORD": getpass("Password: "),
    }
    return _validate_credentials(credentials)


def _validate_athena_configuration(
    configuration: Mapping[str, str],
) -> dict[str, str]:
    missing = [
        key
        for key in ATHENA_REQUIRED_KEYS
        if not isinstance(configuration.get(key), str)
        or not configuration[key].strip()
    ]
    if missing:
        raise ValueError(
            "Missing Athena configuration value(s): " + ", ".join(missing)
        )

    staging_dir = configuration["ATHENA_S3_STAGING_DIR"].strip()
    if (
        not staging_dir.startswith("s3://")
        or not staging_dir[5:].split("/", 1)[0]
    ):
        raise ValueError("ATHENA_S3_STAGING_DIR must be an s3:// URI")

    normalized = {
        key: configuration[key].strip() for key in ATHENA_REQUIRED_KEYS
    }
    for key, default in ATHENA_DEFAULTS.items():
        value = configuration.get(key, default)
        normalized[key] = (
            value.strip()
            if isinstance(value, str) and value.strip()
            else default
        )
    return normalized


def load_athena_env_configuration(
    env_file: Path = Path(".env"),
) -> dict[str, str]:
    """Load Athena connection settings from the environment and a dotenv file."""
    values = dotenv_values(env_file) if env_file.is_file() else {}
    keys = (*ATHENA_REQUIRED_KEYS, *ATHENA_DEFAULTS)
    configuration = {
        key: os.environ.get(key, values.get(key, "")) for key in keys
    }
    return _validate_athena_configuration(configuration)


def prompt_athena_configuration() -> dict[str, str]:
    """Prompt for non-secret Athena connection settings."""
    configuration = {
        "AWS_REGION": input("AWS region: "),
        "ATHENA_DATABASE": input("Athena database: "),
        "ATHENA_S3_STAGING_DIR": input("S3 staging directory: "),
        "ATHENA_CATALOG": input("Catalog [AwsDataCatalog]: "),
        "ATHENA_WORKGROUP": input("Workgroup [primary]: "),
    }
    return _validate_athena_configuration(configuration)


def _render_notebook(credentials: Mapping[str, str]) -> str:
    """Render a notebook with literal connection credentials."""
    port = int(credentials["PORT"])
    return f'''# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "marimo",
#     "sqlalchemy",
#     "psycopg2-binary",
#     "pandas",
#     "altair",
# ]
# ///

import marimo

__generated_with = "0.23.14"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import sqlalchemy

    DATABASE_URL = sqlalchemy.URL.create(
        drivername="postgresql+psycopg2",
        username={credentials["USERNAME"]!r},
        password={credentials["PASSWORD"]!r},
        host={credentials["HOST"]!r},
        port={port},
        database={credentials["DATABASE"]!r},
    )
    engine = sqlalchemy.create_engine(DATABASE_URL)

    database_connection_string = (
        "-Connection-\\n"
        f"Database: {{DATABASE_URL.database}}\\n"
        f"Username: {{DATABASE_URL.username}}"
    )


@app.cell
def _(database_connection_string):
    import pandas as pd
    import altair as alt
    import marimo as mo
    print(database_connection_string)
    return


if __name__ == "__main__":
    app.run()
'''


def _render_athena_notebook(configuration: Mapping[str, str]) -> str:
    """Render an Athena notebook without persisting AWS credentials."""
    config = _validate_athena_configuration(configuration)
    return f'''# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "marimo",
#     "PyAthena[SQLAlchemy]",
#     "botocore[crt]",
#     "pandas",
#     "altair",
# ]
# ///

import marimo

__generated_with = "0.23.14"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import sqlalchemy

    ATHENA_URL = sqlalchemy.URL.create(
        drivername="awsathena+rest",
        host="athena.{config["AWS_REGION"]}.amazonaws.com",
        port=443,
        database={config["ATHENA_DATABASE"]!r},
        query={{
            "s3_staging_dir": {config["ATHENA_S3_STAGING_DIR"]!r},
            "region_name": {config["AWS_REGION"]!r},
            "catalog_name": {config["ATHENA_CATALOG"]!r},
            "work_group": {config["ATHENA_WORKGROUP"]!r},
        }},
    )
    engine = sqlalchemy.create_engine(ATHENA_URL)

    database_connection_string = (
        "-Connection-\\n"
        f"Database: {{ATHENA_URL.database}}\\n"
        f"Region: {{ATHENA_URL.query['region_name']}}\\n"
        f"Catalog: {{ATHENA_URL.query['catalog_name']}}\\n"
        f"Workgroup: {{ATHENA_URL.query['work_group']}}"
    )


@app.cell
def _(database_connection_string):
    import pandas as pd
    import altair as alt
    import marimo as mo
    print(database_connection_string)
    return


if __name__ == "__main__":
    app.run()
'''


def _write_notebook(output: Path, content: str, *, force: bool) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite existing file: {output}")
    output.write_text(content, encoding="utf-8")
    return output


def scaffold_notebook(
    output: Path,
    *,
    force: bool = False,
    credentials: Mapping[str, str] | None = None,
) -> Path:
    """Write a PostgreSQL notebook to *output*."""
    content = (
        POSTGRES_TEMPLATE
        if credentials is None
        else _render_notebook(_validate_credentials(credentials))
    )
    return _write_notebook(output, content, force=force)


def scaffold_athena_notebook(
    output: Path,
    *,
    force: bool = False,
    configuration: Mapping[str, str],
) -> Path:
    """Write an AWS Athena notebook to *output*."""
    return _write_notebook(
        output,
        _render_athena_notebook(configuration),
        force=force,
    )


def _marimo_command(path: Path) -> list[str]:
    """Return the available command for launching marimo."""
    if shutil.which("marimo") is not None:
        return ["marimo", "edit", "--sandbox", str(path)]
    if importlib.util.find_spec("marimo") is not None:
        return [sys.executable, "-m", "marimo", "edit", "--sandbox", str(path)]
    raise FileNotFoundError(
        "marimo is not available as a command or Python module"
    )


def launch_notebook(path: Path) -> int:
    """Open a generated notebook in marimo's sandbox editor."""
    try:
        completed = subprocess.run(_marimo_command(path), check=False)
    except OSError as exc:
        print(
            f"Unable to launch marimo; ensure the 'marimo' command is installed: {exc}",
            file=sys.stderr,
        )
        return 1
    return completed.returncode


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create PostgreSQL or AWS Athena SQLAlchemy starter notebooks for marimo."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    postgres = subparsers.add_parser(
        "postgres",
        help="create a PostgreSQL/SQLAlchemy starter notebook",
        description="Create a PostgreSQL/SQLAlchemy starter notebook and open it in marimo.",
    )
    postgres.add_argument(
        "--output",
        type=Path,
        default=Path("postgres_notebook.py"),
        metavar="PATH",
        help="notebook path to create (default: postgres_notebook.py)",
    )
    postgres.add_argument(
        "--force",
        action="store_true",
        help="replace an existing output file",
    )
    mode = postgres.add_mutually_exclusive_group()
    mode.add_argument(
        "--env",
        action="store_true",
        help="read HOST, DATABASE, PORT, USERNAME, and PASSWORD from .env (default)",
    )
    mode.add_argument(
        "--interactive",
        action="store_true",
        help="prompt for Host, Database, Port, Username, and Password",
    )
    postgres.add_argument(
        "--no-launch",
        action="store_true",
        help="only write the file; do not launch marimo",
    )

    athena = subparsers.add_parser(
        "athena",
        help="create an AWS Athena/SQLAlchemy starter notebook",
        description="Create an AWS Athena/SQLAlchemy starter notebook and open it in marimo.",
    )
    athena.add_argument(
        "--output",
        type=Path,
        default=Path("athena_notebook.py"),
        metavar="PATH",
        help="notebook path to create (default: athena_notebook.py)",
    )
    athena.add_argument(
        "--force",
        action="store_true",
        help="replace an existing output file",
    )
    athena_mode = athena.add_mutually_exclusive_group()
    athena_mode.add_argument(
        "--env",
        action="store_true",
        help="read Athena settings from .env (default)",
    )
    athena_mode.add_argument(
        "--interactive",
        action="store_true",
        help="prompt for Athena connection settings",
    )
    athena.add_argument(
        "--no-launch",
        action="store_true",
        help="only write the file; do not launch marimo",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``marimo-template`` command and return its exit status."""
    args = _build_parser().parse_args(argv)
    if args.command == "postgres":
        try:
            credentials = (
                prompt_credentials()
                if args.interactive
                else load_env_credentials()
            )
            path = scaffold_notebook(
                args.output,
                force=args.force,
                credentials=credentials,
            )
        except (EOFError, KeyboardInterrupt):
            print("marimo-template: credential input cancelled", file=sys.stderr)
            return 1
        except (FileExistsError, OSError, ValueError) as exc:
            print(f"marimo-template: {exc}", file=sys.stderr)
            return 1
        print(path)
        if args.no_launch:
            return 0
        return launch_notebook(path)
    if args.command == "athena":
        try:
            configuration = (
                prompt_athena_configuration()
                if args.interactive
                else load_athena_env_configuration()
            )
            path = scaffold_athena_notebook(
                args.output,
                force=args.force,
                configuration=configuration,
            )
        except (EOFError, KeyboardInterrupt):
            print("marimo-template: configuration input cancelled", file=sys.stderr)
            return 1
        except (FileExistsError, OSError, ValueError) as exc:
            print(f"marimo-template: {exc}", file=sys.stderr)
            return 1
        print(path)
        if args.no_launch:
            return 0
        return launch_notebook(path)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

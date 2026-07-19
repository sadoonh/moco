"""Connection backend definitions for moco."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping


Validator = Callable[[str], str | None]
Renderer = Callable[[Mapping[str, str]], str]


@dataclass(frozen=True)
class Field:
    """One backend configuration field."""

    key: str
    label: str
    default: str | None = None
    secret: bool = False
    validator: Validator | None = None

    def normalize(self, value: object) -> str:
        normalized = value.strip() if isinstance(value, str) else ""
        if not normalized and self.default is not None:
            normalized = self.default
        if not normalized:
            raise ValueError(f"Missing {self.key}")
        if self.validator:
            error = self.validator(normalized)
            if error:
                raise ValueError(error)
        return normalized


@dataclass(frozen=True)
class Backend:
    """A connection backend's complete configuration interface."""

    name: str
    label: str
    default_output: Path
    fields: tuple[Field, ...]
    renderer: Renderer

    def validate(self, values: Mapping[str, object]) -> dict[str, str]:
        errors: list[str] = []
        configuration: dict[str, str] = {}
        for field in self.fields:
            try:
                configuration[field.key] = field.normalize(values.get(field.key))
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            raise ValueError("; ".join(errors))
        return configuration

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(field.key for field in self.fields)


def _port_error(value: str) -> str | None:
    try:
        port = int(value)
    except ValueError:
        return "POSTGRES_PORT must be a number between 1 and 65535"
    if not 1 <= port <= 65535:
        return "POSTGRES_PORT must be a number between 1 and 65535"
    return None


def _s3_error(value: str) -> str | None:
    if value.startswith("s3://") and value[5:].split("/", 1)[0]:
        return None
    return "ATHENA_S3_STAGING_DIR must be an s3:// URI"


def _render_postgres(configuration: Mapping[str, str]) -> str:
    port = int(configuration["POSTGRES_PORT"])
    return f"""# /// script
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
        username={configuration["POSTGRES_USERNAME"]!r},
        password={configuration["POSTGRES_PASSWORD"]!r},
        host={configuration["POSTGRES_HOST"]!r},
        port={port},
        database={configuration["POSTGRES_DATABASE"]!r},
    )
    engine = sqlalchemy.create_engine(DATABASE_URL)

    try:
        with engine.connect() as connection:
            connection.execute(sqlalchemy.text("SELECT 1"))
    except Exception:
        connection_status = "🔴 Connection Failed"
    else:
        connection_status = "🟢 Connected"

    database_connection_string = (
        f"{{connection_status}}\\n"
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
"""


def _render_athena(configuration: Mapping[str, str]) -> str:
    region = configuration["AWS_REGION"]
    return f"""# /// script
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
        host="athena.{region}.amazonaws.com",
        port=443,
        database={configuration["ATHENA_DATABASE"]!r},
        query={{
            "s3_staging_dir": {configuration["ATHENA_S3_STAGING_DIR"]!r},
            "region_name": {region!r},
            "catalog_name": {configuration["ATHENA_CATALOG"]!r},
            "work_group": {configuration["ATHENA_WORKGROUP"]!r},
        }},
    )
    engine = sqlalchemy.create_engine(ATHENA_URL)

    try:
        with engine.connect() as connection:
            connection.execute(sqlalchemy.text("SELECT 1"))
    except Exception:
        connection_status = "🔴 Connection Failed"
    else:
        connection_status = "🟢 Connected"

    database_connection_string = (
        f"{{connection_status}}\\n"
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
"""


POSTGRES = Backend(
    name="postgres",
    label="PostgreSQL",
    default_output=Path("postgres_notebook.py"),
    fields=(
        Field("POSTGRES_HOST", "Host"),
        Field("POSTGRES_DATABASE", "Database"),
        Field("POSTGRES_PORT", "Port", default="5432", validator=_port_error),
        Field("POSTGRES_USERNAME", "Username"),
        Field("POSTGRES_PASSWORD", "Password", secret=True),
    ),
    renderer=_render_postgres,
)

ATHENA = Backend(
    name="athena",
    label="AWS Athena",
    default_output=Path("athena_notebook.py"),
    fields=(
        Field("AWS_REGION", "AWS region"),
        Field("ATHENA_DATABASE", "Athena database"),
        Field(
            "ATHENA_S3_STAGING_DIR",
            "S3 staging directory",
            validator=_s3_error,
        ),
        Field("ATHENA_CATALOG", "Catalog", default="AwsDataCatalog"),
        Field("ATHENA_WORKGROUP", "Workgroup", default="primary"),
    ),
    renderer=_render_athena,
)

BACKENDS = {backend.name: backend for backend in (POSTGRES, ATHENA)}

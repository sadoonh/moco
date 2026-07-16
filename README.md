# marimo-template

Create a marimo notebook with a PostgreSQL SQLAlchemy connection.

## Install

From this repository:

```bash
uv tool install .
```

Or install with pip:

```bash
python -m pip install .
```

The launcher uses the installed `marimo` command when it is on `PATH`. With `uv tool install .`, it can invoke marimo through the tool's Python environment automatically.

## Use `.env` credentials

Create a `.env` file in the directory where you run the command:

```dotenv
HOST=db_host
DATABASE=db
PORT=5432
USERNAME=db_user
PASSWORD=your-password
```

Generate the notebook and open it in marimo:

```bash
marimo-template postgres --env
```

`--env` is the default, so this is equivalent:

```bash
marimo-template postgres
```

The five values are copied into the generated notebook. The notebook creates a SQLAlchemy engine but does not run a query automatically.

The generated notebook also includes starter imports for `pandas`, `altair`, and
the `marimo` UI API. Because the notebook is launched with `--sandbox`, marimo
uses `uv` to install the packages listed in the notebook's inline dependency
metadata into an isolated environment. The first launch may take longer while
that environment is created. `uv` must be installed for sandboxed dependency
management.

## Enter credentials interactively

Use `--interactive` to enter all connection values in the terminal:

```bash
marimo-template postgres --interactive
```

The prompts are:

```text
Host:
Database:
Port:
Username:
Password:
```

The password prompt does not echo the password. All five values are written into the generated notebook.

## Options

```text
--env           Read HOST, DATABASE, PORT, USERNAME, and PASSWORD from .env
--interactive   Prompt for all five connection values
--output PATH   Write to PATH instead of postgres_notebook.py
--force         Replace an existing output file
--no-launch     Write the notebook without opening marimo
```

Use `--no-launch` with either credential mode:

```bash
marimo-template postgres \
  --interactive \
  --output notebooks/postgres.py \
  --no-launch
```

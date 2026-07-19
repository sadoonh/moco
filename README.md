# marimo-template

Create marimo notebooks with PostgreSQL or AWS Athena SQLAlchemy connections.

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

## Connect to PostgreSQL with `.env` credentials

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

## Connect to AWS Athena

Authenticate using the standard AWS credential chain. For example, with AWS IAM
Identity Center (SSO):

```bash
aws sso login --profile analytics
export AWS_PROFILE=analytics
```

Create a `.env` containing the non-secret Athena connection settings:

```dotenv
AWS_REGION=us-east-1
ATHENA_DATABASE=analytics
ATHENA_S3_STAGING_DIR=s3://query-results/athena/
ATHENA_CATALOG=AwsDataCatalog
ATHENA_WORKGROUP=primary
```

`ATHENA_CATALOG` and `ATHENA_WORKGROUP` are optional and default to
`AwsDataCatalog` and `primary`. Generate and open the notebook with:

```bash
marimo-template athena
```

Or enter the settings interactively:

```bash
marimo-template athena --interactive
```

The generated notebook uses PyAthena's SQLAlchemy dialect. AWS credentials and
profiles are not copied into it; boto3 resolves them when the notebook runs.
The sandbox includes botocore's CRT extra so credentials created by both AWS SSO
and the newer AWS Login provider can be loaded. Creating the engine does not
execute a query or test the connection.

The generated notebooks also include starter imports for `pandas`, `altair`, and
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
--env           Read backend connection settings from .env
--interactive   Prompt for backend connection settings
--output PATH   Write to PATH instead of the backend's default notebook path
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

# moco

Create database-connected marimo notebooks through a guided connection wizard or a scriptable CLI.

## Install

From this repository:

```bash
uv tool install .
```

Or with pip:

```bash
python -m pip install .
```

## Guided setup

Run `moco` without arguments when you do not know which options to use:

```bash
moco
```

The sequential wizard lets you:

1. choose PostgreSQL or AWS Athena
2. use valid settings detected from `.env` or enter them manually
3. optionally save manual settings to `.env`
4. review the default notebook and launch behavior
5. customize the output path or disable launching

The wizard requires an interactive terminal. In scripts and CI, use an explicit backend and mode.

Interactive flows use a minimal Rich presentation with stage indicators and a final review panel. The review shows the backend, output path, and launch preference without displaying connection fields or values. Backend-specific interactive commands use the same presentation while skipping backend selection:

```bash
moco postgres --interactive
moco athena --interactive
```

Non-interactive backend commands retain plain, script-friendly output.

## Permanent profiles

Create a named connection profile with the guided init wizard:

```bash
moco init
```

The wizard asks for a profile name, lets you select one or more connection
backends, and collects settings for each selection. It then shows a non-secret
review before saving all connections under the same profile. Profiles are stored in
`~/.config/moco/profiles.json` (or `$XDG_CONFIG_HOME/moco/profiles.json`) with
user-only file permissions.

List all stored profiles and their configurations:

```bash
moco profile list
```

Secret fields, such as PostgreSQL passwords, are displayed as `********`.

Use any connection stored in a profile by invoking its backend:

```bash
moco postgres --profile work-postgres
moco athena --profile analytics
```

Environment variables override values saved in the selected profile. Profile
names may contain letters, numbers, dots, underscores, and hyphens. PostgreSQL
passwords are stored in the profile file, so treat it as sensitive. Athena
continues to use the standard AWS credential chain rather than storing AWS
access keys or session tokens.

## PostgreSQL

Create a `.env` in the directory where you run `moco`:

```dotenv
POSTGRES_HOST=db_host
POSTGRES_DATABASE=db
POSTGRES_PORT=5432
POSTGRES_USERNAME=db_user
POSTGRES_PASSWORD=your-password
```

Generate and launch a notebook:

```bash
moco postgres --env
```

`--env` is the default, so this is equivalent:

```bash
moco postgres
```

To enter the values through guided prompts instead:

```bash
moco postgres --interactive
```

PostgreSQL credentials are copied into the generated notebook. The notebook creates a SQLAlchemy engine but does not explicitly run a query.

## AWS Athena

Authenticate using the standard AWS credential chain. For example, with AWS IAM Identity Center:

```bash
aws sso login --profile analytics
export AWS_PROFILE=analytics
```

Add the non-secret connection settings to `.env`:

```dotenv
AWS_REGION=us-east-1
ATHENA_DATABASE=analytics
ATHENA_S3_STAGING_DIR=s3://query-results/athena/
ATHENA_CATALOG=AwsDataCatalog
ATHENA_WORKGROUP=primary
```

`ATHENA_CATALOG` and `ATHENA_WORKGROUP` are optional and default to `AwsDataCatalog` and `primary`.

Generate and launch a notebook:

```bash
moco athena
```

Or enter the settings interactively:

```bash
moco athena --interactive
```

The generated notebook uses PyAthena's SQLAlchemy dialect. AWS credentials and profiles are not copied into it; boto3 resolves them when the notebook runs. The sandbox includes botocore's CRT extra for both AWS SSO and the newer AWS Login provider.

## Common options

```text
--env           Read backend connection settings from .env (default)
--interactive   Prompt for backend connection settings
--profile NAME  Read settings from a permanent profile
--output PATH   Set the generated notebook path
--force         Replace an existing output file
--no-launch     Write the notebook without opening marimo
```

Without `--output`, filenames include a local `YYYYMMDD_HHMMSS` datetime
suffix, such as `athena_notebook_20260719_013000.py`. With `--no-launch`, moco
prints the command you can use to open the generated notebook later.

Example:

```bash
moco athena \
  --env \
  --output notebooks/athena.py \
  --no-launch
```

Generated notebooks include PEP 723 dependency metadata and starter imports for pandas, Altair, and marimo. They launch with `marimo edit --sandbox` and automatically execute their cells on startup, so `uv` must be installed for isolated dependency management.

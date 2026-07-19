# ADR 0001: Add an AWS Athena marimo template

- Status: Accepted
- Date: 2026-07-18

## Context

The project currently generates a PostgreSQL notebook with a SQLAlchemy engine. Users also need a generated marimo notebook that connects to AWS Athena while preserving the existing command-line workflow. The command examples below use the project's current `moco` name from ADR 0002.

Athena authentication differs from PostgreSQL authentication. AWS credentials may be supplied by SSO, shared AWS configuration files, environment variables, container credentials, or IAM roles. Copying these credentials into a generated notebook would be insecure and would interfere with credential refresh.

Athena query execution also requires an AWS region, database, and S3 query-results staging directory. Catalog and workgroup have conventional defaults.

## Decision

Add an `athena` subcommand alongside `postgres`:

```bash
moco athena
```

It generates `athena_notebook.py` by default and supports the existing common options:

```text
--env
--interactive
--output PATH
--force
--no-launch
```

The Athena notebook will use PyAthena's SQLAlchemy dialect and expose an `engine`. It will not execute a query or test the connection automatically.

### Configuration

The CLI requires:

- `AWS_REGION`
- `ATHENA_DATABASE`
- `ATHENA_S3_STAGING_DIR`

The CLI accepts these optional settings:

- `ATHENA_CATALOG`, defaulting to `AwsDataCatalog`
- `ATHENA_WORKGROUP`, defaulting to `primary`

Environment mode is the default. Interactive mode prompts for the same values. Resolved settings are copied into the generated notebook as literals, consistent with the PostgreSQL generator.

### Authentication

AWS authentication remains external to both the generator and generated notebook. The notebook uses the standard boto3 credential provider chain, supporting mechanisms such as:

- AWS IAM Identity Center (SSO)
- `~/.aws/credentials` and `~/.aws/config`
- `AWS_PROFILE` and standard AWS environment variables
- IAM roles and container or instance credentials

The CLI will not prompt for, validate, copy, or embed AWS access keys, session tokens, SSO tokens, or profile names. For example, users may authenticate and select a profile before launching:

```bash
aws sso login --profile analytics
AWS_PROFILE=analytics moco athena
```

### Notebook contents

The generated notebook will mirror the PostgreSQL starter where appropriate. It contains:

- the PyAthena and SQLAlchemy dependencies in PEP 723 metadata
- botocore's CRT extra for compatibility with the AWS Login credential provider
- a SQLAlchemy `engine`
- a printed non-secret connection summary
- starter imports for pandas, Altair, and marimo
- no sample query or markdown cells

### Design boundary

Athena and PostgreSQL retain backend-specific configuration validation and notebook rendering. They share only genuinely common output and marimo-launching behavior. A generic provider framework will not be introduced as part of this change.

## Consequences

### Positive

- AWS credentials are not persisted in generated source files.
- Existing AWS authentication and refresh behavior works without a new credential model.
- Athena presents the same central SQLAlchemy engine abstraction as PostgreSQL.
- The CLI remains familiar while avoiding premature provider abstractions.

### Negative

- A generated notebook depends on valid AWS credentials being available when it runs.
- Creating the engine does not prove that credentials, S3 permissions, Athena permissions, or workgroup settings are valid.
- Backend-specific rendering introduces some deliberate duplication.
- Literal non-secret configuration must be regenerated or edited when the target Athena environment changes.

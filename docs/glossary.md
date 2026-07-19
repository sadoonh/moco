# Glossary

## Backend configuration

The fields, defaults, validation rules, environment keys, and notebook-rendering inputs belonging to one connection backend. PostgreSQL and AWS Athena have separate backend configurations.

## Connection wizard

The sequential Questionary flow opened by running `moco` without a subcommand. It selects a backend, resolves or collects configuration, optionally persists manual input, reviews output options, and generates a notebook.

## Athena connection configuration

The non-secret values needed to construct an Athena SQLAlchemy engine: AWS region, Athena database, S3 staging directory, catalog, and workgroup. The generator resolves these values and writes them into the generated notebook.

## AWS credential provider chain

The ordered credential discovery behavior used by boto3 and the AWS SDK. It can obtain temporary or long-lived credentials from environment variables, shared AWS files, IAM Identity Center (SSO), container metadata, instance metadata, and other standard sources. It is the sole authentication mechanism for the Athena notebook.

## Backend

A database-specific notebook target supported by `moco`. PostgreSQL and Athena are separate backends with their own configuration rules and renderers.

## Catalog

An Athena data catalog containing database and table metadata. The Athena template defaults to `AwsDataCatalog`.

## Database

For Athena, the schema selected within a catalog for unqualified table names. It is not a PostgreSQL-style server or credential store.

## Explicit mode

A direct invocation such as `moco postgres --env` or `moco athena --interactive`. Explicit modes skip some or all discovery steps and provide stable paths for regular users and automation.

## Generated notebook

The Python source file emitted by `moco` and opened by marimo. It includes PEP 723 dependencies, resolved connection configuration, and starter analysis imports.

## Interactive flow

A guided invocation rendered with Rich and Questionary. This includes bare `moco` and backend-specific `--interactive` commands. Non-interactive explicit modes retain plain terminal output.

## moco

The project, Python distribution, package, and executable for creating database-connected marimo notebooks. Its name is derived from “marimo connect.”

## Questionary

The required Python terminal-interface library used by `moco` for sequential selection lists, validated fields, confirmations, and password input.

## Review summary

The non-secret confirmation panel shown before interactive notebook generation. It contains the backend, output path, and launch preference, but no connection fields or values.

## Rich

The presentation library used around Questionary prompts to render the interactive wizard's header, stage indicators, review, and result panels. It is not used for script-oriented explicit output.

## S3 staging directory

An `s3://` location where Athena writes query results. The Athena template requires it explicitly even if a workgroup could supply a result location.

## SQLAlchemy engine

The common connection abstraction exposed by generated PostgreSQL and Athena notebooks. For Athena it is backed by PyAthena's SQLAlchemy dialect.

## Standard AWS environment

AWS configuration available to the generated notebook at runtime, including shared configuration files, `AWS_PROFILE`, temporary session variables, and role-provided credentials. It is inherited rather than copied into the notebook.

## Workgroup

An Athena execution context that can enforce query settings, limits, and result-location behavior. The Athena template defaults to `primary`.

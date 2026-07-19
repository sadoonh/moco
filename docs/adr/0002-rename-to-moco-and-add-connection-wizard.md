# ADR 0002: Rename the project to moco and add a guided connection wizard

- Status: Accepted
- Date: 2026-07-18

## Context

The existing project name and command, `marimo-template`, describe how the tool works rather than the user's goal. The product is becoming a focused connection wizard for creating database-connected marimo notebooks. New or occasional users need a discoverable path that does not require knowing the available backends, environment variables, or CLI flags. Regular users and automation still need deterministic subcommands and `.env` input.

A terminal UI could be implemented with Gum, Questionary, prompt_toolkit, or Textual. Gum is polished but requires a separately installed executable. Textual provides a full-screen application but is disproportionate to a short sequence of selections and fields. Direct prompt_toolkit usage would require building interaction behavior that Questionary already supplies.

## Decision

### Product and command name

Rename the project completely to `moco`, derived from “marimo connect.” This includes:

- the Python distribution and project name
- the Python package/module
- the primary executable
- user-facing messages and documentation
- code and test references
- the repository name when it is renamed remotely

Do not retain `marimo-template` as a compatibility alias. The supported command surface becomes:

```bash
moco
moco postgres --env
moco postgres --interactive
moco athena --env
moco athena --interactive
```

### Guided wizard

Running `moco` without a subcommand opens a sequential Questionary interface. Questionary is a required project dependency and an implementation detail; users do not install or invoke it separately.

The wizard:

1. lets the user select PostgreSQL or AWS Athena
2. checks `.env` for a valid configuration for that backend
3. offers a valid detected configuration or guides manual entry
4. validates manual fields inline
5. asks whether to save manually entered settings to `.env`, defaulting to yes
6. presents a concise review of the intended notebook
7. offers advanced output-path and launch options
8. generates the notebook and launches marimo unless the user chooses otherwise

The first release supports only PostgreSQL and AWS Athena. Backend-specific field definitions, defaults, validation, notebook rendering, and environment persistence sit behind a small internal backend interface so another backend can be added without changing the wizard flow.

When standard input or output is not an interactive terminal, bare `moco` prints help and exits instead of attempting to open Questionary. Automation must use an explicit backend and mode.

### Explicit modes

Explicit modes remain available for experienced users and automation:

- `moco BACKEND --env` is non-interactive and reads `.env` using the current directory.
- `moco BACKEND --interactive` skips backend selection and `.env` detection, then uses the same Questionary fields, validation, and optional `.env` saving as the main wizard.
- Existing output, force, and no-launch options remain available.

### Environment persistence

PostgreSQL environment variables become backend-specific:

```dotenv
POSTGRES_HOST=
POSTGRES_DATABASE=
POSTGRES_PORT=
POSTGRES_USERNAME=
POSTGRES_PASSWORD=
```

The old generic `HOST`, `DATABASE`, `PORT`, `USERNAME`, and `PASSWORD` variables are removed without fallback behavior.

Athena retains:

```dotenv
AWS_REGION=
ATHENA_DATABASE=
ATHENA_S3_STAGING_DIR=
ATHENA_CATALOG=AwsDataCatalog
ATHENA_WORKGROUP=primary
```

When saving manual input, `moco` updates only the selected backend's keys. It preserves unrelated variables and comments in an existing `.env`. A single summary identifies keys that will be added or updated.

PostgreSQL credentials continue to be copied into generated notebooks. No additional warning is shown because `moco` is an internal tool operating under the existing credential model. Athena credentials remain external and continue using the standard AWS credential provider chain.

### Connection behavior

The wizard validates configuration values but does not test a database connection. Connection testing would require installing every backend driver into the CLI environment, duplicate notebook behavior, and prevent offline generation. The generated notebook or marimo's SQLAlchemy inspection establishes the actual connection.

## Consequences

### Positive

- New users can discover backends and configuration requirements by running one short command.
- Regular users and automation retain direct, deterministic CLI paths.
- The terminal interface is installed and versioned with the Python project.
- Backend-specific environment names avoid collisions with unrelated application settings.
- The interaction flow remains small and testable rather than becoming a full-screen application.
- A backend boundary supports future connections without creating a generic template framework.

### Negative

- The complete rename intentionally breaks existing installations, imports, scripts, and documentation using `marimo-template`.
- Questionary and its transitive dependencies become required dependencies.
- Sequential prompts require a real interactive terminal.
- Saving PostgreSQL configuration stores its password in plaintext `.env`, and generated PostgreSQL notebooks continue embedding it.
- Maintaining both wizard and explicit CLI paths increases behavioral test coverage requirements.
- Renaming the remote repository requires an operation outside the code change.

## Alternatives considered

### Gum

Rejected as the primary UI because it is a separate executable with independent installation, versioning, platform availability, subprocess, and testing concerns.

### Textual

Rejected because a persistent full-screen form is unnecessary for the small number of backend fields.

### Basic `input` and `getpass`

Rejected as the primary wizard because they do not provide the desired dropdown selection and polished guided flow. Questionary continues to use secure password-style input where appropriate.

### Optional TUI dependency

Rejected because the wizard is the primary no-argument experience, not an optional enhancement.

# ADR 0003: Style interactive wizard flows with Rich

- Status: Accepted
- Date: 2026-07-19

## Context

The sequential Questionary wizard introduced in ADR 0002 is lightweight and
functional, but its plain text surrounding output does not clearly communicate
progress, review choices, or completion. The project needs a more polished
terminal experience without becoming a full-screen application or requiring an
external executable.

The improvement applies to guided interactive flows. Explicit environment mode
is also used by scripts and automation, so its existing plain output must remain
stable and easy to consume.

## Decision

Add Rich as a direct dependency and use it as the presentation layer around
Questionary. Questionary continues to own selections, validated text fields,
password entry, and confirmations. Its prompt style uses the same restrained
accent color as the Rich presentation.

Rich presentation applies to:

```bash
moco
moco postgres --interactive
moco athena --interactive
```

It does not apply to non-interactive explicit backend commands.

### Visual language

The wizard uses a minimal visual style:

- one restrained accent color
- a compact product header
- stage rules rather than clearing and redrawing the terminal
- bordered panels for review, completion, cancellation, and errors
- no decorative emoji; colored connection indicators remain a notebook concern
- text labels accompany color so meaning does not depend on color alone

Terminal history remains intact. Rich handles terminals without color support
and standard `NO_COLOR` behavior.

### Stages

The no-argument wizard presents five stages:

1. Connection
2. Configuration
3. Options
4. Review
5. Generate

A direct backend wizard omits backend selection and presents four stages:

1. Configuration
2. Options
3. Review
4. Generate

Output path and launch behavior remain behind the optional “Customize output and
launch options?” question.

### Review boundary

Before generation, a compact review panel displays only:

- backend
- output path
- whether marimo will launch

Connection field names and values are deliberately omitted. The user confirms a
single “Proceed with notebook generation?” prompt after reviewing the panel.

### Module boundary

Interactive presentation lives in `moco.ui`. The module owns the Questionary
style and Rich rendering vocabulary. CLI orchestration supplies non-secret
review data through a small immutable summary object. This keeps rendering
concerns out of backend definitions and preserves plain output for
non-interactive commands.

## Consequences

### Positive

- Interactive flows have clearer progress and a consistent visual hierarchy.
- The review step is explicit without exposing connection settings.
- The implementation remains a scrolling sequence rather than a full-screen
  terminal application.
- Script-oriented commands retain their plain output.
- Presentation can be tested independently with an in-memory Rich console.

### Negative

- Rich and its transitive dependencies increase the installed package set.
- Interactive and non-interactive paths intentionally have different output.
- The CLI must maintain stage counts as interactive flow steps change.
- Rich presentation and Questionary prompts cannot form one continuously
  redrawn interface, by design.

## Alternatives considered

### Questionary styling only

Rejected because prompt colors alone do not improve progress, review, or result
presentation.

### Replace Questionary with Rich prompts

Rejected because Questionary already provides the required selection,
validation, password, and cancellation behavior. Rich is used only where it is
deeper: structured presentation.

### Full-screen Textual interface

Rejected because it adds interaction and testing complexity that is
unnecessary for a short sequential wizard.

### Gum

Rejected because it requires a separately installed executable and independent
platform management.

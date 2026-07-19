"""Rich presentation for moco's interactive terminal flows."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from questionary import Style
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text


ACCENT = "cyan"
PROMPT_ACCENT = "#00a6b2"

PROMPT_STYLE = Style(
    [
        ("qmark", f"fg:{PROMPT_ACCENT} bold"),
        ("question", "bold"),
        ("answer", f"fg:{PROMPT_ACCENT}"),
        ("pointer", f"fg:{PROMPT_ACCENT} bold"),
        ("highlighted", f"fg:{PROMPT_ACCENT} bold"),
        ("selected", f"fg:{PROMPT_ACCENT}"),
        ("instruction", "fg:#808080"),
    ]
)


@dataclass(frozen=True)
class ReviewSummary:
    """Non-secret choices shown before notebook generation."""

    backend: str
    output: Path
    launch: bool


class WizardUI:
    """Render the complete visual language of an interactive moco wizard."""

    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()

    def header(self) -> None:
        title = Text("moco", style=f"bold {ACCENT}")
        subtitle = Text("Database-connected marimo notebooks", style="dim")
        self.console.print(Panel.fit(subtitle, title=title, border_style=ACCENT))

    def stage(self, current: int, total: int, title: str) -> None:
        self.console.print()
        self.console.rule(
            f"[bold {ACCENT}]Step {current} of {total}[/]  [bold]{title}[/]",
            style="dim",
        )

    def notice(self, message: str) -> None:
        self.console.print(message, style="dim")

    def settings_to_save(self, env_file: Path, keys: tuple[str, ...]) -> None:
        lines = "\n".join(f"• {key}" for key in keys)
        self.console.print(
            Panel(
                lines,
                title=f"Settings for {env_file}",
                border_style=ACCENT,
                expand=False,
            )
        )

    def review(self, summary: ReviewSummary) -> None:
        table = Table.grid(padding=(0, 2))
        table.add_column(style="bold")
        table.add_column()
        table.add_row("Backend", summary.backend)
        table.add_row("Output", str(summary.output))
        table.add_row("Launch marimo", "Yes" if summary.launch else "No")
        self.console.print(
            Panel(table, title="Review", border_style=ACCENT, expand=False)
        )

    def created(self, path: Path, *, launch: bool) -> None:
        if launch:
            message = f"Created {path}\nLaunching marimo..."
        else:
            message = f"Created {path}\nRun: uv run marimo edit {path}"
        self.console.print(
            Panel(message, title="Complete", border_style="green", expand=False)
        )

    def error(self, message: str) -> None:
        self.console.print(
            Panel(message, title="Error", border_style="red", expand=False)
        )

    def cancelled(self) -> None:
        self.console.print(
            Panel("No notebook was generated.", title="Cancelled", expand=False)
        )

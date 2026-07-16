from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from marimo_template.cli import (  # noqa: E402
    POSTGRES_TEMPLATE,
    launch_notebook,
    load_env_credentials,
    main,
    scaffold_notebook,
)


CREDENTIALS = {
    "HOST": "db.example.test",
    "DATABASE": "analytics",
    "PORT": "5432",
    "USERNAME": "reporter",
    "PASSWORD": "secret",
}


class ScaffoldNotebookTests(unittest.TestCase):
    def test_writes_default_pep723_template(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "nested" / "postgres.py"
            result = scaffold_notebook(output)

            self.assertEqual(result, output)
            content = output.read_text(encoding="utf-8")
            self.assertTrue(content.endswith("\n"))
            self.assertIn('# /// script\n# requires-python = ">=3.11"', content)
            self.assertIn('#     "marimo",', content)
            self.assertIn('#     "sqlalchemy",', content)
            self.assertIn('#     "psycopg2-binary",', content)
            self.assertIn('#     "pandas",', content)
            self.assertIn('#     "altair",', content)
            self.assertIn("with app.setup(hide_code=True):", content)
            self.assertIn("database_connection_string = (", content)
            self.assertIn("def _(database_connection_string):", content)
            self.assertIn("print(database_connection_string)", content)
            self.assertIn('"-Connection-\\n"', content)
            self.assertIn('f"Database: {DATABASE_URL.database}\\n"', content)
            self.assertIn('f"Username: {DATABASE_URL.username}"', content)
            self.assertIn('import pandas as pd', content)
            self.assertIn('import altair as alt', content)
            self.assertIn('import marimo as mo', content)
            self.assertIn('    return\n\n\nif __name__ == "__main__":', content)
            self.assertIn('os.environ.get("POSTGRES_PASSWORD", "db_pass")', content)
            self.assertNotIn("PostgreSQL starter", content)
            self.assertNotIn("mo.md", content)
            self.assertNotIn("return DATABASE_URL, engine", content)

    def test_writes_literal_connection_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            scaffold_notebook(output, credentials=CREDENTIALS)

            content = output.read_text(encoding="utf-8")
            self.assertIn("sqlalchemy.URL.create(", content)
            for value in CREDENTIALS.values():
                self.assertIn(value, content)
            self.assertIn("engine = sqlalchemy.create_engine(DATABASE_URL)", content)
            self.assertIn("with app.setup(hide_code=True):", content)
            self.assertIn("database_connection_string = (", content)
            self.assertIn("def _(database_connection_string):", content)
            self.assertIn("print(database_connection_string)", content)
            self.assertIn('"-Connection-\\n"', content)
            self.assertIn('f"Database: {DATABASE_URL.database}\\n"', content)
            self.assertIn('f"Username: {DATABASE_URL.username}"', content)
            self.assertIn('import pandas as pd', content)
            self.assertIn('import altair as alt', content)
            self.assertIn('import marimo as mo', content)
            self.assertIn('    return\n\n\nif __name__ == "__main__":', content)
            self.assertNotIn("PostgreSQL starter", content)
            self.assertNotIn("mo.md", content)
            self.assertNotIn("return DATABASE_URL, engine", content)

    def test_refuses_existing_output_and_force_replaces_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            output.write_text("keep this file\n", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                scaffold_notebook(output)
            self.assertEqual(output.read_text(encoding="utf-8"), "keep this file\n")

            scaffold_notebook(output, force=True)
            self.assertEqual(output.read_text(encoding="utf-8"), POSTGRES_TEMPLATE)

    def test_loads_dotenv_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "\n".join(
                    f"{key}={value}" for key, value in CREDENTIALS.items()
                )
                + "\n",
                encoding="utf-8",
            )

            with mock.patch.dict(
                "marimo_template.cli.os.environ", {}, clear=True
            ):
                self.assertEqual(load_env_credentials(env_file), CREDENTIALS)


class CliTests(unittest.TestCase):
    def test_env_mode_creates_nested_output_without_launching(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "one" / "two" / "postgres.py"
            with mock.patch(
                "marimo_template.cli.load_env_credentials",
                return_value=CREDENTIALS,
            ), mock.patch("marimo_template.cli.launch_notebook") as launch:
                result = main(
                    ["postgres", "--env", "--output", str(output), "--no-launch"]
                )

            self.assertEqual(result, 0)
            self.assertTrue(output.is_file())
            self.assertIn(CREDENTIALS["HOST"], output.read_text(encoding="utf-8"))
            launch.assert_not_called()

    def test_interactive_mode_prompts_for_all_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            with (
                mock.patch(
                    "builtins.input",
                    side_effect=[
                        CREDENTIALS["HOST"],
                        CREDENTIALS["DATABASE"],
                        CREDENTIALS["PORT"],
                        CREDENTIALS["USERNAME"],
                    ],
                ) as prompt,
                mock.patch(
                    "marimo_template.cli.getpass",
                    return_value=CREDENTIALS["PASSWORD"],
                ) as password_prompt,
                mock.patch("marimo_template.cli.launch_notebook") as launch,
            ):
                result = main(
                    [
                        "postgres",
                        "--output",
                        str(output),
                        "--interactive",
                        "--no-launch",
                    ]
                )

            self.assertEqual(result, 0)
            self.assertEqual(prompt.call_count, 4)
            password_prompt.assert_called_once_with("Password: ")
            launch.assert_not_called()
            content = output.read_text(encoding="utf-8")
            for value in CREDENTIALS.values():
                self.assertIn(value, content)

    def test_launch_command_and_exit_code_are_propagated(self) -> None:
        path = Path("generated.py")
        completed = subprocess.CompletedProcess(
            args=["marimo", "edit", "--sandbox", str(path)], returncode=7
        )
        with (
            mock.patch("marimo_template.cli.shutil.which", return_value="/usr/bin/marimo"),
            mock.patch(
                "marimo_template.cli.subprocess.run", return_value=completed
            ) as run,
        ):
            result = launch_notebook(path)

        self.assertEqual(result, 7)
        run.assert_called_once_with(
            ["marimo", "edit", "--sandbox", str(path)], check=False
        )

    def test_launch_falls_back_to_marimo_module(self) -> None:
        path = Path("generated.py")
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        with (
            mock.patch("marimo_template.cli.shutil.which", return_value=None),
            mock.patch(
                "marimo_template.cli.importlib.util.find_spec",
                return_value=mock.sentinel.marimo_spec,
            ),
            mock.patch(
                "marimo_template.cli.subprocess.run", return_value=completed
            ) as run,
        ):
            result = launch_notebook(path)

        self.assertEqual(result, 0)
        run.assert_called_once_with(
            [
                sys.executable,
                "-m",
                "marimo",
                "edit",
                "--sandbox",
                str(path),
            ],
            check=False,
        )

    def test_launch_missing_marimo_returns_nonzero(self) -> None:
        with (
            mock.patch("marimo_template.cli.shutil.which", return_value=None),
            mock.patch(
                "marimo_template.cli.importlib.util.find_spec", return_value=None
            ),
        ):
            result = launch_notebook(Path("generated.py"))

        self.assertNotEqual(result, 0)

    def test_main_rejects_existing_output_without_modifying_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            original = "original\n"
            output.write_text(original, encoding="utf-8")

            with mock.patch(
                "marimo_template.cli.load_env_credentials",
                return_value=CREDENTIALS,
            ):
                result = main(
                    ["postgres", "--env", "--output", str(output), "--no-launch"]
                )

            self.assertNotEqual(result, 0)
            self.assertEqual(output.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()

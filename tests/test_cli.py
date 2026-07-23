from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from moco.backends import ATHENA, POSTGRES  # noqa: E402
from rich.console import Console  # noqa: E402

from moco.cli import (  # noqa: E402
    launch_notebook,
    load_configuration,
    main,
    _timestamped_output,
    run_init_wizard,
    run_wizard,
    save_configuration,
    scaffold_notebook,
)
from moco.profiles import load_profile, save_connections, save_profile  # noqa: E402
from moco.ui import ReviewSummary, WizardUI  # noqa: E402


POSTGRES_CONFIGURATION = {
    "POSTGRES_HOST": "db.example.test",
    "POSTGRES_DATABASE": "analytics",
    "POSTGRES_PORT": "5432",
    "POSTGRES_USERNAME": "reporter",
    "POSTGRES_PASSWORD": "secret",
}

ATHENA_CONFIGURATION = {
    "AWS_REGION": "us-east-1",
    "ATHENA_DATABASE": "analytics",
    "ATHENA_S3_STAGING_DIR": "s3://query-results/athena/",
    "ATHENA_CATALOG": "AwsDataCatalog",
    "ATHENA_WORKGROUP": "primary",
}


class FakePrompts:
    def __init__(
        self,
        *,
        selects: list[str] | None = None,
        multi_selects: list[list[str]] | None = None,
        texts: list[str] | None = None,
        confirms: list[bool] | None = None,
    ) -> None:
        self.selects = list(selects or [])
        self.multi_selects = list(multi_selects or [])
        self.texts = list(texts or [])
        self.confirms = list(confirms or [])
        self.seen_text: list[tuple[str, str, bool]] = []

    def select(self, message, choices):
        return self.selects.pop(0)

    def multi_select(self, message, choices):
        return self.multi_selects.pop(0)

    def text(self, message, *, default="", secret=False, validate=None):
        self.seen_text.append((message, default, secret))
        answer = self.texts.pop(0)
        if validate:
            result = validate(answer)
            if result is not True:
                raise AssertionError(result)
        return answer

    def confirm(self, message, *, default):
        return self.confirms.pop(0)


class BackendTests(unittest.TestCase):
    def test_postgres_uses_namespaced_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            scaffold_notebook(
                output,
                backend=POSTGRES,
                configuration=POSTGRES_CONFIGURATION,
            )
            content = output.read_text(encoding="utf-8")

        self.assertIn('"psycopg2-binary"', content)
        self.assertIn("db.example.test", content)
        self.assertIn("secret", content)
        self.assertIn("engine = sqlalchemy.create_engine(DATABASE_URL)", content)
        self.assertIn('connection.execute(sqlalchemy.text("SELECT 1"))', content)
        self.assertIn('connection_status = "🟢 Connected"', content)
        self.assertIn('connection_status = "🔴 Connection Failed"', content)
        compile(content, str(output), "exec")

    def test_athena_uses_credential_chain_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "athena.py"
            scaffold_notebook(
                output,
                backend=ATHENA,
                configuration=ATHENA_CONFIGURATION,
            )
            content = output.read_text(encoding="utf-8")

        self.assertIn('"PyAthena[SQLAlchemy]"', content)
        self.assertIn('"botocore[crt]"', content)
        self.assertIn('drivername="awsathena+rest"', content)
        self.assertIn('host="athena.us-east-1.amazonaws.com"', content)
        self.assertNotIn("AWS_PROFILE", content)
        self.assertIn('connection.execute(sqlalchemy.text("SELECT 1"))', content)
        self.assertIn('connection_status = "🟢 Connected"', content)
        self.assertIn('connection_status = "🔴 Connection Failed"', content)
        compile(content, str(output), "exec")

    def test_validates_port_and_staging_uri(self) -> None:
        with self.assertRaisesRegex(ValueError, "POSTGRES_PORT"):
            POSTGRES.validate({**POSTGRES_CONFIGURATION, "POSTGRES_PORT": "0"})
        with self.assertRaisesRegex(ValueError, "s3:// URI"):
            ATHENA.validate(
                {
                    **ATHENA_CONFIGURATION,
                    "ATHENA_S3_STAGING_DIR": "https://example.test/results",
                }
            )

    def test_refuses_to_replace_output_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            output.write_text("original\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                scaffold_notebook(
                    output,
                    backend=POSTGRES,
                    configuration=POSTGRES_CONFIGURATION,
                )
            self.assertEqual(output.read_text(encoding="utf-8"), "original\n")


class EnvironmentTests(unittest.TestCase):
    def test_loads_namespaced_postgres_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "\n".join(
                    f"{key}={value}" for key, value in POSTGRES_CONFIGURATION.items()
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.dict("moco.cli.os.environ", {}, clear=True):
                result = load_configuration(POSTGRES, env_file)
        self.assertEqual(result, POSTGRES_CONFIGURATION)

    def test_athena_optional_values_use_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "AWS_REGION=eu-west-1\n"
                "ATHENA_DATABASE=warehouse\n"
                "ATHENA_S3_STAGING_DIR=s3://results/prefix/\n",
                encoding="utf-8",
            )
            with mock.patch.dict("moco.cli.os.environ", {}, clear=True):
                result = load_configuration(ATHENA, env_file)
        self.assertEqual(result["ATHENA_CATALOG"], "AwsDataCatalog")
        self.assertEqual(result["ATHENA_WORKGROUP"], "primary")

    def test_save_updates_backend_keys_and_preserves_other_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "# application setting\nOTHER=value\nPOSTGRES_PORT=1111\n",
                encoding="utf-8",
            )
            save_configuration(POSTGRES, POSTGRES_CONFIGURATION, env_file)
            content = env_file.read_text(encoding="utf-8")
        self.assertIn("# application setting", content)
        self.assertIn("OTHER=value", content)
        self.assertIn("POSTGRES_PORT=5432", content)
        self.assertIn("POSTGRES_PASSWORD=secret", content)


class ProfileTests(unittest.TestCase):
    def test_init_wizard_saves_named_profile(self) -> None:
        prompts = FakePrompts(
            multi_selects=[["postgres"]],
            texts=["work-postgres", *POSTGRES_CONFIGURATION.values()],
            confirms=[True],
        )
        with tempfile.TemporaryDirectory() as directory:
            profiles_file = Path(directory) / "profiles.json"
            result = run_init_wizard(prompts, profiles_file=profiles_file)
            loaded = load_profile("work-postgres", POSTGRES, profiles_file)

        self.assertEqual(result, 0)
        self.assertEqual(loaded, POSTGRES_CONFIGURATION)
        self.assertTrue(prompts.seen_text[-1][2])

    def test_init_wizard_saves_multiple_connections(self) -> None:
        prompts = FakePrompts(
            multi_selects=[["postgres", "athena"]],
            texts=[
                "work",
                *POSTGRES_CONFIGURATION.values(),
                *ATHENA_CONFIGURATION.values(),
            ],
            confirms=[True],
        )
        with tempfile.TemporaryDirectory() as directory:
            profiles_file = Path(directory) / "profiles.json"
            self.assertEqual(run_init_wizard(prompts, profiles_file=profiles_file), 0)
            postgres = load_profile("work", POSTGRES, profiles_file)
            athena = load_profile("work", ATHENA, profiles_file)
        self.assertEqual(postgres, POSTGRES_CONFIGURATION)
        self.assertEqual(athena, ATHENA_CONFIGURATION)

    def test_profile_rejects_backend_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profiles_file = Path(directory) / "profiles.json"
            save_profile("analytics", ATHENA, ATHENA_CONFIGURATION, profiles_file)
            with self.assertRaisesRegex(ValueError, "no PostgreSQL connection"):
                load_profile("analytics", POSTGRES, profiles_file)

    def test_profile_environment_values_take_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profiles_file = Path(directory) / "profiles.json"
            save_profile(
                "work-postgres", POSTGRES, POSTGRES_CONFIGURATION, profiles_file
            )
            with mock.patch.dict(
                "moco.profiles.os.environ", {"POSTGRES_HOST": "override.test"}
            ):
                loaded = load_profile("work-postgres", POSTGRES, profiles_file)
        self.assertEqual(loaded["POSTGRES_HOST"], "override.test")

    def test_cli_profile_generates_notebook(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres.py"
            with (
                mock.patch(
                    "moco.cli.load_profile", return_value=POSTGRES_CONFIGURATION
                ) as load,
                mock.patch("moco.cli.launch_notebook"),
            ):
                result = main(
                    [
                        "postgres",
                        "--profile",
                        "work-postgres",
                        "--output",
                        str(output),
                        "--no-launch",
                    ]
                )
        self.assertEqual(result, 0)
        load.assert_called_once_with("work-postgres", POSTGRES)

    def test_cli_lists_profiles_with_secrets_redacted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profiles_file = Path(directory) / "moco" / "profiles.json"
            save_connections(
                "work",
                {
                    "postgres": POSTGRES_CONFIGURATION,
                    "athena": ATHENA_CONFIGURATION,
                },
                profiles_file,
            )
            output = io.StringIO()
            with (
                mock.patch.dict(
                    "moco.profiles.os.environ",
                    {"XDG_CONFIG_HOME": directory},
                    clear=True,
                ),
                mock.patch("sys.stdout", output),
            ):
                result = main(["profile", "list"])

        self.assertEqual(result, 0)
        self.assertEqual(
            output.getvalue(),
            "Profile: work\n"
            "\n"
            "  PostgreSQL\n"
            "    POSTGRES_HOST=db.example.test\n"
            "    POSTGRES_DATABASE=analytics\n"
            "    POSTGRES_PORT=5432\n"
            "    POSTGRES_USERNAME=reporter\n"
            "    POSTGRES_PASSWORD=********\n"
            "\n"
            "  AWS Athena\n"
            "    AWS_REGION=us-east-1\n"
            "    ATHENA_DATABASE=analytics\n"
            "    ATHENA_S3_STAGING_DIR=s3://query-results/athena/\n"
            "    ATHENA_CATALOG=AwsDataCatalog\n"
            "    ATHENA_WORKGROUP=primary\n",
        )
        self.assertNotIn("secret", output.getvalue())

    def test_cli_lists_no_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = io.StringIO()
            with (
                mock.patch.dict(
                    "moco.profiles.os.environ",
                    {"XDG_CONFIG_HOME": directory},
                    clear=True,
                ),
                mock.patch("sys.stdout", output),
            ):
                result = main(["profile", "list"])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "No profiles found.\n")


class WizardTests(unittest.TestCase):
    def test_manual_postgres_flow_saves_and_uses_defaults(self) -> None:
        prompts = FakePrompts(
            selects=["postgres"],
            texts=list(POSTGRES_CONFIGURATION.values()),
            confirms=[True, False, True],  # save, options, proceed
        )
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            output = Path(directory) / "postgres_notebook.py"
            backend = replace(POSTGRES, default_output=output)
            with (
                mock.patch.dict(
                    "moco.cli.BACKENDS", {"postgres": backend}, clear=False
                ),
                mock.patch("moco.cli._timestamped_output", return_value=output),
                mock.patch("moco.cli.launch_notebook", return_value=0) as launch,
            ):
                result = run_wizard(prompts, env_file=env_file)

            self.assertEqual(result, 0)
            self.assertTrue(output.is_file())
            self.assertIn("POSTGRES_HOST", env_file.read_text(encoding="utf-8"))
            launch.assert_called_once_with(output)
        self.assertTrue(prompts.seen_text[-1][2])

    def test_detected_athena_flow_can_customize_output_without_launch(self) -> None:
        prompts = FakePrompts(
            selects=["athena"],
            texts=[],
            confirms=[True, True, False, True],  # env, options, launch, proceed
        )
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "\n".join(
                    f"{key}={value}" for key, value in ATHENA_CONFIGURATION.items()
                )
                + "\n",
                encoding="utf-8",
            )
            output = Path(directory) / "custom.py"
            prompts.texts.append(str(output))
            with (
                mock.patch.dict("moco.cli.os.environ", {}, clear=True),
                mock.patch("moco.cli.launch_notebook") as launch,
            ):
                result = run_wizard(prompts, env_file=env_file)

            self.assertEqual(result, 0)
            self.assertTrue(output.is_file())
            launch.assert_not_called()

    def test_existing_output_requires_overwrite_confirmation(self) -> None:
        prompts = FakePrompts(
            selects=["postgres"],
            texts=list(POSTGRES_CONFIGURATION.values()),
            confirms=[False, False, False],  # don't save, no advanced, no replace
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "postgres_notebook.py"
            output.write_text("keep\n", encoding="utf-8")
            backend = replace(POSTGRES, default_output=output)
            with (
                mock.patch.dict(
                    "moco.cli.BACKENDS", {"postgres": backend}, clear=False
                ),
                mock.patch("moco.cli._timestamped_output", return_value=output),
            ):
                result = run_wizard(prompts, env_file=Path(directory) / ".env")
            self.assertEqual(result, 1)
            self.assertEqual(output.read_text(encoding="utf-8"), "keep\n")


class PresentationTests(unittest.TestCase):
    def test_review_is_minimal_and_does_not_include_credentials(self) -> None:
        output = io.StringIO()
        ui = WizardUI(
            Console(
                file=output,
                force_terminal=False,
                color_system=None,
                width=100,
            )
        )

        ui.header()
        ui.stage(3, 4, "Review")
        ui.review(
            ReviewSummary(
                backend="PostgreSQL",
                output=Path("postgres_notebook.py"),
                launch=True,
            )
        )

        rendered = output.getvalue()
        self.assertIn("moco", rendered)
        self.assertIn("Step 3 of 4", rendered)
        self.assertIn("PostgreSQL", rendered)
        self.assertIn("postgres_notebook.py", rendered)
        self.assertNotIn("Configuration", rendered)
        self.assertNotIn("POSTGRES_PASSWORD", rendered)
        self.assertNotIn("secret", rendered)


class CliTests(unittest.TestCase):
    def test_default_output_has_datetime_suffix(self) -> None:
        with mock.patch("moco.cli.datetime") as mocked_datetime:
            mocked_datetime.now.return_value.strftime.return_value = "20260719_013000"
            self.assertEqual(
                _timestamped_output(ATHENA),
                Path("athena_notebook_20260719_013000.py"),
            )
            self.assertEqual(
                _timestamped_output(POSTGRES),
                Path("postgres_notebook_20260719_013000.py"),
            )

    def test_noninteractive_bare_command_prints_help(self) -> None:
        with mock.patch("moco.cli._is_interactive_terminal", return_value=False):
            self.assertEqual(main([]), 2)

    def test_explicit_env_mode_generates_without_launching(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "athena.py"
            with (
                mock.patch(
                    "moco.cli.load_configuration",
                    return_value=ATHENA_CONFIGURATION,
                ),
                mock.patch("moco.cli.launch_notebook") as launch,
                mock.patch("builtins.print") as printed,
            ):
                result = main(["athena", "--output", str(output), "--no-launch"])
            self.assertEqual(result, 0)
            self.assertTrue(output.is_file())
            launch.assert_not_called()
            printed.assert_any_call(
                f"Created {output}. Run: uv run marimo edit {output}"
            )

    def test_explicit_interactive_uses_guided_fields_and_saves(self) -> None:
        prompts = FakePrompts(
            texts=list(ATHENA_CONFIGURATION.values()),
            confirms=[True, False, True],  # save, options, proceed
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "athena.py"
            with mock.patch("moco.cli.save_configuration") as save:
                result = main(
                    [
                        "athena",
                        "--interactive",
                        "--output",
                        str(output),
                        "--no-launch",
                    ],
                    prompts=prompts,
                )
            self.assertEqual(result, 0)
            save.assert_called_once_with(
                ATHENA,
                ATHENA_CONFIGURATION,
                Path(".env"),
            )
            self.assertTrue(output.is_file())

    def test_launch_command_and_exit_code_are_propagated(self) -> None:
        path = Path("generated.py")
        completed = subprocess.CompletedProcess(args=[], returncode=7)
        with (
            mock.patch("moco.cli.shutil.which", return_value="/usr/bin/marimo"),
            mock.patch("moco.cli.subprocess.run", return_value=completed) as run,
        ):
            self.assertEqual(launch_notebook(path), 7)
        run.assert_called_once_with(
            ["marimo", "edit", "--sandbox", str(path)],
            check=False,
            env=mock.ANY,
        )
        self.assertEqual(
            run.call_args.kwargs["env"][
                "_MARIMO_CONFIG_OVERLOAD_RUNTIME_AUTO_INSTANTIATE"
            ],
            "true",
        )

    def test_launch_falls_back_to_marimo_module(self) -> None:
        path = Path("generated.py")
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        with (
            mock.patch("moco.cli.shutil.which", return_value=None),
            mock.patch(
                "moco.cli.importlib.util.find_spec", return_value=mock.sentinel.spec
            ),
            mock.patch("moco.cli.subprocess.run", return_value=completed) as run,
        ):
            self.assertEqual(launch_notebook(path), 0)
        run.assert_called_once_with(
            [sys.executable, "-m", "marimo", "edit", "--sandbox", str(path)],
            check=False,
            env=mock.ANY,
        )
        self.assertEqual(
            run.call_args.kwargs["env"][
                "_MARIMO_CONFIG_OVERLOAD_RUNTIME_AUTO_INSTANTIATE"
            ],
            "true",
        )


if __name__ == "__main__":
    unittest.main()

import contextlib
import io
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from config.loader import read_config_file, read_toml
from main import main


VALID_CONFIG = """\
[agentic]
db-name = "agents.db"
server-name = "Test Agent House"

[agentic.defaults]
port = 4060
debug = true
agents = [{ name = "Claude", provider = "Anthropic" }]
"""

VALID_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<agentic>
    <db-name>dat.db</db-name>
    <server-name>Agent House</server-name>
    <defaults>
        <port>4060</port>
        <debug>true</debug>
        <agents>
            <agent provider="Anthropic">Claude</agent>
            <agent provider="OpenAI">chat</agent>
        </agents>
    </defaults>
    <push origin="local" path="export.xml" format="xml" />
</agentic>
"""


class AgenticCliTests(unittest.TestCase):
    def setUp(self):
        self.original_cwd = Path.cwd()
        self.temporary_directory = tempfile.TemporaryDirectory()
        os.chdir(self.temporary_directory.name)

    def tearDown(self):
        os.chdir(self.original_cwd)
        self.temporary_directory.cleanup()

    def invoke(self, arguments):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = main(arguments)
        return result, stdout.getvalue(), stderr.getvalue()

    def write_source(self, contents=VALID_CONFIG):
        source = Path.cwd() / "source.toml"
        source.write_text(contents, encoding="utf-8")
        return source

    def write_active_config(self, contents=VALID_CONFIG, push_value=None):
        if push_value is not None:
            contents = contents.replace(
                "[agentic.defaults]\n",
                f"[agentic.defaults]\npush = {json.dumps(push_value)}\n",
                1,
            )
        active = Path(".agentic") / "config.toml"
        active.parent.mkdir(parents=True, exist_ok=True)
        active.write_text(contents, encoding="utf-8")
        return active

    def test_help_displays_command_hierarchy(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as exit_info:
                main(["--help"])
        self.assertEqual(exit_info.exception.code, 0)
        self.assertIn("pull", output.getvalue())
        self.assertIn("push", output.getvalue())
        self.assertIn("build", output.getvalue())
        self.assertIn("run", output.getvalue())

    def test_pull_copies_valid_config_without_touching_database(self):
        source = self.write_source()
        original_bytes = source.read_bytes()

        result, output, error = self.invoke(
            ["pull", "--location", str(source), "--mode", "toml"]
        )

        imported = Path(".agentic") / "config.toml"
        self.assertEqual(result, 0, error)
        self.assertEqual(imported.read_bytes(), original_bytes)
        self.assertEqual(source.read_bytes(), original_bytes)
        self.assertIn(str(imported), output)
        self.assertFalse((Path(".agentic") / "main.db").exists())

    def test_pull_rejects_missing_and_invalid_sources(self):
        result, _, error = self.invoke(["pull", "-l", "missing.toml"])
        self.assertEqual(result, 1)
        self.assertIn("does not exist", error)

        invalid_source = self.write_source("[agentic")
        result, _, error = self.invoke(
            ["pull", "-l", str(invalid_source), "-m", "toml"]
        )
        self.assertEqual(result, 1)
        self.assertIn("Invalid TOML", error)
        self.assertFalse((Path(".agentic") / "config.toml").exists())

    def test_pull_rejects_wrong_types_and_preserves_imported_file(self):
        invalid_source = self.write_source(
            VALID_CONFIG.replace("port = 4060", 'port = "4060"')
        )
        result, _, error = self.invoke(["pull", "-l", str(invalid_source)])
        self.assertEqual(result, 1)
        self.assertIn("must be an integer", error)

        source = self.write_source()
        self.assertEqual(self.invoke(["pull", "-l", str(source)])[0], 0)
        imported = Path(".agentic") / "config.toml"
        imported_bytes = imported.read_bytes()
        other_source = self.write_source(
            VALID_CONFIG.replace("Test Agent House", "Replacement")
        )
        result, _, error = self.invoke(["pull", "-l", str(other_source)])
        self.assertEqual(result, 1)
        self.assertIn("already exists", error)
        self.assertEqual(imported.read_bytes(), imported_bytes)

    def test_build_requires_imported_config_and_writes_separate_runtime(self):
        result, _, error = self.invoke(["build", "config"])
        self.assertEqual(result, 1)
        self.assertIn("agentic pull", error)

        source = self.write_source()
        self.assertEqual(self.invoke(["pull", "-l", str(source)])[0], 0)
        original_config = (Path(".agentic") / "config.toml").read_bytes()

        result, output, error = self.invoke(["build", "config"])
        runtime_path = Path(".agentic") / "runtime.json"
        self.assertEqual(result, 0, error)
        runtime_data = json.loads(runtime_path.read_text(encoding="utf-8"))
        self.assertEqual(runtime_data["server_name"], "Test Agent House")
        self.assertEqual(runtime_data["port"], 4060)
        self.assertTrue(runtime_data["debug"])
        self.assertEqual(
            Path(runtime_data["database_path"]),
            Path(".agentic").resolve() / "agents.db",
        )
        self.assertFalse(Path(runtime_data["database_path"]).exists())
        self.assertEqual((Path(".agentic") / "config.toml").read_bytes(), original_config)
        self.assertIn(str(runtime_path), output)

    def test_run_without_runtime_configuration_gives_workflow_hint(self):
        result, _, error = self.invoke(["run"])
        self.assertEqual(result, 1)
        self.assertIn("agentic pull -l config.toml -m toml", error)
        self.assertIn("agentic build config", error)

    def test_run_uses_runtime_and_explicit_overrides(self):
        source = self.write_source()
        self.assertEqual(self.invoke(["pull", "-l", str(source)])[0], 0)
        self.assertEqual(self.invoke(["build", "config"])[0], 0)

        api_module = types.ModuleType("routes.api")
        api_module.api = object()
        with patch.dict("sys.modules", {"routes.api": api_module}):
            with patch("Nexa.NXserver") as nxserver:
                result, _, error = self.invoke(
                    ["run", "--port", "5050", "--debug"]
                )

        self.assertEqual(result, 0, error)
        nxserver.assert_called_once_with(
            "Test Agent House",
            port=5050,
            debug=True,
        )
        nxserver.return_value.register_blueprint.assert_called_once_with(
            api_module.api
        )
        nxserver.return_value.run.assert_called_once_with()

        with patch.dict("sys.modules", {"routes.api": api_module}):
            with patch("Nexa.NXserver") as nxserver:
                result, _, error = self.invoke(["run", "--no-debug"])
        self.assertEqual(result, 0, error)
        nxserver.assert_called_once_with(
            "Test Agent House",
            port=4060,
            debug=False,
        )

    def test_push_uses_configured_destination_and_creates_directories(self):
        active = self.write_active_config(
            push_value="local:backup/config.toml:toml"
        )
        original = active.read_bytes()

        result, output, error = self.invoke(["push"])

        destination = Path("backup") / "config.toml"
        self.assertEqual(result, 0, error)
        self.assertTrue(destination.is_file())
        self.assertEqual(
            read_config_file(destination, "toml"),
            read_config_file(active, "toml"),
        )
        self.assertEqual(active.read_bytes(), original)
        self.assertIn("Target: Local", output)
        self.assertIn("Format: TOML", output)
        self.assertIn("Configuration pushed successfully.", output)

    def test_push_location_and_format_overrides(self):
        self.write_active_config(push_value="local:default.toml:yaml")

        result, _, error = self.invoke(
            ["push", "-m", "toml"]
        )

        self.assertEqual(result, 0, error)
        self.assertTrue(Path("default.toml").is_file())

        self.write_active_config(push_value="local:default.toml:toml")
        result, _, error = self.invoke(
            ["push", "--location", "backup/custom.toml"]
        )
        self.assertEqual(result, 0, error)
        self.assertTrue((Path("backup") / "custom.toml").is_file())

    def test_push_reports_missing_configuration_and_push_setting(self):
        result, _, error = self.invoke(["push"])
        self.assertEqual(result, 1)
        self.assertIn("agentic pull", error)

        self.write_active_config()
        result, _, error = self.invoke(["push"])
        self.assertEqual(result, 1)
        self.assertIn("no push setting", error)

    def test_push_rejects_malformed_and_unsupported_targets(self):
        cases = (
            ("local:only-two-components", "expected TYPE:DESTINATION:FORMAT"),
            ("remote:https://example.invalid/repo.git:git", "Unsupported push destination type"),
            ("local:output.json:json", "Unsupported push format"),
        )
        for setting, expected_error in cases:
            with self.subTest(setting=setting):
                self.write_active_config(push_value=setting)
                result, _, error = self.invoke(["push"])
                self.assertEqual(result, 1)
                self.assertIn(expected_error, error)

    def test_push_rejects_invalid_paths_unrelated_files_and_active_source(self):
        active = self.write_active_config(push_value="local:export.toml:toml")
        unrelated = Path("notes.txt")
        unrelated.write_text("keep this file", encoding="utf-8")

        result, _, error = self.invoke(["push", "-l", str(unrelated)])
        self.assertEqual(result, 1)
        self.assertIn("unrelated file", error)
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep this file")

        result, _, error = self.invoke(["push", "-l", "bad\x00path.toml"])
        self.assertEqual(result, 1)
        self.assertIn("Invalid push destination", error)

        result, _, error = self.invoke(
            ["push", "-l", str(active)]
        )
        self.assertEqual(result, 1)
        self.assertIn("cannot be the active configuration", error)

    def test_push_handles_write_permission_errors(self):
        active = self.write_active_config(push_value="local:export.toml:toml")
        original = active.read_bytes()

        with patch(
            "config.export.os.replace",
            side_effect=PermissionError("permission denied"),
        ):
            result, _, error = self.invoke(["push"])

        self.assertEqual(result, 1)
        self.assertIn("Cannot export TOML", error)
        self.assertEqual(active.read_bytes(), original)
        self.assertEqual(list(Path.cwd().glob(".agentic-push-*")), [])

    def test_push_exports_latest_active_config_not_generated_runtime(self):
        active = self.write_active_config(
            push_value="local:latest.toml:toml"
        )
        result, _, error = self.invoke(["build", "config"])
        self.assertEqual(result, 0, error)

        updated = (
            active.read_text(encoding="utf-8")
            .replace("Test Agent House", "Latest Agent House")
            .replace("port = 4060", "port = 5055")
            .replace(
                "debug = true",
                'debug = true\nfeatures = ["latest", "active"]\n'
                'metadata = [{ name = "current", enabled = true }]',
            )
        )
        active.write_text(updated, encoding="utf-8")
        original = active.read_bytes()

        result, _, error = self.invoke(["push"])

        self.assertEqual(result, 0, error)
        exported = read_toml(Path("latest.toml"))
        self.assertEqual(
            exported["agentic"]["server-name"],
            "Latest Agent House",
        )
        self.assertEqual(exported["agentic"]["defaults"]["port"], 5055)
        self.assertEqual(
            exported["agentic"]["defaults"]["features"],
            ["latest", "active"],
        )
        self.assertEqual(
            exported["agentic"]["defaults"]["metadata"],
            [{"name": "current", "enabled": True}],
        )
        self.assertEqual(
            exported["agentic"]["defaults"]["agents"],
            [{"name": "Claude", "provider": "Anthropic"}],
        )
        self.assertEqual(active.read_bytes(), original)

    def test_pull_xml_normalizes_and_preserves_source(self):
        source = Path("source.xml")
        source.write_text(VALID_XML, encoding="utf-8")
        source_bytes = source.read_bytes()

        result, _, error = self.invoke(
            ["pull", "-l", str(source), "-m", "xml"]
        )

    def test_build_uses_xml_active_format_when_both_sources_exist(self):
        self.write_active_config()
        source = Path("source.xml")
        source.write_text(VALID_XML, encoding="utf-8")
        result, _, error = self.invoke(
            ["pull", "-l", str(source), "-m", "xml"]
        )
        self.assertEqual(result, 0, error)

        result, _, error = self.invoke(["build", "config"])

        self.assertEqual(result, 0, error)
        runtime = json.loads(
            (Path(".agentic") / "runtime.json").read_text(encoding="utf-8")
        )
        self.assertEqual(runtime["server_name"], "Agent House")
        self.assertTrue((Path(".agentic") / "config.toml").is_file())
        self.assertEqual(
            (Path(".agentic") / "active-format").read_text(encoding="ascii").strip(),
            "xml",
        )

        self.assertEqual(result, 0, error)
        active = Path(".agentic") / "config.xml"
        self.assertEqual(active.read_bytes(), source_bytes)
        self.assertEqual(
            (Path(".agentic") / "active-format").read_text(encoding="ascii").strip(),
            "xml",
        )
        self.assertEqual(
            read_config_file(active, "xml"),
            {
                "agentic": {
                    "db-name": "dat.db",
                    "server-name": "Agent House",
                    "defaults": {
                        "port": 4060,
                        "debug": True,
                        "agents": [
                            {"name": "Claude", "provider": "Anthropic"},
                            {"name": "chat", "provider": "OpenAI"},
                        ],
                        "push": {
                            "origin": "local",
                            "path": "export.xml",
                            "format": "xml",
                        },
                    },
                }
            },
        )

    def test_toml_and_xml_have_equivalent_internal_configuration(self):
        toml_path = Path("source.toml")
        toml_path.write_text(
            VALID_CONFIG.replace(
                "Test Agent House",
                "Agent House",
            ).replace(
                'db-name = "agents.db"',
                'db-name = "dat.db"',
            ).replace(
                'agents = [{ name = "Claude", provider = "Anthropic" }]',
                'agents = [{ name = "Claude", provider = "Anthropic" }, '
                '{ name = "chat", provider = "OpenAI" }]',
            ).replace(
                'debug = true\n',
                'debug = true\npush = "local:export.xml:xml"\n',
            ),
            encoding="utf-8",
        )
        xml_path = Path("source.xml")
        xml_path.write_text(VALID_XML, encoding="utf-8")

        self.assertEqual(
            read_config_file(toml_path, "toml"),
            read_config_file(xml_path, "xml"),
        )

    def test_xml_validation_and_empty_agents(self):
        invalid_documents = (
            ("<wrong><db-name>db</db-name></wrong>", "root element"),
            (
                "<agentic><db-name>db</db-name></agentic>",
                "missing <server-name>",
            ),
            (
                VALID_XML.replace("<port>4060</port>", "<port>four</port>"),
                "<port> must be an integer",
            ),
            (
                VALID_XML.replace("<debug>true</debug>", "<debug>yes</debug>"),
                "<debug> must be true or false",
            ),
            (
                VALID_XML.replace(' format="xml"', ""),
                "requires a non-empty 'format' attribute",
            ),
            (
                VALID_XML.replace(
                    '<agent provider="Anthropic">Claude</agent>',
                    "<agent>Claude</agent>",
                ),
                "requires a provider attribute",
            ),
            ("<agentic><db-name>", "Invalid XML"),
        )
        for document, expected_error in invalid_documents:
            with self.subTest(expected_error=expected_error):
                source = Path("source.xml")
                source.write_text(document, encoding="utf-8")
                result, _, error = self.invoke(
                    ["pull", "-l", str(source), "-m", "xml"]
                )
                self.assertEqual(result, 1)
                self.assertIn(expected_error, error)

        empty_agents = VALID_XML.replace(
            "<agent provider=\"Anthropic\">Claude</agent>\n"
            "            <agent provider=\"OpenAI\">chat</agent>",
            "",
        )
        source = Path("empty-agents.xml")
        source.write_text(empty_agents, encoding="utf-8")
        self.assertEqual(
            self.invoke(["pull", "-l", str(source), "-m", "xml"])[0],
            0,
        )
        self.assertEqual(
            read_config_file(Path(".agentic") / "config.xml", "xml")[
                "agentic"
            ]["defaults"]["agents"],
            [],
        )

    def test_xml_special_characters_build_and_push(self):
        xml = (
            VALID_XML.replace("dat.db", "data&amp;state.db")
            .replace("Agent House", "Agent &amp; House")
            .replace(">Claude</agent>", ">A &amp; B</agent>")
            .replace('provider="Anthropic"', 'provider="A&amp;B"')
        )
        source = Path("special.xml")
        source.write_text(xml, encoding="utf-8")
        result, _, error = self.invoke(["pull", "-l", str(source), "-m", "xml"])
        self.assertEqual(result, 0, error)

        active_path = Path(".agentic") / "config.xml"
        active = read_config_file(active_path, "xml")
        self.assertEqual(active["agentic"]["db-name"], "data&state.db")
        self.assertEqual(active["agentic"]["server-name"], "Agent & House")
        self.assertEqual(active["agentic"]["defaults"]["agents"][0]["name"], "A & B")
        self.assertEqual(
            active["agentic"]["defaults"]["agents"][0]["provider"],
            "A&B",
        )

        result, _, error = self.invoke(["build", "config"])
        self.assertEqual(result, 0, error)
        self.assertEqual(
            json.loads(
                (Path(".agentic") / "runtime.json").read_text(encoding="utf-8")
            )["server_name"],
            "Agent & House",
        )

        original = active_path.read_bytes()
        result, output, error = self.invoke(["push"])
        self.assertEqual(result, 0, error)
        exported = Path("export.xml")
        exported_bytes = exported.read_bytes()
        self.assertIn(b"Agent &amp; House", exported_bytes)
        self.assertIn(b'provider="A&amp;B"', exported_bytes)
        self.assertEqual(read_config_file(exported, "xml"), active)
        self.assertEqual(active_path.read_bytes(), original)
        self.assertIn("Format: XML", output)

    def test_push_xml_configuration_as_toml(self):
        self.write_active_config(
            push_value="local:export.toml:xml"
        )
        result, _, error = self.invoke(["push", "-m", "toml"])
        self.assertEqual(result, 0, error)
        self.assertEqual(
            read_config_file(Path("export.toml"), "toml")[
                "agentic"
            ]["defaults"]["push"],
            {
                "origin": "local",
                "path": "export.toml",
                "format": "xml",
            },
        )

    def test_push_toml_configuration_as_xml(self):
        self.write_active_config(push_value="local:export.toml:toml")
        result, output, error = self.invoke(["push", "-m", "xml"])
        self.assertEqual(result, 0, error)
        exported = Path("export.toml")
        self.assertIn(b'<?xml version=', exported.read_bytes())
        self.assertEqual(
            read_config_file(exported, "xml")["agentic"]["server-name"],
            "Test Agent House",
        )
        self.assertIn("Format: XML", output)

        result, _, error = self.invoke(["push", "-m", "toml"])
        self.assertEqual(result, 0, error)
        self.assertEqual(
            read_config_file(exported, "toml")["agentic"]["server-name"],
            "Test Agent House",
        )


if __name__ == "__main__":
    unittest.main()

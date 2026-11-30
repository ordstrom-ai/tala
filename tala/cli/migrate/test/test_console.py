from pathlib import Path
import subprocess
import sys

import pytest

from tala.cli.migrate.console import main
from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.test.migration_support import RECEPTION_SOURCES, write_v1_reception_package


class TestMigrationConsole:
    def test_cli_emits_a_v2_document_without_writing_input_files(self, tmp_path, capsys):
        self.given_a_v1_package_for_the_cli(tmp_path)

        self.when_the_cli_writes_to_stdout(capsys)
        self.when_the_stdout_document_is_parsed()

        self.then_the_cli_emits_a_valid_v2_document()
        self.then_the_input_files_are_unchanged()

    def given_a_v1_package_for_the_cli(self, tmp_path):
        self.package = write_v1_reception_package(tmp_path)

    def when_the_cli_writes_to_stdout(self, capsys):
        self.exit_code = main([str(self.package / "ddd.config.json")])
        self.output = capsys.readouterr()

    def when_the_stdout_document_is_parsed(self):
        self.parsed = DDDXMLV2Frontend().parse(self.output.out, source_path="stdout")

    def then_the_cli_emits_a_valid_v2_document(self):
        assert self.exit_code == 0
        assert self.output.err == ""
        assert self.parsed.domain is not None, self.parsed.diagnostics
        assert self.parsed.domain.id == "reception"

    def then_the_input_files_are_unchanged(self):
        assert {path.name: path.read_text(encoding="utf-8") for path in self.package.iterdir()} == RECEPTION_SOURCES

    def test_cli_writes_a_separate_new_output_file(self, tmp_path, capsys):
        self.given_a_v1_package_for_the_cli(tmp_path)
        self.given_a_new_output_path(tmp_path)

        self.when_the_cli_writes_to_the_output_path(capsys)

        self.then_the_output_file_contains_v2_xml()
        self.then_the_input_files_are_unchanged()

    def given_a_new_output_path(self, tmp_path):
        self.output_path = tmp_path / "domain-v2.xml"

    def when_the_cli_writes_to_the_output_path(self, capsys):
        self.exit_code = main([str(self.package / "ddd.config.json"), "--output", str(self.output_path)])
        self.output = capsys.readouterr()

    def then_the_output_file_contains_v2_xml(self):
        assert self.exit_code == 0
        assert self.output.out == self.output.err == ""
        parsed = DDDXMLV2Frontend().parse(self.output_path.read_text(encoding="utf-8"))
        assert parsed.domain is not None, parsed.diagnostics

    @pytest.mark.parametrize("existing_name", ["domain.xml", "ontology.xml", "ddd.config.json", "review.xml"])
    def test_cli_refuses_existing_outputs_including_source_files(self, tmp_path, capsys, existing_name):
        self.given_a_v1_package_for_the_cli(tmp_path)
        self.given_an_existing_output_path(existing_name)

        self.when_the_cli_writes_to_the_output_path(capsys)

        self.then_the_existing_output_is_preserved()

    def given_an_existing_output_path(self, existing_name):
        self.output_path = self.package / existing_name
        if existing_name == "review.xml":
            self.output_path.write_text("Authored review", encoding="utf-8")
        self.existing_bytes = self.output_path.read_bytes()

    def then_the_existing_output_is_preserved(self):
        assert self.exit_code == 2
        assert self.output.out == ""
        assert "MIGRATION_OUTPUT_ERROR" in self.output.err
        assert self.output_path.read_bytes() == self.existing_bytes

    def test_cli_reports_a_source_error_without_creating_output(self, tmp_path, capsys):
        self.given_a_v1_package_for_the_cli(tmp_path)
        self.given_a_new_output_path(tmp_path)
        self.given_a_malformed_domain()

        self.when_the_cli_writes_to_the_output_path(capsys)

        self.then_the_cli_reports_the_original_source_location()
        self.then_no_output_file_was_created()

    def given_a_malformed_domain(self):
        (self.package / "domain.xml").write_text("<domain>\n  <broken>\n</domain>", encoding="utf-8")

    def then_the_cli_reports_the_original_source_location(self):
        assert self.exit_code == 1
        assert self.output.out == ""
        assert f"{self.package / 'domain.xml'}:3:" in self.output.err
        assert "MIGRATION_INVALID_XML" in self.output.err

    def then_no_output_file_was_created(self):
        assert not self.output_path.exists()

    @pytest.mark.parametrize("target_exists", [True, False])
    def test_cli_refuses_symbolic_link_outputs(self, tmp_path, capsys, target_exists):
        self.given_a_v1_package_for_the_cli(tmp_path)
        self.given_a_symbolic_link_output(tmp_path, target_exists)

        self.when_the_cli_writes_to_the_output_path(capsys)

        self.then_the_symbolic_link_and_its_target_are_preserved()

    def given_a_symbolic_link_output(self, tmp_path, target_exists):
        self.link_target = tmp_path / "authored.xml"
        self.target_exists = target_exists
        if target_exists:
            self.link_target.write_text("Authored content", encoding="utf-8")
        self.output_path = tmp_path / "review.xml"
        self.output_path.symlink_to(self.link_target)

    def then_the_symbolic_link_and_its_target_are_preserved(self):
        assert self.exit_code == 2
        assert self.output_path.is_symlink()
        assert self.link_target.exists() == self.target_exists
        if self.target_exists:
            assert self.link_target.read_text(encoding="utf-8") == "Authored content"

    def test_module_entry_point_uses_the_same_converter(self, tmp_path):
        self.given_a_v1_package_for_the_cli(tmp_path)

        self.when_the_module_is_run_with_an_explicit_domain_id()

        self.then_the_module_emits_the_requested_document()
        self.then_the_input_files_are_unchanged()

    def when_the_module_is_run_with_an_explicit_domain_id(self):
        self.process = subprocess.run([
            sys.executable, "-m", "tala.cli.migrate",
            str(self.package / "ddd.config.json"), "--domain-id", "visitor-desk"
        ],
                                      cwd=Path(__file__).resolve().parents[4],
                                      capture_output=True,
                                      text=True,
                                      check=False)

    def then_the_module_emits_the_requested_document(self):
        assert self.process.returncode == 0, self.process.stderr
        assert self.process.stderr == ""
        parsed = DDDXMLV2Frontend().parse(self.process.stdout)
        assert parsed.domain.id == "visitor-desk"

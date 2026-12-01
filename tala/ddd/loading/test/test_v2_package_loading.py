import json
from pathlib import Path
import warnings

import pytest

from tala.ddd.ddd_manager import DDDManager
from tala.ddd.loading.ddd_loader import DDDLoaderException
from tala.ddd.loading.ddd_set_loader import DDDSetLoader
from tala.ddd.loading.extended_ddd_set_loader import ExtendedDDDSetLoader
from tala.ddd.loading.xml_v2_loader import XMLV2LoadingWarning
from tala.config import OverriddenDddConfig
from tala.ddd.migration import migrate_ddd
from tala.ddd.test.migration_support import RECEPTION_SOURCES, write_v1_reception_package
from tala.utils.json_api import IncludedObject
from tala.utils.chdir import chdir
from tala.model.domain import Domain

V2_RECEPTION = '''<domain version="2" id="reception" name="ReceptionDomain">
  <ontology name="ReceptionOntology">
    <predicate name="visitor_name" sort="person_name"/>
    <predicate name="badge_id" sort="string"/>
    <predicate name="badge_ready" sort="boolean"/>
  </ontology>
  <service-interface>
    <query name="visitor_name"><parameters><parameter predicate="badge_id" optional="true" format="value"/></parameters>
      <target><http endpoint="https://example.invalid/name"/></target>
    </query>
  </service-interface>
  <plan id="desk"><goal><perform action="open_desk"/></goal><content/></plan>
  <plan id="ask-name"><goal><perform action="collect_visitor_name"/></goal>
    <accommodation><blocked/></accommodation>
    <content><once id="asked-name"><findout predicate="visitor_name"/></once></content>
  </plan>
  <plan id="read-badge"><goal><perform action="collect_visitor_name"/></goal>
    <preferred><proposition predicate="badge_ready"/></preferred>
    <accommodation feedback="false"><from-plan ref="desk"/></accommodation>
    <content><findout predicate="badge_id"/><invoke-service-query predicate="visitor_name"/></content>
  </plan>
  <plan id="resolve-name"><goal><resolve predicate="visitor_name"/></goal><content/></plan>
</domain>'''


class TestV2PackageLoading:
    @pytest.fixture(autouse=True)
    def forbid_service_calls(self, monkeypatch):
        def reject_request(*args, **kwargs):
            raise AssertionError("Package loading must not invoke service endpoints")

        monkeypatch.setattr("requests.sessions.Session.request", reject_request)

    @pytest.mark.parametrize("absolute_selection", [False, True])
    def test_normal_package_loading_uses_converter_generated_xml(self, tmp_path, absolute_selection):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_an_absolute_or_relative_v2_selection(absolute_selection)

        self.when_the_package_is_loaded_normally()

        self.then_the_generated_plan_and_semantic_names_are_available()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_an_absolute_or_relative_v2_selection(self, absolute_selection):
        if absolute_selection:
            selection = str(self.package / "domain-v2.xml")
        else:
            selection = "domain-v2.xml"
        (self.package / "ddd.config.json").write_text(json.dumps({"ddd_xml": selection}), encoding="utf-8")
        self.package_before_loading["ddd.config.json"] = (self.package / "ddd.config.json").read_bytes()

    def given_a_migrated_xml_package(self, tmp_path):
        self.root = tmp_path
        self.package = write_v1_reception_package(tmp_path)
        migrated = migrate_ddd(self.package / "ddd.config.json")
        (self.package / "domain-v2.xml").write_text(migrated.xml, encoding="utf-8")
        (self.package / "ddd.config.json").write_text(json.dumps({"ddd_xml": "domain-v2.xml"}), encoding="utf-8")
        self.package_before_loading = {path.name: path.read_bytes() for path in self.package.iterdir()}
        self.cwd_before_loading = Path.cwd()

    def when_the_package_is_loaded_normally(self):
        self.loaded, = DDDSetLoader().ddds_as_list(["reception"], path=self.root)

    def then_the_generated_plan_and_semantic_names_are_available(self):
        assert self.loaded.name == "reception"
        assert self.loaded.domain.name == "ReceptionDomain"
        assert self.loaded.ontology.name == "ReceptionOntology"
        assert self.loaded.path == str(self.package)
        goal = self.loaded.domain.get_goal_for_plan_id("perform-collect_visitor_name")
        assert goal.action.name == "collect_visitor_name"
        question, completion = self.loaded.domain.get_plan(goal)
        assert question.question.predicate.name == "visitor_name"
        assert completion.postconfirm is False

    def then_loading_did_not_change_the_package_or_working_directory(self):
        assert Path.cwd() == self.cwd_before_loading
        assert {path.name: path.read_bytes() for path in self.package.iterdir()} == self.package_before_loading

    def test_extended_loading_builds_the_parser_and_parameter_retriever(self, tmp_path):
        self.given_a_migrated_xml_package(tmp_path)

        self.when_the_extended_package_is_loaded()

        self.then_the_extended_package_uses_the_v2_domain()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def when_the_extended_package_is_loaded(self):
        manager = DDDManager()
        self.extended, = ExtendedDDDSetLoader(manager).ddds_as_list(["reception"], path=self.root, rerank_amount=0.0)
        self.loaded = self.extended.ddd

    def then_the_extended_package_uses_the_v2_domain(self):
        self.then_the_generated_plan_and_semantic_names_are_available()
        request = self.extended.parser.parse("request(collect_visitor_name)")
        assert request.content.name == "collect_visitor_name"
        assert self.extended.parameter_retriever is not None

    def test_v1_xml_loading_remains_the_default(self, tmp_path):
        self.given_an_unchanged_v1_package(tmp_path)

        self.when_the_package_is_loaded_normally()

        self.then_the_v1_plan_remains_unnamed()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_an_unchanged_v1_package(self, tmp_path):
        self.root = tmp_path
        self.package = write_v1_reception_package(tmp_path)
        self.package_before_loading = {name: text.encode() for name, text in RECEPTION_SOURCES.items()}
        self.cwd_before_loading = Path.cwd()

    def then_the_v1_plan_remains_unnamed(self):
        goal = next(
            goal for goal in self.loaded.domain.goals
            if goal.is_perform_goal() and goal.action.name == "collect_visitor_name"
        )
        assert goal.selected_plan_id is None
        question, completion = self.loaded.domain.get_plan(goal)
        assert question.question.predicate.name == "visitor_name"
        assert completion.postconfirm is False

    def test_loading_preserves_candidates_policies_markers_and_service_contracts(self, tmp_path):
        self.given_a_unified_v2_reception_package(tmp_path)

        self.when_the_extended_package_is_loaded()
        self.when_the_loaded_domain_is_serialized_and_restored()

        self.then_candidates_and_their_policies_survive_loading_and_serialization()
        self.then_the_loaded_service_contract_remains_explicit()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_a_unified_v2_reception_package(self, tmp_path):
        self.root = tmp_path
        self.package = tmp_path / "reception"
        self.package.mkdir()
        (self.package / "domain-v2.xml").write_text(V2_RECEPTION, encoding="utf-8")
        (self.package / "ddd.config.json").write_text(json.dumps({"ddd_xml": "domain-v2.xml"}), encoding="utf-8")
        self.package_before_loading = {path.name: path.read_bytes() for path in self.package.iterdir()}
        self.cwd_before_loading = Path.cwd()

    def when_the_loaded_domain_is_serialized_and_restored(self):
        resource = self.loaded.domain.as_json_api_dict()
        self.restored_domain = Domain.create_from_json_api_data(
            resource["data"], IncludedObject(resource["included"]), self.loaded.ontology
        )

    def then_candidates_and_their_policies_survive_loading_and_serialization(self):
        domain = self.restored_domain
        ask = domain.get_goal_for_plan_id("ask-name")
        badge = domain.get_goal_for_plan_id("read-badge")
        assert ask == badge
        assert ask.selected_plan_id != badge.selected_plan_id
        assert domain.get_accommodation_policy(ask).blocked
        policy = domain.get_accommodation_policy(badge)
        assert policy.feedback is False
        source, = policy.from_plans
        assert source.selected_plan_id == "desk"
        assert domain.get_goal_for_plan_id("resolve-name").is_resolve_goal()
        assert len(domain.get_plan(domain.get_goal_for_plan_id("resolve-name"))) == 0
        assert domain.select_plan_id(ask, set()) == "ask-name"
        ready = self.extended.parser.parse("badge_ready()")
        assert domain.select_plan_id(ask, {ready}) == "read-badge"
        assert self.loaded.ontology.get_predicate("asked-name").sort.is_boolean_sort()
        assert domain.get_plan(ask).top.type_ == "if_then_else"

    def then_the_loaded_service_contract_remains_explicit(self):
        query, = self.loaded.service_interface.queries
        assert query.name == "visitor_name"
        assert query.target.endpoint == "https://example.invalid/name"
        parameter, = query.parameters
        assert parameter.name == "badge_id"
        assert parameter.format == "value"
        assert parameter.is_optional is True

    def test_greeting_memory_and_cleanup_survive_loading_and_serialization(self, tmp_path):
        self.given_a_v2_package_with_greeting_memory_and_cleanup(tmp_path)

        self.when_the_extended_package_is_loaded()
        self.when_the_loaded_domain_is_serialized_and_restored()

        self.then_greeting_memory_and_cleanup_survive_serialization()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_a_v2_package_with_greeting_memory_and_cleanup(self, tmp_path):
        self.given_a_unified_v2_reception_package(tmp_path)
        source = '''<domain version="2" id="reception" name="ReceptionDomain">
  <ontology name="ReceptionOntology"><predicate name="visitor_name" sort="string"/></ontology>
  <plan id="collect"><goal><perform action="collect_visitor_name"/></goal>
    <content><greet/><findout predicate="visitor_name" allow-answer-from-pcom="true"/></content>
    <on-downdate><inform generate-end-turn="true">
      <proposition predicate="visitor_name" value="Ada"/>
    </inform></on-downdate>
  </plan>
</domain>'''
        (self.package / "domain-v2.xml").write_text(source, encoding="utf-8")
        self.package_before_loading["domain-v2.xml"] = source.encode("utf-8")

    def then_greeting_memory_and_cleanup_survive_serialization(self):
        goal = self.restored_domain.get_goal_for_plan_id("collect")
        greeting, question = self.restored_domain.get_plan(goal).iter_stack()
        assert greeting.type_ == "greet"
        assert question.allow_answer_from_pcom is True
        assert question.question.predicate.name == "visitor_name"
        cleanup = self.restored_domain.get_postplan(goal)
        assert [item.type_ for item in cleanup] == ["assume", "assume_issue", "end_turn"]
        assert cleanup[-1].timeout == 0.0

    @pytest.mark.parametrize("filename", ["missing.xml"])
    def test_a_missing_selected_document_never_falls_back_to_v1(self, tmp_path, filename):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_a_selected_filename(filename)

        self.when_package_loading_fails()

        self.then_loading_reports_the_selected_source_error(filename)
        self.then_loading_did_not_change_the_package_or_working_directory()

    def test_a_json_named_v2_source_is_rejected_as_unsupported(self, tmp_path):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_an_xml_document_named_as_json()

        self.when_package_loading_fails()

        self.then_json_v2_is_explicitly_unsupported()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_an_xml_document_named_as_json(self):
        (self.package / "domain-v2.json").write_text("<domain version=\"2\" id=\"reception\"/>")
        (self.package / "ddd.config.json").write_text(json.dumps({"ddd_xml": "domain-v2.json"}), encoding="utf-8")
        self.package_before_loading = {path.name: path.read_bytes() for path in self.package.iterdir()}

    def then_json_v2_is_explicitly_unsupported(self):
        assert self.error is not None
        diagnostic, = self.error.diagnostics
        assert diagnostic.code == "DDD2_INVALID_SOURCE_SELECTION"
        assert "JSON V2" in diagnostic.message

    def given_a_selected_filename(self, filename):
        (self.package / "ddd.config.json").write_text(json.dumps({"ddd_xml": filename}), encoding="utf-8")
        self.package_before_loading["ddd.config.json"] = (self.package / "ddd.config.json").read_bytes()

    def when_package_loading_fails(self):
        self.error = None
        try:
            self.when_the_package_is_loaded_normally()
        except DDDLoaderException as error:
            self.error = error

    def then_loading_reports_the_selected_source_error(self, filename):
        assert self.error is not None
        diagnostic, = self.error.diagnostics
        assert diagnostic.code == "DDD2_INPUT_ERROR"
        assert diagnostic.location.source_path == str(self.package / filename)
        assert diagnostic.severity == "error"

    @pytest.mark.parametrize(
        "source,code", [
            ('<domain>\n<broken>\n</domain>', "DDD2_INVALID_XML"),
            (
                '<!DOCTYPE domain [<!ENTITY external SYSTEM "file:///unreadable">]><domain version="2" id="reception"/>',
                "DDD2_UNSUPPORTED_XML"
            ),
            ('<domain name="V1Domain"/>', "DDD2_UNSUPPORTED_VERSION"),
            (
                '<domain version="2" id="reception"><plan id="bad"><goal><perform action="bad"/></goal>'
                '<content/><on-downdate><greet/></on-downdate></plan></domain>',
                "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
            ),
        ]
    )
    def test_invalid_v2_documents_report_source_diagnostics(self, tmp_path, source, code):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_invalid_selected_xml(source)

        self.when_package_loading_fails()

        self.then_the_selected_document_has_the_expected_diagnostic(code)
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_invalid_selected_xml(self, source):
        (self.package / "domain-v2.xml").write_text(source, encoding="utf-8")
        self.package_before_loading["domain-v2.xml"] = (self.package / "domain-v2.xml").read_bytes()

    def then_the_selected_document_has_the_expected_diagnostic(self, code):
        assert self.error is not None
        assert code in {diagnostic.code for diagnostic in self.error.diagnostics}
        assert all(
            diagnostic.location.source_path == str(self.package / "domain-v2.xml")
            for diagnostic in self.error.diagnostics
        )

    @pytest.mark.parametrize("selection", ["", 7, False, []])
    def test_invalid_xml_selections_are_configuration_errors(self, tmp_path, selection):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_a_selected_filename(selection)

        self.when_package_loading_fails()

        self.then_the_configuration_has_an_actionable_source_selection_error()

    def then_the_configuration_has_an_actionable_source_selection_error(self):
        assert self.error is not None
        diagnostic, = self.error.diagnostics
        assert diagnostic.code == "DDD2_INVALID_SOURCE_SELECTION"

    def test_selecting_both_a_json_bundle_and_v2_xml_is_rejected(self, tmp_path):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_conflicting_source_selections()

        self.when_package_loading_fails()

        self.then_the_configuration_has_an_actionable_source_selection_error()

    def given_conflicting_source_selections(self):
        (self.package / "ddd.config.json").write_text(
            json.dumps({
                "ddd_xml": "domain-v2.xml",
                "ddd_bundle": "ddd.json"
            }), encoding="utf-8"
        )

    def test_selected_v2_xml_is_authoritative_over_stale_component_files(self, tmp_path):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_unusable_v1_alternatives()

        self.when_the_package_is_loaded_normally()

        self.then_the_generated_plan_and_semantic_names_are_available()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_unusable_v1_alternatives(self):
        for filename in ("domain.xml", "ontology.xml", "service_interface.xml"):
            (self.package / filename).write_text("not a valid component", encoding="utf-8")
            self.package_before_loading[filename] = (self.package / filename).read_bytes()

    @pytest.mark.parametrize(
        "original,replacement,code", [
            (
                '<predicate name="visitor_name" sort="person_name"/>',
                '<predicate name="visitor_name" sort="person_name"/><predicate name="visitor_name" sort="string"/>',
                "DDD2_CONFLICTING_SORTS"
            ),
            ('format="value"', 'format="unsupported"', "DDD2_INVALID_SERVICE_PARAMETER_FORMAT"),
        ]
    )
    def test_ontology_and_service_validation_errors_block_loading(self, tmp_path, original, replacement, code):
        self.given_a_unified_v2_reception_package(tmp_path)
        self.given_invalid_selected_xml(V2_RECEPTION.replace(original, replacement))

        self.when_package_loading_fails()

        self.then_the_selected_document_has_the_expected_diagnostic(code)
        self.then_loading_did_not_change_the_package_or_working_directory()

    def test_nonfatal_synthesis_diagnostics_remain_visible_as_warnings(self, tmp_path):
        self.given_a_unified_v2_reception_package(tmp_path)
        self.given_an_inferred_static_sort_without_values()

        self.when_the_package_is_loaded_with_warnings_captured()

        self.then_the_package_is_usable_and_the_warning_retains_its_source()

    def given_an_inferred_static_sort_without_values(self):
        source = V2_RECEPTION.replace("</domain>", '<question predicate="unanswered"/></domain>')
        self.given_invalid_selected_xml(source)

    def when_the_package_is_loaded_with_warnings_captured(self):
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            self.when_the_package_is_loaded_normally()
        self.warnings = captured

    def then_the_package_is_usable_and_the_warning_retains_its_source(self):
        assert self.loaded.domain.get_goal_for_plan_id("read-badge").selected_plan_id == "read-badge"
        warning, = self.warnings
        assert warning.category is XMLV2LoadingWarning
        diagnostic = warning.message.diagnostic
        assert diagnostic.code == "DDD2_EMPTY_GENERATED_SORT"
        assert diagnostic.severity == "warning"
        assert diagnostic.location.source_path == str(self.package / "domain-v2.xml")

    def test_overridden_configuration_can_select_v2_without_changing_the_v1_default(self, tmp_path):
        self.given_an_unchanged_v1_package(tmp_path)
        self.given_a_separate_v2_loading_configuration()

        self.when_the_override_is_used_for_loading()

        self.then_the_generated_plan_and_semantic_names_are_available()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_a_separate_v2_loading_configuration(self):
        migrated = migrate_ddd(self.package / "ddd.config.json")
        (self.package / "domain-v2.xml").write_text(migrated.xml, encoding="utf-8")
        (self.package / "v2.config.json").write_text(json.dumps({"ddd_xml": "domain-v2.xml"}), encoding="utf-8")
        self.package_before_loading = {path.name: path.read_bytes() for path in self.package.iterdir()}

    def when_the_override_is_used_for_loading(self):
        with chdir(self.root):
            loader = DDDSetLoader([OverriddenDddConfig("reception", "v2.config.json")])
            self.loaded, = loader.ddds_as_list(["reception"])

    def test_the_v1_migrator_does_not_read_stale_components_of_a_v2_selected_package(self, tmp_path):
        self.given_a_migrated_xml_package(tmp_path)

        self.when_the_migrator_reads_the_v2_configuration()

        self.then_migration_rejects_the_v2_source_selection()

    def when_the_migrator_reads_the_v2_configuration(self):
        self.migration = migrate_ddd(self.package / "ddd.config.json")

    def then_migration_rejects_the_v2_source_selection(self):
        assert self.migration.xml is None
        diagnostic, = self.migration.diagnostics
        assert diagnostic.code == "MIGRATION_UNSUPPORTED_SOURCE"
        assert "V2" in diagnostic.message

    @pytest.mark.parametrize("arguments", [(), ("message", ), ("message", "context")])
    def test_loader_exception_keeps_standard_exception_arguments(self, arguments):
        self.given_standard_exception_arguments(arguments)

        self.when_the_loader_exception_is_created()

        self.then_the_exception_arguments_are_preserved()

    def given_standard_exception_arguments(self, arguments):
        self.exception_arguments = arguments

    def when_the_loader_exception_is_created(self):
        self.created_exception = DDDLoaderException(*self.exception_arguments)

    def then_the_exception_arguments_are_preserved(self):
        assert self.created_exception.args == self.exception_arguments
        assert self.created_exception.diagnostics == ()

    def test_loading_respects_the_xml_encoding_declaration(self, tmp_path):
        self.given_a_migrated_xml_package(tmp_path)
        self.given_selected_xml_encoded_as_utf16()

        self.when_the_package_is_loaded_normally()

        self.then_the_unicode_ontology_name_is_preserved()
        self.then_loading_did_not_change_the_package_or_working_directory()

    def given_selected_xml_encoded_as_utf16(self):
        source = '<?xml version="1.0" encoding="UTF-16"?>\n' + V2_RECEPTION.replace(
            'name="ReceptionOntology"', 'name="RéceptionOntology"'
        )
        (self.package / "domain-v2.xml").write_bytes(source.encode("utf-16"))
        self.package_before_loading["domain-v2.xml"] = (self.package / "domain-v2.xml").read_bytes()

    def then_the_unicode_ontology_name_is_preserved(self):
        assert self.loaded.ontology.name == "RéceptionOntology"

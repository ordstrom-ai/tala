import json

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.migration import migrate_ddd
from tala.ddd.test.migration_support import RECEPTION_SOURCES, write_v1_reception_package
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.ddd.xml_v2_service_interface import XMLV2ServiceInterfaceCompiler


class TestV1Migration:
    def test_selected_xml_sources_migrate_without_changing_the_inputs(self, tmp_path):
        self.given_a_v1_reception_package(tmp_path)

        self.when_the_configured_sources_are_migrated()
        self.when_the_generated_v2_document_is_compiled()

        self.then_the_semantic_names_and_authored_plan_are_preserved()
        self.then_the_original_source_files_are_unchanged()

    def given_a_v1_reception_package(self, tmp_path):
        self.package = write_v1_reception_package(tmp_path)
        self.inputs = dict(RECEPTION_SOURCES)

    def when_the_configured_sources_are_migrated(self):
        self.result = migrate_ddd(self.package / "ddd.config.json")

    def when_the_generated_v2_document_is_compiled(self):
        self.parsed = None
        if self.result.xml is None:
            return
        self.parsed = DDDXMLV2Frontend().parse(self.result.xml, source_path="generated-v2.xml")
        self.synthesis = XMLV2OntologySynthesizer().synthesize(self.parsed.domain)
        self.domain = XMLV2NamedPlanCompiler().compile(
            self.parsed.domain, self.synthesis.ontology, ddd_name="reception", marker_names=self.synthesis.marker_names
        )
        self.services = XMLV2ServiceInterfaceCompiler().compile(self.parsed.domain, self.synthesis.ontology)

    def then_the_semantic_names_and_authored_plan_are_preserved(self):
        assert self.result.xml is not None, self.result.diagnostics
        assert self.result.diagnostics == ()
        assert self.parsed.domain.id == "reception"
        assert self.domain.diagnostics == ()
        assert self.services.diagnostics == ()
        assert self.synthesis.ontology.name == "ReceptionOntology"
        assert self.domain.domain.name == "ReceptionDomain"
        goal = self.domain.domain.get_goal_for_plan_id("perform-collect_visitor_name")
        assert goal.action.name == "collect_visitor_name"
        question, completion = self.domain.domain.get_plan(goal)
        assert question.question.predicate.name == "visitor_name"
        assert completion.postconfirm is False

    def then_the_original_source_files_are_unchanged(self):
        assert sorted(path.name for path in self.package.iterdir()) == sorted(self.inputs)
        assert {path.name: path.read_text(encoding="utf-8") for path in self.package.iterdir()} == self.inputs

    @pytest.mark.parametrize("source_format", ["bundle", "split"])
    def test_json_selected_by_configuration_is_refused_without_xml_fallback(self, tmp_path, source_format):
        self.given_a_v1_reception_package(tmp_path)
        self.given_configured_json_sources(source_format)

        self.when_the_configured_sources_are_migrated()
        self.then_json_input_is_explicitly_unsupported()
        self.then_the_original_source_files_are_unchanged()

    def given_configured_json_sources(self, source_format):
        if source_format == "split":
            files = {}
            for name in ("ontology", "domain", "service_interface"):
                files[name] = f"{name}.json"
                self.inputs[files[name]] = "{}"
            config = {"ddd_files": files}
        else:
            self.inputs["active.json"] = "{}"
            config = {"ddd_bundle": "active.json"}
        self.inputs["ddd.config.json"] = json.dumps(config)
        for name, content in self.inputs.items():
            (self.package / name).write_text(content, encoding="utf-8")

    def then_json_input_is_explicitly_unsupported(self):
        assert self.result.xml is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "MIGRATION_UNSUPPORTED_SOURCE"

    def test_an_explicit_empty_resolve_plan_is_preserved(self, tmp_path):
        self.given_a_v1_reception_package(tmp_path)
        self.given_an_empty_resolve_plan()

        self.when_the_configured_sources_are_migrated()

        self.then_the_resolve_plan_remains_declared_and_empty()
        self.then_the_original_source_files_are_unchanged()

    def given_an_empty_resolve_plan(self):
        self.inputs["domain.xml"] = '''<domain name="ReceptionDomain">
  <goal type="resolve" question_type="wh_question" predicate="visitor_name"><plan/></goal>
</domain>'''
        (self.package / "domain.xml").write_text(self.inputs["domain.xml"], encoding="utf-8")

    def then_the_resolve_plan_remains_declared_and_empty(self):
        assert self.result.xml is not None, self.result.diagnostics
        parsed = DDDXMLV2Frontend().parse(self.result.xml)
        plan, = parsed.domain.plans
        assert plan.id == "resolve-visitor_name"
        assert plan.goal.name == "resolve"
        assert plan.goal.attributes["predicate"] == "visitor_name"
        assert plan.content == ()

    def test_plan_ids_are_deterministic_and_semantic_names_are_not_normalized(self, tmp_path):
        self.given_a_v1_reception_package(tmp_path)
        self.given_colliding_plan_id_stems()

        self.when_the_configured_sources_are_migrated()
        self.when_the_same_package_is_migrated_again()

        self.then_plan_ids_are_unique_and_repeatable()

    def given_colliding_plan_id_stems(self):
        self.inputs["domain.xml"] = '''<domain name="ReceptionDomain">
  <goal type="perform" action="collect:name"><plan/></goal>
  <goal type="perform" action="collect-name"><plan/></goal>
</domain>'''
        self.inputs[
            "ontology.xml"
        ] = '<ontology name="ReceptionOntology"><action name="collect:name"/><action name="collect-name"/></ontology>'
        for name in ("domain.xml", "ontology.xml"):
            (self.package / name).write_text(self.inputs[name], encoding="utf-8")

    def when_the_same_package_is_migrated_again(self):
        self.repeated_result = migrate_ddd(self.package / "ddd.config.json")

    def then_plan_ids_are_unique_and_repeatable(self):
        assert self.result.xml is not None, self.result.diagnostics
        assert self.repeated_result == self.result
        parsed = DDDXMLV2Frontend().parse(self.result.xml)
        assert [plan.id for plan in parsed.domain.plans] == ["perform-collect-name", "perform-collect-name-2"]
        assert [plan.goal.attributes["action"] for plan in parsed.domain.plans] == ["collect:name", "collect-name"]
        assert [mapping.source_location.line for mapping in self.result.plans] == [2, 3]

    @pytest.mark.parametrize("domain_id", ["", "not an XML name"])
    def test_invalid_explicit_domain_ids_are_reported(self, tmp_path, domain_id):
        self.given_a_v1_reception_package(tmp_path)
        self.given_an_explicit_domain_id(domain_id)

        self.when_migration_uses_the_explicit_domain_id()

        self.then_the_domain_id_is_rejected()

    def given_an_explicit_domain_id(self, domain_id):
        self.domain_id = domain_id

    def when_migration_uses_the_explicit_domain_id(self):
        self.result = migrate_ddd(self.package / "ddd.config.json", domain_id=self.domain_id)

    def then_the_domain_id_is_rejected(self):
        assert self.result.xml is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "DDD2_INVALID_ID"

    @pytest.mark.parametrize("config", [[], {"ddd_files": None}, {"ddd_files": {"domain": 7}}])
    def test_malformed_configurations_return_diagnostics(self, tmp_path, config):
        self.given_a_v1_reception_package(tmp_path)
        self.given_an_invalid_configuration(config)

        self.when_the_configured_sources_are_migrated()

        self.then_the_configuration_error_is_reported()

    def given_an_invalid_configuration(self, config):
        (self.package / "ddd.config.json").write_text(json.dumps(config), encoding="utf-8")

    def then_the_configuration_error_is_reported(self):
        assert self.result.xml is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "MIGRATION_INVALID_CONFIG"
        assert diagnostic.location.source_path == str(self.package / "ddd.config.json")

    def test_a_schema_error_points_to_the_invalid_v1_declaration(self, tmp_path):
        self.given_a_v1_reception_package(tmp_path)
        self.given_a_predicate_without_a_sort()

        self.when_the_configured_sources_are_migrated()

        self.then_the_invalid_declaration_is_located()

    def given_a_predicate_without_a_sort(self):
        (self.package / "ontology.xml").write_text(
            '''<ontology name="ReceptionOntology">
  <predicate name="visitor_name"/>
</ontology>''', encoding="utf-8"
        )

    def then_the_invalid_declaration_is_located(self):
        assert self.result.xml is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "MIGRATION_INVALID_V1"
        assert diagnostic.location.source_path == str(self.package / "ontology.xml")
        assert diagnostic.location.line == 2

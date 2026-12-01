from xml.etree import ElementTree as ET

import pytest

from tala.ddd.ddd_xml_compiler import DDDXMLCompiler
from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.migration import migrate_ddd
from tala.ddd.parser import Parser
from tala.ddd.test.migration_support import RECEPTION_SOURCES, write_v1_reception_package
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.ddd.xml_v2_service_interface import XMLV2ServiceInterfaceCompiler
from tala.model.ontology import Ontology


class TestMigrationConstructs:
    @pytest.mark.parametrize(
        "content", [
            '<jumpto type="perform" action="target"/>',
            '<replace_goal type="perform" action="target"/>',
            '<findout type="wh_question" predicate="visitor_name" force="true"/>',
            '<findout type="yn_question" predicate="confirmed" force="true">'
            '<proposition predicate="visitor_name" value="Ada"/></findout>',
            '<findout type="wh_question" predicate="visitor_name" alts_predicate="visitor_name"/>',
            '<findout type="wh_question" predicate="visitor_name" allow_answer_from_pcom="true"/>',
            '<findout type="wh_question" predicate="visitor_name" allow_answer_from_pcom="false"/>',
            '<findout type="yn_question" predicate="confirmed" allow_answer_from_pcom="true"/>',
            '<findout type="goal" allow_answer_from_pcom="true"/>',
            '<findout type="kpq" allow_answer_from_pcom="true">'
            '<embedded_question type="wh_question" predicate="visitor_name"/></findout>',
            '<findout type="alt_question" allow_answer_from_pcom="true">'
            '<alt><perform action="target"/></alt>'
            '<alt><resolve type="wh_question" predicate="visitor_name"/></alt></findout>',
            '<findout type="yn_question" predicate="confirmed"/>',
            '<findout type="kpq"><embedded_question type="wh_question" predicate="visitor_name"/></findout>',
            '<once id="asked_name"><findout type="wh_question" predicate="visitor_name"/></once>',
            '<if><has_value predicate="visitor_name"/><then><get_done action="target" step="2"/></then></if>',
            '<invoke_service_action name="Lookup" preconfirm="assertive" postconfirm="true" downdate_plan="true"/>',
            '<invoke_service_query type="yn_question"><proposition predicate="confirmed"/></invoke_service_query>',
            '<greet/>',
            '<if><has_value predicate="visitor_name"/><else><greet/></else></if>',
        ]
    )
    def test_compiled_plan_items_preserve_v1_behavior(self, tmp_path, content):
        self.given_a_package_with_plan_content(tmp_path, content)

        self.when_the_v1_plan_is_compiled()
        self.when_the_package_is_migrated_and_compiled()

        self.then_the_compiled_plan_items_match_v1()

    def given_a_package_with_plan_content(self, tmp_path, content):
        self.package = write_v1_reception_package(tmp_path)
        self.domain_xml = f'''<domain name="ReceptionDomain">
  <goal type="perform" action="collect_visitor_name"><plan>{content}</plan></goal>
  <goal type="perform" action="target"><plan/></goal>
</domain>'''
        self.ontology_xml = RECEPTION_SOURCES["ontology.xml"].replace(
            "</ontology>", '<predicate name="confirmed" sort="boolean"/><action name="target"/></ontology>'
        )
        self.service_xml = '''<service_interface>
  <action name="Lookup"><parameters><parameter predicate="visitor_name" optional="true" format="value"/></parameters>
    <failure_reasons><failure_reason name="not_found"/></failure_reasons>
    <target><http endpoint="https://example.invalid/lookup"/></target>
  </action>
</service_interface>'''
        self.write_sources()

    def write_sources(self):
        for filename, content in (("domain.xml", self.domain_xml), ("ontology.xml", self.ontology_xml),
                                  ("service_interface.xml", self.service_xml)):
            (self.package / filename).write_text(content, encoding="utf-8")

    def when_the_v1_plan_is_compiled(self):
        compiler = DDDXMLCompiler()
        ontology = Ontology(**compiler.compile_ontology(self.ontology_xml))
        parser = Parser("reception", ontology, "ReceptionDomain")
        self.v1_domain = compiler.compile_domain("reception", self.domain_xml, ontology, parser)

    def when_the_package_is_migrated_and_compiled(self):
        self.result = migrate_ddd(self.package / "ddd.config.json")
        self.compilation = None
        if self.result.xml is None:
            return
        self.source = DDDXMLV2Frontend().parse(self.result.xml).domain
        synthesis = XMLV2OntologySynthesizer().synthesize(self.source)
        self.compilation = XMLV2NamedPlanCompiler().compile(
            self.source, synthesis.ontology, ddd_name="reception", marker_names=synthesis.marker_names
        )
        self.services = XMLV2ServiceInterfaceCompiler().compile(self.source, synthesis.ontology)

    def then_the_compiled_plan_items_match_v1(self):
        assert self.result.xml is not None, self.result.diagnostics
        assert self.compilation.diagnostics == ()
        goal = self.compilation.domain.get_goal_for_plan_id("perform-collect_visitor_name")
        migrated_items = self.compilation.domain.get_plan(goal)
        original_items = self.v1_domain["plans"][0]["plan"]
        assert [item.as_dict() for item in migrated_items] == [item.as_dict() for item in original_items]

    @pytest.mark.parametrize("item_name", ["findout", "raise"])
    @pytest.mark.parametrize("question_type,option_count", [("goal", 1), ("goal", 2), ("alt_question", 2)])
    def test_inline_menu_options_preserve_the_v1_question(self, tmp_path, item_name, question_type, option_count):
        self.given_a_package_with_inline_menu_options(tmp_path, item_name, question_type, option_count)

        self.when_the_v1_plan_is_compiled()
        self.when_the_package_is_migrated_and_compiled()

        self.then_the_compiled_plan_items_match_v1()
        self.then_the_inline_menu_options_remain_at_their_original_site()

    def given_a_package_with_inline_menu_options(self, tmp_path, item_name, question_type, option_count):
        options = [
            '<alt><perform action="target"/></alt>',
            '<alt><resolve type="wh_question" predicate="visitor_name"/></alt>',
        ][:option_count]
        content = f'<{item_name} type="{question_type}">{"".join(options)}</{item_name}>'
        self.given_a_package_with_plan_content(tmp_path, content)
        self.menu_item_name = item_name
        self.original_options = ET.fromstring(content).findall("alt")

    def then_the_inline_menu_options_remain_at_their_original_site(self):
        root = ET.fromstring(self.result.xml)
        menu = root.find(f"plan/content/{self.menu_item_name}")
        migrated_options = menu.findall("alt")
        assert len(migrated_options) == len(self.original_options)
        for original, migrated in zip(self.original_options, migrated_options, strict=True):
            original_descriptor, = original
            migrated_descriptor, = migrated
            assert migrated_descriptor.tag == original_descriptor.tag
            for attribute in ("action", "predicate"):
                assert migrated_descriptor.attrib.get(attribute) == original_descriptor.attrib.get(attribute)
        assert self.source.questions == ()

    @pytest.mark.parametrize("end_turn", ["true", "false"])
    def test_cleanup_announcements_preserve_v1_items_and_turn_boundaries(self, tmp_path, end_turn):
        self.given_a_package_with_plan_content(tmp_path, '<findout predicate="visitor_name"/>')
        self.given_a_cleanup_announcement(end_turn)

        self.when_the_v1_plan_is_compiled()
        self.when_the_package_is_migrated_and_compiled()

        self.then_the_cleanup_items_and_their_order_match_v1()

    def given_a_cleanup_announcement(self, end_turn):
        cleanup = f'''<postplan>
  <forget_shared predicate="visitor_name"/>
  <inform generate_end_turn="{end_turn}"><proposition predicate="visitor_name" value="Ada"/></inform>
</postplan>'''
        self.domain_xml = self.domain_xml.replace('</plan></goal>', f'</plan>{cleanup}</goal>', 1)
        self.write_sources()

    def then_the_cleanup_items_and_their_order_match_v1(self):
        assert self.result.xml is not None, self.result.diagnostics
        assert self.compilation.diagnostics == ()
        goal = self.compilation.domain.get_goal_for_plan_id("perform-collect_visitor_name")
        migrated_cleanup = self.compilation.domain.get_postplan(goal)
        original_cleanup = self.v1_domain["plans"][0]["postplan"]
        assert [item.as_dict() for item in migrated_cleanup] == [item.as_dict() for item in original_cleanup]

    def test_question_settings_and_explicit_declarations_are_preserved(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<findout type="wh_question" predicate="visitor_name"/>')
        self.given_question_grounding_and_accommodation_settings()

        self.when_the_package_is_migrated_and_compiled()

        self.then_question_settings_and_service_contracts_are_preserved()

    def given_question_grounding_and_accommodation_settings(self):
        settings = '''<parameters question_type="wh_question" predicate="visitor_name" always_ground="true"
  allow_goal_accommodation="false" source="service" incremental="true" max_spoken_alts="3">
  <always_relevant/><ask_feature predicate="visitor_city" kpq="true"/>
</parameters>'''
        self.domain_xml = self.domain_xml.replace("</domain>", settings + "</domain>")
        self.ontology_xml = self.ontology_xml.replace(
            "</ontology>", '<predicate name="visitor_city" sort="string" feature_of="visitor_name"/></ontology>'
        )
        self.write_sources()

    def then_question_settings_and_service_contracts_are_preserved(self):
        assert self.result.xml is not None, self.result.diagnostics
        assert self.compilation.diagnostics == ()
        question, = self.source.questions
        assert question.attributes["always-ground"] == "true"
        assert question.attributes["always-relevant"] == "true"
        assert question.attributes["allow-goal-accommodation"] == "false"
        assert question.attributes["incremental"] == "true"
        assert question.attributes["max-spoken-alts"] == "3"
        assert self.services.diagnostics == ()
        root = ET.fromstring(self.result.xml)
        predicates = {element.attrib["name"] for element in root.findall("ontology/predicate")}
        assert predicates == {"visitor_name", "confirmed", "visitor_city"}
        assert root.find("service-interface/action/target/http").attrib["endpoint"] == "https://example.invalid/lookup"
        assert root.find("service-interface/action/parameters/parameter").attrib == {
            "predicate": "visitor_name",
            "optional": "true",
            "format": "value"
        }
        assert root.find("service-interface/action/failure-reasons/failure-reason").attrib["name"] == "not_found"

    def test_ignored_v1_domain_metadata_is_removed_with_a_notice(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<signal_action_completion/>')
        self.given_legacy_domain_metadata()

        self.when_the_package_is_migrated_and_compiled()

        self.then_the_removed_metadata_is_reported()

    def given_legacy_domain_metadata(self):
        self.domain_xml = self.domain_xml.replace(
            'name="ReceptionDomain"', 'name="ReceptionDomain" is_super_domain="true"'
        )
        self.write_sources()

    def then_the_removed_metadata_is_reported(self):
        assert self.result.xml is not None, self.result.diagnostics
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "MIGRATION_REMOVED_METADATA"
        assert diagnostic.severity == "warning"
        assert diagnostic.location.source_path == str(self.package / "domain.xml")
        assert "is-super-domain" not in self.source.source.attributes

    def test_completion_hooks_are_blocked_instead_of_dropped(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<signal_action_completion/>')
        self.given_a_v1_completion_hook()

        self.when_the_package_is_migrated_and_compiled()

        self.then_the_completion_hook_is_reported_at_its_source()

    def given_a_v1_completion_hook(self):
        self.domain_xml = self.domain_xml.replace('</plan>', '</plan>\n<on_completion><forget_all/></on_completion>', 1)
        self.write_sources()

    def then_the_completion_hook_is_reported_at_its_source(self):
        assert self.result.xml is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.severity == "error"
        assert diagnostic.location.source_path == str(self.package / "domain.xml")
        assert diagnostic.location.line == 3
        assert "on-completion" in diagnostic.message

    def test_wh_domain_queries_retain_their_explicit_results(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<invoke_domain_query predicate="visitor_name"/>')
        self.given_an_explicit_wh_enumeration()

        self.when_the_package_is_migrated_and_compiled()

        self.then_the_query_and_its_results_are_preserved()

    def given_an_explicit_wh_enumeration(self):
        self.domain_xml = self.domain_xml.replace(
            "</domain>", '''<query question_type="wh_question" predicate="visitor_name">
  <enumerate randomize="false"><individual value="Ada"/></enumerate>
</query></domain>'''
        )
        self.write_sources()

    def then_the_query_and_its_results_are_preserved(self):
        assert self.result.xml is not None, self.result.diagnostics
        query, = self.source.source.children_named("query")
        assert query.attributes == {"predicate": "visitor_name"}
        assert query.children[0].children[0].attributes["value"] == "Ada"

    def test_yes_no_settings_can_include_hints_without_changing_the_question(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<findout type="yn_question" predicate="confirmed"/>')
        self.given_yes_no_settings_with_a_hint()

        self.when_the_package_is_migrated_and_compiled()

        self.then_the_yes_no_identity_and_hint_are_preserved()

    def given_yes_no_settings_with_a_hint(self):
        self.domain_xml = self.domain_xml.replace(
            "</domain>", '''<parameters question_type="yn_question" predicate="confirmed">
  <hint><inform><proposition predicate="visitor_name" value="Ada"/></inform></hint>
</parameters></domain>'''
        )
        self.write_sources()

    def then_the_yes_no_identity_and_hint_are_preserved(self):
        assert self.result.xml is not None, self.result.diagnostics
        question, = self.source.questions
        proposition, = question.children_named("proposition")
        assert proposition.attributes["predicate"] == "confirmed"
        assert len(question.children_named("hint")) == 1

    def test_missing_service_bindings_remain_explicitly_unbound(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<invoke_service_action name="UnconfiguredLookup"/>')

        self.when_the_package_is_migrated_and_compiled()

        self.then_no_service_target_is_invented()

    def then_no_service_target_is_invented(self):
        assert self.result.xml is not None, self.result.diagnostics
        unbound, = self.source.source.children_named("unbound-service-operation")
        assert unbound.attributes == {"kind": "action", "name": "UnconfiguredLookup"}
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "MIGRATION_UNBOUND_SERVICE"
        assert diagnostic.severity == "warning"
        assert diagnostic.location.source_path == str(self.package / "domain.xml")

    def test_linguistic_recognizers_stay_in_the_original_source(self, tmp_path):
        self.given_a_package_with_plan_content(tmp_path, '<signal_action_completion/>')
        self.given_a_linguistic_recognizer()

        self.when_the_package_is_migrated_and_compiled()

        self.then_the_linguistic_exclusion_is_reported_without_changing_its_source()

    def given_a_linguistic_recognizer(self):
        self.service_xml = self.service_xml.replace(
            "</service_interface>", '''<entity_recognizer name="VisitorRecognizer">
  <target><http endpoint="https://example.invalid/recognize"/></target>
</entity_recognizer></service_interface>'''
        )
        self.write_sources()

    def then_the_linguistic_exclusion_is_reported_without_changing_its_source(self):
        assert self.result.xml is not None, self.result.diagnostics
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "MIGRATION_EXCLUDED_LINGUISTIC_DATA"
        assert diagnostic.severity == "warning"
        assert diagnostic.location.source_path == str(self.package / "service_interface.xml")
        assert (self.package / "service_interface.xml").read_text(encoding="utf-8") == self.service_xml

    @pytest.mark.parametrize("v1_feedbackless,v2_feedback", [("true", False), ("false", True)])
    def test_v1_feedback_settings_migrate_to_one_v2_policy(self, tmp_path, v1_feedbackless, v2_feedback):
        self.given_a_package_with_plan_content(tmp_path, '<findout predicate="visitor_name"/>')
        self.given_v1_feedbackless_accommodation(v1_feedbackless)

        self.when_the_package_is_migrated_and_compiled()

        self.then_only_the_v2_policy_carries_the_feedback_setting(v2_feedback)

    def given_v1_feedbackless_accommodation(self, value):
        self.domain_xml = self.domain_xml.replace(
            'action="collect_visitor_name"', f'action="collect_visitor_name" accommodate_without_feedback="{value}"'
        )
        self.write_sources()

    def then_only_the_v2_policy_carries_the_feedback_setting(self, expected):
        assert self.result.xml is not None, self.result.diagnostics
        goal = self.compilation.domain.get_goal_for_plan_id("perform-collect_visitor_name")
        assert self.compilation.domain.accommodation_feedback_enabled(goal) is expected
        assert "accommodate-without-feedback" not in self.source.plans[0].attributes
        policy = self.compilation.domain.get_accommodation_policy(goal)
        assert policy.feedback is expected

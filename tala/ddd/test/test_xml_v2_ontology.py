from pathlib import Path

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "xml_v2"


class TestXMLV2OntologySynthesizer:
    @pytest.fixture(autouse=True)
    def forbid_external_requests(self, monkeypatch):
        self.given_network_requests_are_forbidden(monkeypatch)

    def test_synthesizes_an_ontology_from_the_reception_xml_file(self, monkeypatch):
        self.given_the_reception_xml_file()
        self.given_network_requests_are_forbidden(monkeypatch)

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_the_ontology_uses_the_explicit_predicate_sorts()
        self.then_goal_actions_are_distinct_from_service_operation_names()
        self.then_the_once_marker_has_its_defined_boolean_sort()

    def given_the_reception_xml_file(self):
        self.source_path = FIXTURE_DIRECTORY / "visitor_reception.xml"
        self.source = self.source_path.read_text(encoding="utf-8")

    def given_network_requests_are_forbidden(self, monkeypatch):
        monkeypatch.setattr("requests.sessions.Session.request", self.reject_network_request)
        monkeypatch.setattr("urllib.request.urlopen", self.reject_network_request)
        monkeypatch.setattr("urllib.request.urlretrieve", self.reject_network_request)

    @staticmethod
    def reject_network_request(*_args, **_kwargs):
        raise AssertionError("Ontology synthesis must not request external data")

    def when_the_source_is_parsed_and_its_ontology_is_synthesized(self):
        self.parsed = DDDXMLV2Frontend().parse(self.source, source_path=str(self.source_path))
        self.source_before = self.source_snapshot()
        self.result = XMLV2OntologySynthesizer().synthesize(self.parsed.domain)

    def source_snapshot(self):
        return tuple((element.name, dict(element.attributes), element.text, element.location, len(element.children))
                     for element in self.parsed.domain.source.walk())

    def then_the_ontology_uses_the_explicit_predicate_sorts(self):
        assert self.parsed.domain.source.children_named("ontology") == ()
        assert self.result.diagnostics == ()
        assert self.result.ontology.name == "visitor-reception"
        assert self.result.ontology.get_predicate("visitor-name").sort.name == "person_name"
        assert self.result.ontology.get_predicate("badge-id").sort.name == "string"

    def then_goal_actions_are_distinct_from_service_operation_names(self):
        assert self.result.ontology.ddd_specific_actions == {"open-door", "collect-visitor-name"}
        assert self.result.ontology.create_action("open-door").name == "open-door"

    def then_the_once_marker_has_its_defined_boolean_sort(self):
        once, = [element for element in self.parsed.domain.source.walk() if element.name == "once"]
        assert self.result.ontology.get_predicate("open-door-name-collected").sort.name == "boolean"
        assert self.result.marker_names[once.location] == "open-door-name-collected"

    def test_declares_an_individual_from_an_unexecuted_branch_in_a_real_file(self):
        self.given_the_implicit_ontology_xml_file()

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("greeting", "greeting-sort")
        self.then_individual_has_sort("welcome", "greeting-sort")
        self.then_parsed_source_has_not_been_mutated()

    def given_the_implicit_ontology_xml_file(self):
        self.source_path = FIXTURE_DIRECTORY / "implicit_ontology.xml"
        self.source = self.source_path.read_text(encoding="utf-8")

    def then_predicate_has_sort(self, predicate, sort_name, dynamic=False):
        assert self.result.ontology is not None
        sort = self.result.ontology.get_predicate(predicate).sort
        assert sort.name == sort_name
        assert sort.dynamic == dynamic

    def then_individual_has_sort(self, individual, sort_name):
        assert self.result.ontology.individuals[individual].name == sort_name
        value = self.result.ontology.create_individual(individual)
        assert value.value == individual

    def then_parsed_source_has_not_been_mutated(self):
        assert self.source_snapshot() == self.source_before

    @pytest.mark.parametrize("value", ["00123", "true"])
    def test_does_not_guess_a_builtin_sort_from_an_inline_value(self, value):
        self.given_a_domain(f'<inform><proposition predicate="code" value="{value}"/></inform>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("code", "code-sort")
        self.then_individual_has_sort(value, "code-sort")

    def given_a_domain(self, content="", declarations=""):
        self.source_path = "case.xml"
        self.source = (
            '<domain version="2" id="test-domain">\n' + declarations +
            '\n<plan id="p"><goal><perform action="task"/></goal><content>' + content + '</content></plan>\n</domain>'
        )

    def test_warns_but_builds_an_empty_generated_static_sort(self):
        self.given_a_domain('<findout predicate="unknown"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("unknown", "unknown-sort")
        self.then_diagnostic_is("DDD2_EMPTY_GENERATED_SORT", "warning")

    def then_diagnostic_is(self, code, severity):
        assert [(diagnostic.code, diagnostic.severity) for diagnostic in self.result.diagnostics] == [(code, severity)]
        diagnostic, = self.result.diagnostics
        assert diagnostic.location.source_path == str(self.source_path)
        assert diagnostic.location.line > 0
        assert diagnostic.location.column > 0
        if severity == "error":
            assert self.result.ontology is None

    def test_reports_conflicting_sort_constraints_with_both_locations(self):
        self.given_a_domain(
            '<findout predicate="value" sort="integer"/>',
            '<question predicate="value" sort="string"/>',
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_CONFLICTING_SORTS", "error")
        self.then_a_related_declaration_is_identified()
        self.then_the_question_and_findout_conflict_locations_are_reported()

    def then_a_related_declaration_is_identified(self):
        diagnostic, = self.result.diagnostics
        assert diagnostic.related_locations
        assert diagnostic.related_locations[0].source_path == str(self.source_path)
        assert diagnostic.related_locations[0] != diagnostic.location

    def then_the_question_and_findout_conflict_locations_are_reported(self):
        diagnostic, = self.result.diagnostics
        expected_locations = {
            element.location
            for element in self.parsed.domain.source.walk() if element.name in {"question", "findout"}
        }
        assert {diagnostic.location, *diagnostic.related_locations} == expected_locations

    def test_rejects_one_individual_name_used_in_distinct_generated_sorts(self):
        self.given_a_domain(
            '<inform><proposition predicate="visitor" value="anna"/></inform>'
            '<inform><proposition predicate="host" value="anna"/></inform>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INDIVIDUAL_SORT_CONFLICT", "error")
        self.then_a_related_declaration_is_identified()

    def test_accepts_an_explicit_common_sort_for_a_shared_individual(self):
        self.given_a_domain(
            '<inform><proposition predicate="visitor" value="anna" sort="person"/></inform>'
            '<inform><proposition predicate="host" value="anna" sort="person"/></inform>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("visitor", "person")
        self.then_predicate_has_sort("host", "person")
        self.then_individual_has_sort("anna", "person")

    def test_preserves_explicit_sort_predicate_individual_and_action_declarations(self):
        self.given_a_domain(
            declarations='''<ontology name="ExplicitOntology">
  <sort name="thing" dynamic="true"/>
  <sort name="colour-sort"/>
  <predicate name="goods" sort="thing"/>
  <predicate name="colour" sort="colour-sort" feature-of="goods" multiple-instances="true"/>
  <individual name="red" sort="colour-sort"/>
  <action name="standalone"/>
</ontology>'''
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_explicit_declarations_are_preserved()

    def then_explicit_declarations_are_preserved(self):
        assert self.result.diagnostics == ()
        assert self.result.ontology.name == "ExplicitOntology"
        assert self.result.ontology.get_predicate("goods").sort.dynamic is True
        colour = self.result.ontology.get_predicate("colour")
        assert colour.feature_of_name == "goods"
        assert colour.allows_multiple_instances() is True
        assert self.result.ontology.individuals["red"].name == "colour-sort"
        assert "standalone" in self.result.ontology.actions

    def test_infers_featurehood_from_an_explicit_question_feature_reference(self):
        self.given_a_domain(
            declarations=(
                '<question predicate="goods" sort="thing"><ask-feature predicate="colour"/></question>'
                '<question predicate="colour" sort="string"/>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_the_declared_feature_parent_is_preserved()

    def then_the_declared_feature_parent_is_preserved(self):
        assert self.result.ontology.get_predicate("colour").feature_of_name == "goods"

    def test_collects_individuals_from_domain_query_enumerations(self):
        self.given_a_domain(
            declarations=(
                '<query predicate="city"><enumerate><individual value="paris"/>'
                '<individual value="london"/></enumerate></query>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("city", "city-sort")
        self.then_individual_has_sort("paris", "city-sort")
        self.then_individual_has_sort("london", "city-sort")

    def test_exposes_inferred_declaration_provenance(self):
        self.given_the_implicit_ontology_xml_file()

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_generated_sort_and_member_have_source_provenance()

    def then_generated_sort_and_member_have_source_provenance(self):
        declarations = {(declaration.kind, declaration.name): declaration
                        for declaration in self.result.inferred_declarations}
        for key in (("sort", "greeting-sort"), ("individual", "welcome")):
            assert declarations[key].source_locations
            assert declarations[key].source_locations[0].source_path == str(self.source_path)
            assert declarations[key].reason

    def test_generated_sorts_do_not_reuse_explicit_sort_names(self):
        self.given_a_domain(
            '<inform><proposition predicate="value" value="one"/></inform>',
            '<ontology><sort name="value-sort" dynamic="true"/></ontology>',
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("value", "value-sort-2")
        self.then_the_explicit_colliding_sort_is_kept()

    def then_the_explicit_colliding_sort_is_kept(self):
        assert self.result.ontology.get_sort("value-sort").dynamic is True

    def test_generated_sort_names_avoid_predicate_names(self):
        self.given_a_domain(
            '<inform><proposition predicate="value" value="one"/></inform>',
            '<question predicate="value-sort" sort="string"/>',
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("value", "value-sort-2")

    def test_unnamed_once_markers_are_unique_and_stable_across_repeated_synthesis(self):
        self.given_a_domain(
            '<once><inform><proposition predicate="greeting" value="hello"/></inform></once>'
            '<once><inform><proposition predicate="greeting" value="goodbye"/></inform></once>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()
        self.when_the_same_source_is_synthesized_again()

        self.then_unnamed_markers_are_unique_stable_and_boolean()
        self.then_parsed_source_has_not_been_mutated()

    def when_the_same_source_is_synthesized_again(self):
        self.repeated = XMLV2OntologySynthesizer().synthesize(self.parsed.domain)

    def then_unnamed_markers_are_unique_stable_and_boolean(self):
        names = tuple(self.result.marker_names.values())
        assert len(names) == 2
        assert len(set(names)) == 2
        assert self.repeated.marker_names == self.result.marker_names
        for name in names:
            assert self.result.ontology.get_predicate(name).sort.name == "boolean"

    def test_explicit_once_marker_type_conflicts_are_not_silently_overwritten(self):
        self.given_a_domain('<once id="marker"/>', '<question predicate="marker" sort="string"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_CONFLICTING_SORTS", "error")
        self.then_a_related_declaration_is_identified()

    def test_declaration_order_does_not_change_the_synthesized_ontology(self):
        self.given_two_declaration_orders()

        self.when_both_sources_are_parsed_and_synthesized()

        self.then_both_ontologies_have_the_same_declarations()

    def given_two_declaration_orders(self):
        declaration = '<question predicate="greeting" sort="message"/>'
        plan = '<plan id="p"><goal><perform action="task"/></goal><content>'
        plan += '<inform><proposition predicate="greeting" value="hello"/></inform></content></plan>'
        self.sources = [
            '<domain version="2" id="order">' + declaration + plan + '</domain>',
            '<domain version="2" id="order">' + plan + declaration + '</domain>',
        ]

    def when_both_sources_are_parsed_and_synthesized(self):
        self.results = []
        for source in self.sources:
            parsed = DDDXMLV2Frontend().parse(source, source_path="order.xml")
            self.results.append(XMLV2OntologySynthesizer().synthesize(parsed.domain))

    def then_both_ontologies_have_the_same_declarations(self):
        first, second = self.results
        assert first.diagnostics == second.diagnostics == ()
        assert first.ontology.predicates == second.ontology.predicates
        assert first.ontology.sorts == second.ontology.sorts
        assert first.ontology.individuals == second.ontology.individuals
        assert first.ontology.actions == second.ontology.actions

    def test_service_signatures_supply_only_declared_predicate_constraints(self):
        self.given_a_domain(
            declarations='''<service-interface>
  <query name="result" sort="string">
    <parameters><parameter predicate="input" sort="integer"/></parameters>
    <target><http endpoint="https://unreachable.example/query"/></target>
  </query>
  <action name="NotAnOntologyAction">
    <parameters/>
    <target><frontend/></target>
  </action>
</service-interface>'''
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("result", "string")
        self.then_predicate_has_sort("input", "integer")
        self.then_service_action_names_are_not_ontology_actions()

    def then_service_action_names_are_not_ontology_actions(self):
        assert self.result.ontology.ddd_specific_actions == {"task"}

    @pytest.mark.parametrize("value", ["true", "false", "1", "0"])
    def test_explicit_boolean_values_are_literals_not_named_members(self, value):
        self.given_a_domain(f'<inform><proposition predicate="enabled" sort="boolean" value="{value}"/></inform>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("enabled", "boolean")
        self.then_no_nominal_members_or_warnings_are_created()

    def then_no_nominal_members_or_warnings_are_created(self):
        assert self.result.diagnostics == ()
        assert self.result.ontology.individuals == {}

    @pytest.mark.parametrize(
        "sort,value", [
            ("integer", "00123"),
            ("real", "12.5"),
            ("string", "a value with spaces"),
            ("person_name", "Anna Example"),
            ("datetime", "2026-11-29T10:00:00Z"),
            ("image", "https://unreachable.example/no-extension"),
            ("webview", "https://unreachable.example/view"),
        ]
    )
    def test_builtin_literal_handling_does_not_register_nominal_members_or_access_network(
        self, sort, value, monkeypatch
    ):
        self.given_a_domain(f'<inform><proposition predicate="value" sort="{sort}" value="{value}"/></inform>')
        self.given_network_requests_are_forbidden(monkeypatch)

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("value", sort)
        self.then_no_nominal_members_or_warnings_are_created()

    @pytest.mark.parametrize(
        "sort,value", [("integer", "abc"), ("real", "abc"), ("boolean", "maybe"), ("datetime", "yesterday")]
    )
    def test_reports_invalid_explicit_scalar_literals(self, sort, value):
        self.given_a_domain(f'<inform><proposition predicate="value" sort="{sort}" value="{value}"/></inform>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INVALID_LITERAL", "error")

    @pytest.mark.parametrize(
        "declaration", [
            '<sort/>',
            '<predicate/>',
            '<action/>',
            '<individual name="red"/>',
            '<individual sort="colour"/>',
            '<predicate name="value" sort=""/>',
        ]
    )
    def test_reports_incomplete_explicit_declarations_without_crashing(self, declaration):
        self.given_a_domain(declarations=f'<ontology>{declaration}</ontology>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INCOMPLETE_DECLARATION", "error")

    def test_reports_explicit_predicate_sort_name_ambiguity_with_both_locations(self):
        self.given_a_domain(
            declarations='<ontology><sort name="value"/><predicate name="value" sort="string"/></ontology>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_AMBIGUOUS_ONTOLOGY_NAME", "error")
        self.then_a_related_declaration_is_identified()

    def test_reports_explicit_predicate_action_name_ambiguity_with_both_locations(self):
        self.given_a_domain(
            declarations='<ontology><action name="value"/><predicate name="value" sort="string"/></ontology>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_AMBIGUOUS_ONTOLOGY_NAME", "error")
        self.then_a_related_declaration_is_identified()

    @pytest.mark.parametrize(
        "attribute,first,second,code", [
            ("dynamic", "true", "false", "DDD2_CONFLICTING_SORT_DECLARATIONS"),
            ("multiple-instances", "true", "false", "DDD2_CONFLICTING_MULTIPLICITY"),
        ]
    )
    def test_reports_conflicting_explicit_metadata(self, attribute, first, second, code):
        self.given_conflicting_metadata(attribute, first, second)

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is(code, "error")
        self.then_a_related_declaration_is_identified()

    def given_conflicting_metadata(self, attribute, first, second):
        declaration = '<sort name="thing"' if attribute == "dynamic" else '<predicate name="thing" sort="string"'
        declarations = f'<ontology>{declaration} {attribute}="{first}"/>{declaration} {attribute}="{second}"/></ontology>'
        self.given_a_domain(declarations=declarations)

    def test_reports_conflicting_structural_feature_parents(self):
        self.given_a_domain(
            declarations=(
                '<question predicate="goods" sort="thing"><ask-feature predicate="colour"/></question>'
                '<question predicate="car" sort="thing"><ask-feature predicate="colour"/></question>'
                '<question predicate="colour" sort="string"/>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_CONFLICTING_FEATURES", "error")
        self.then_a_related_declaration_is_identified()

    def test_explicit_feature_parent_is_preserved_when_multiple_questions_use_the_feature(self):
        self.given_an_explicit_feature_used_by_multiple_questions()

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_the_explicit_feature_parent_is_preserved_without_a_conflict()

    def given_an_explicit_feature_used_by_multiple_questions(self):
        self.given_a_domain(
            declarations=(
                '<ontology><sort name="thing"/><predicate name="goods" sort="thing"/>'
                '<predicate name="car" sort="thing"/><predicate name="colour" sort="string" '
                'feature-of="goods"/></ontology>'
                '<question predicate="goods"><ask-feature predicate="colour"/></question>'
                '<question predicate="car"><ask-feature predicate="colour"/></question>'
            )
        )

    def then_the_explicit_feature_parent_is_preserved_without_a_conflict(self):
        assert self.result.diagnostics == ()
        assert self.result.ontology.get_predicate("colour").feature_of_name == "goods"
        assert not any(
            declaration.kind == "feature" and declaration.name == "colour"
            for declaration in self.result.inferred_declarations
        )

    def test_shared_once_ids_refer_to_one_boolean_marker(self):
        self.given_a_domain('<once id="shared"/><once id="shared"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_both_once_elements_share_the_marker()

    def then_both_once_elements_share_the_marker(self):
        assert tuple(self.result.marker_names.values()) == ("shared", "shared")
        assert self.result.ontology.get_predicate("shared").sort.name == "boolean"
        marker, = [declaration for declaration in self.result.inferred_declarations if declaration.kind == "predicate"]
        assert len(marker.source_locations) == 2

    def test_generated_marker_names_avoid_authored_names(self):
        self.given_a_domain('<once/><once id="_once_1-2"/>', '<question predicate="_once_1" sort="string"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_marker_names_do_not_overwrite_authored_symbols()

    def then_marker_names_do_not_overwrite_authored_symbols(self):
        assert tuple(self.result.marker_names.values()) == ("_once_1-3", "_once_1-2")
        assert self.result.ontology.get_predicate("_once_1").sort.name == "string"

    def test_empty_sorts_named_by_annotations_also_produce_a_warning(self):
        self.given_a_domain('<findout predicate="goods" sort="thing"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("goods", "thing")
        self.then_diagnostic_is("DDD2_EMPTY_GENERATED_SORT", "warning")

    def test_typed_enumeration_members_constrain_the_query_sort(self):
        self.given_a_domain(
            declarations=(
                '<query predicate="colour"><enumerate><individual value="red" sort="colour-sort"/></enumerate></query>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("colour", "colour-sort")
        self.then_individual_has_sort("red", "colour-sort")

    def test_inline_query_condition_values_declare_members(self):
        self.given_a_domain(
            declarations='''<query predicate="greeting">
  <implication><antecedent predicate="language" value="english"/>
    <consequent predicate="greeting" value="hello"/></implication>
</query>'''
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_individual_has_sort("english", "language-sort")
        self.then_individual_has_sort("hello", "greeting-sort")

    def test_condition_predicate_references_are_not_ignored(self):
        self.given_a_domain('<if><has-private-value predicate="name" sort="string"/><then/></if>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("name", "string")

    def test_source_featurehood_is_reported_even_for_an_explicit_predicate(self):
        self.given_a_domain(
            declarations=(
                '<ontology><sort name="thing"/><predicate name="colour" sort="string"/></ontology>'
                '<question predicate="goods" sort="thing"><ask-feature predicate="colour"/></question>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_the_declared_feature_parent_is_preserved()
        self.then_inferred_feature_metadata_has_provenance()

    def then_inferred_feature_metadata_has_provenance(self):
        feature, = [declaration for declaration in self.result.inferred_declarations if declaration.kind == "feature"]
        assert feature.name == "colour"
        assert feature.source_locations
        assert feature.reason

    def test_invalid_individual_names_return_source_diagnostics(self):
        self.given_a_domain('<inform><proposition predicate="value" value="not a name"/></inform>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INVALID_INDIVIDUAL_NAME", "error")

    def test_unknown_explicit_ontology_attributes_are_not_silently_ignored(self):
        self.given_a_domain(declarations='<ontology unexpected="true"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INVALID_DECLARATION", "error")

    def test_builtin_sorts_cannot_be_redefined_as_dynamic_custom_sorts(self):
        self.given_a_domain(declarations='<ontology><sort name="string" dynamic="true"/></ontology>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_BUILTIN_SORT_REDECLARATION", "error")

    @pytest.mark.parametrize("member", ['<individual value="red" sort=""/>', '<individual/>'])
    def test_incomplete_enumeration_members_do_not_create_unsupported_sorts(self, member):
        self.given_a_domain(declarations=f'<query predicate="colour"><enumerate>{member}</enumerate></query>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INCOMPLETE_DECLARATION", "error")

    def test_reports_the_automatically_added_domain_sort_name_collision(self):
        self.given_a_domain('<findout predicate="domain" sort="string"/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_AMBIGUOUS_ONTOLOGY_NAME", "error")

    def test_an_explicit_empty_ontology_name_is_not_accepted(self):
        self.given_a_domain(declarations='<ontology name=""/>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INCOMPLETE_DECLARATION", "error")

    def test_one_explicit_member_name_cannot_have_two_sorts(self):
        self.given_a_domain(
            declarations=(
                '<ontology><individual name="red" sort="colour"/><individual name="red" sort="state"/></ontology>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INDIVIDUAL_SORT_CONFLICT", "error")
        self.then_a_related_declaration_is_identified()

    def test_dynamic_sorts_are_preserved_without_empty_sort_warnings(self):
        self.given_a_domain(
            '<findout predicate="goods" sort="thing"/>', '<ontology><sort name="thing" dynamic="1"/></ontology>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("goods", "thing", dynamic=True)
        self.then_no_nominal_members_or_warnings_are_created()

    def test_matching_builtin_literal_text_does_not_type_another_predicate(self):
        self.given_a_domain(
            '<inform><proposition predicate="number" sort="integer" value="00123"/></inform>'
            '<inform><proposition predicate="code" value="00123"/></inform>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("number", "integer")
        self.then_predicate_has_sort("code", "code-sort")
        self.then_individual_has_sort("00123", "code-sort")

    def test_conflicts_in_independent_predicates_are_both_reported(self):
        self.given_a_domain(
            '<findout predicate="first" sort="string"/><findout predicate="first" sort="integer"/>'
            '<findout predicate="second" sort="integer"/><findout predicate="second" sort="real"/>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_both_independent_sort_conflicts_are_reported()

    def then_both_independent_sort_conflicts_are_reported(self):
        assert self.result.ontology is None
        assert [diagnostic.code for diagnostic in self.result.diagnostics] == ["DDD2_CONFLICTING_SORTS"] * 2
        assert all(diagnostic.related_locations for diagnostic in self.result.diagnostics)

    def test_explicit_declarations_are_not_reported_as_synthesized(self):
        self.given_a_domain(
            declarations=(
                '<ontology><sort name="colour-sort"/><predicate name="colour" sort="colour-sort"/>'
                '<individual name="red" sort="colour-sort"/><action name="task"/></ontology>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_no_explicit_declarations_are_reported_as_inferred()

    def then_no_explicit_declarations_are_reported_as_inferred(self):
        assert self.result.diagnostics == ()
        assert self.result.inferred_declarations == ()

    def test_untyped_sort_naming_is_independent_of_use_order(self):
        self.given_two_untyped_use_orders()

        self.when_both_sources_are_parsed_and_synthesized()

        self.then_both_ontologies_have_the_same_declarations()

    def given_two_untyped_use_orders(self):
        first = '<inform><proposition predicate="value" value="one"/></inform>'
        second = '<inform><proposition predicate="value-sort" value="two"/></inform>'
        plan_start = '<domain version="2" id="order"><plan id="p"><goal><perform action="task"/></goal><content>'
        plan_end = '</content></plan></domain>'
        self.sources = [plan_start + first + second + plan_end, plan_start + second + first + plan_end]

    def test_predicates_cannot_be_their_own_feature_parents(self):
        self.given_a_domain(
            declarations='<ontology><predicate name="colour" sort="string" feature-of="colour"/></ontology>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INVALID_FEATURE", "error")

    def test_unknown_ontology_element_names_are_rejected(self):
        self.given_a_domain(declarations='<ontology><unknown name="value"/></ontology>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_UNSUPPORTED_ELEMENT", "error")

    def test_v1_ontology_keyword_spellings_are_not_silently_accepted(self):
        self.given_a_domain(
            declarations='<ontology><predicate name="colour" sort="string" multiple_instances="true"/></ontology>'
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_diagnostic_is("DDD2_INVALID_DECLARATION", "error")

    def test_semantic_identifiers_are_not_case_folded_or_rewritten(self):
        self.given_a_domain('<inform><proposition predicate="Greeting_Code" sort="String" value="HELLO"/></inform>')

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("Greeting_Code", "String")
        self.then_individual_has_sort("HELLO", "String")

    def test_random_query_selection_values_declare_members_without_executing_the_query(self):
        self.given_a_domain(
            declarations=(
                '<query predicate="city"><select-at-random><individual value="paris"/>'
                '<individual value="london"/></select-at-random></query>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_individual_has_sort("paris", "city-sort")
        self.then_individual_has_sort("london", "city-sort")

    @pytest.mark.parametrize("question_tag", ["label-question", "related-information"])
    def test_nested_question_metadata_contributes_typed_predicate_references(self, question_tag):
        self.given_a_domain(
            declarations=(
                f'<question predicate="main" sort="string"><{question_tag} predicate="name" sort="person_name"/></question>'
            )
        )

        self.when_the_source_is_parsed_and_its_ontology_is_synthesized()

        self.then_predicate_has_sort("name", "person_name")

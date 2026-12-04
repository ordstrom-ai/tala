from pathlib import Path

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.services.service_interface import ServiceInterface
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.ddd.xml_v2_service_interface import XMLV2ServiceInterfaceCompiler

RECEPTION_FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "visitor_reception.xml"


class TestXMLV2ServiceInterfaceCompiler:
    @pytest.fixture(autouse=True)
    def forbid_network_requests(self, monkeypatch):
        monkeypatch.setattr("requests.sessions.Session.request", self.reject_network_request)
        monkeypatch.setattr("urllib.request.urlopen", self.reject_network_request)
        monkeypatch.setattr("urllib.request.urlretrieve", self.reject_network_request)

    @staticmethod
    def reject_network_request(*_args, **_kwargs):
        raise AssertionError("Service-interface compilation must not make network requests")

    def test_compiles_service_contracts_from_the_reception_xml_file(self):
        self.given_the_reception_xml_file()

        self.when_the_source_is_compiled()
        self.when_the_service_interface_round_trips_through_the_existing_json_api()

        self.then_the_query_and_action_keep_their_explicit_inputs_and_targets()
        self.then_compiled_operations_are_located_in_the_source_file()
        self.then_the_service_interface_round_trips_through_the_existing_json_api()

    def given_the_reception_xml_file(self):
        self.source_path = str(RECEPTION_FIXTURE)
        self.source = RECEPTION_FIXTURE.read_text(encoding="utf-8")

    def when_the_source_is_compiled(self):
        self.parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)
        self.ontology = XMLV2OntologySynthesizer().synthesize(self.parsed.domain).ontology
        self.result = XMLV2ServiceInterfaceCompiler().compile(self.parsed.domain, self.ontology)

    def when_the_service_interface_round_trips_through_the_existing_json_api(self):
        data = self.result.service_interface.as_json_api_dict()
        self.restored = ServiceInterface.create_from_json_api_data(data["data"], None)

    def then_the_query_and_action_keep_their_explicit_inputs_and_targets(self):
        assert self.result.diagnostics == ()
        interface = self.result.service_interface
        query, = interface.queries
        action, = interface.actions
        assert query.name == "visitor-name"
        assert [parameter.name for parameter in query.parameters] == ["badge-id"]
        assert query.target.endpoint == "https://example.invalid/visitor-name"
        assert action.name == "OpenDoor"
        assert [parameter.name for parameter in action.parameters] == ["visitor-name"]
        assert action.target.endpoint == "https://example.invalid/open-door"
        assert interface.validators == []

    def then_compiled_operations_are_located_in_the_source_file(self):
        section, = self.parsed.domain.source.children_named("service-interface")
        assert dict(self.result.operation_locations
                    ) == {(operation.name, operation.attributes["name"]): operation.location
                          for operation in section.children}
        assert all(location.source_path == self.source_path for location in self.result.operation_locations.values())

    def then_the_service_interface_round_trips_through_the_existing_json_api(self):
        assert self.restored == self.result.service_interface

    def test_preserves_authored_parameters_without_moving_multiplicity_out_of_the_ontology(self):
        self.given_service_contracts(
            '<action name="Show"><parameters><parameter predicate="person" format="grammar_entry" optional="1"/>'
            '<parameter predicate="label" sort="string"/></parameters><target><frontend/></target></action>',
            declarations='<ontology><predicate name="person" sort="person_name" multiple-instances="true"/></ontology>',
        )

        self.when_the_source_is_compiled()

        self.then_the_frontend_action_preserves_parameter_metadata()

    def test_query_declares_supported_search_constraints_and_unit(self):
        self.given_service_contracts(
            '<query name="rooms"><parameters>'
            '<parameter predicate="search_area" search-constraints="one-of include"/>'
            '<parameter predicate="hourly_rate" search-constraints="interval" unit="SEK/hour"/>'
            '</parameters><target><http endpoint="https://example.invalid/rooms"/></target></query>',
            declarations=(
                '<ontology><sort name="area"/>'
                '<predicate name="search_area" sort="area" multiple-instances="true" '
                'search-constraints="one-of include"/>'
                '<predicate name="hourly_rate" sort="real" search-constraints="interval"/></ontology>'
            ),
        )

        self.when_the_source_is_compiled()
        self.when_the_service_interface_round_trips_through_the_existing_json_api()

        self.then_query_preserves_search_constraint_capabilities()

    def test_datetime_interval_query_uses_iso_bounds_without_a_unit(self):
        self.given_service_contracts(
            '<query name="events"><parameters>'
            '<parameter predicate="event_date" search-constraints="interval"/>'
            '</parameters><target><http endpoint="https://example.invalid/events"/></target></query>',
            declarations=(
                '<ontology><predicate name="event_date" sort="datetime" search-constraints="interval"/>'
                '</ontology>'
            ),
        )

        self.when_the_source_is_compiled()

        self.then_datetime_interval_contract_has_no_unit()

    def then_datetime_interval_contract_has_no_unit(self):
        assert self.result.diagnostics == ()
        query, = self.result.service_interface.queries
        parameter, = query.parameters
        assert parameter.search_constraints == ("interval", )
        assert parameter.unit is None

    def test_datetime_interval_query_rejects_an_explicit_unit(self):
        self.given_service_contracts(
            '<query name="events"><parameters>'
            '<parameter predicate="event_date" search-constraints="interval" unit="day"/>'
            '</parameters><target><http endpoint="https://example.invalid/events"/></target></query>',
            declarations=(
                '<ontology><predicate name="event_date" sort="datetime" search-constraints="interval"/>'
                '</ontology>'
            ),
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_CONTRACT", "parameter")

    def test_string_interval_query_is_rejected(self):
        self.given_service_contracts(
            '<query name="events"><parameters>'
            '<parameter predicate="event_name" search-constraints="interval" unit="text"/>'
            '</parameters><target><http endpoint="https://example.invalid/events"/></target></query>',
            declarations=(
                '<ontology><predicate name="event_name" sort="string" search-constraints="interval"/>'
                '</ontology>'
            ),
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_CONTRACT", "parameter")

    def then_query_preserves_search_constraint_capabilities(self):
        assert self.result.diagnostics == ()
        query, = self.result.service_interface.queries
        self.assert_constraint_parameter_metadata(query.parameters)
        restored_query, = self.restored.queries
        self.assert_constraint_parameter_metadata(restored_query.parameters)

    def test_rejects_query_constraint_capabilities_not_declared_by_the_predicate(self):
        self.given_service_contracts(
            '<query name="search_area"><parameters>'
            '<parameter predicate="search_area" search-constraints="one-of"/>'
            '</parameters><target><http endpoint="https://example.invalid/search"/></target></query>',
            declarations='<ontology><predicate name="search_area" sort="string"/></ontology>',
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_UNDECLARED_SEARCH_CONSTRAINT", "parameter")

    def test_rejects_numeric_interval_parameters_without_a_unit(self):
        self.given_service_contracts(
            '<query name="duration"><parameters>'
            '<parameter predicate="duration" search-constraints="interval"/>'
            '</parameters><target><http endpoint="https://example.invalid/search"/></target></query>',
            declarations=(
                '<ontology><predicate name="duration" sort="real" search-constraints="interval"/></ontology>'
            ),
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_CONTRACT", "parameter")

    def test_rejects_search_constraint_capabilities_on_actions(self):
        self.given_service_contracts(
            '<action name="filter"><parameters>'
            '<parameter predicate="area" search-constraints="one-of"/>'
            '</parameters><target><http endpoint="https://example.invalid/filter"/></target></action>',
            declarations='<ontology><predicate name="area" sort="string" search-constraints="one-of"/></ontology>',
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_CONTRACT", "parameter")

    @staticmethod
    def assert_constraint_parameter_metadata(parameters):
        assert [parameter.search_constraints for parameter in parameters] == [("one_of", "include"), ("interval", )]
        assert [parameter.unit for parameter in parameters] == [None, "SEK/hour"]

    def given_service_contracts(self, operations, *, declarations=""):
        self.source_path = "services.xml"
        self.source = (
            f'<domain version="2" id="services">{declarations}\n'
            f'<service-interface>\n{operations}\n</service-interface></domain>'
        )

    def then_the_frontend_action_preserves_parameter_metadata(self):
        assert self.result.diagnostics == ()
        action, = self.result.service_interface.actions
        assert action.target.is_frontend
        assert [(parameter.name, parameter.format, parameter.is_optional)
                for parameter in action.parameters] == [("person", "grammar_entry", True), ("label", "value", False)]
        assert self.ontology.get_predicate("person").allows_multiple_instances()
        assert self.ontology.get_predicate("label").sort.name == "string"

    def test_preserves_empty_inputs_and_http_action_failure_reasons(self):
        self.given_service_contracts(
            '<action name="Run"><parameters/><failure-reasons><failure-reason name="unavailable"/></failure-reasons>'
            '<target><http endpoint="https://example.invalid/run"/></target></action>'
            '<validator name="Check"><parameters/><target><http endpoint="https://example.invalid/check"/></target>'
            '</validator>',
            declarations='<question predicate="not-an-input" sort="string"/>',
        )

        self.when_the_source_is_compiled()

        self.then_zero_input_operations_have_no_inferred_inputs()

    def then_zero_input_operations_have_no_inferred_inputs(self):
        assert self.result.diagnostics == ()
        action, = self.result.service_interface.actions
        validator, = self.result.service_interface.validators
        assert action.parameters == validator.parameters == []
        assert [reason.name for reason in action.failure_reasons] == ["unavailable"]
        assert validator.name == "Check"
        assert validator.target.endpoint == "https://example.invalid/check"

    def test_without_service_declarations_compiles_an_empty_interface(self):
        self.given_a_source_without_services()

        self.when_the_source_is_compiled()

        self.then_the_interface_is_empty()

    def given_a_source_without_services(self):
        self.source_path = "no-services.xml"
        self.source = '<domain version="2" id="no-services"><question predicate="name" sort="string"/></domain>'

    def then_the_interface_is_empty(self):
        assert self.result.diagnostics == ()
        assert self.result.service_interface == ServiceInterface([], [], [])
        assert not self.result.operation_locations

    @pytest.mark.parametrize("format_value", ["unknown", ""])
    def test_rejects_an_unsupported_explicit_parameter_format(self, format_value):
        self.given_frontend_action_parameters(f'<parameter predicate="name" sort="string" format="{format_value}"/>')

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_PARAMETER_FORMAT", "parameter")

    def given_frontend_action_parameters(self, parameters):
        self.given_service_contracts(
            '<action name="Show"><parameters>\n' + parameters + '\n</parameters><target><frontend/></target></action>'
        )

    def then_compilation_fails_at(self, code, element_name):
        assert self.result.service_interface is None
        diagnostic, = self.result.diagnostics
        source_elements = [element for element in self.parsed.domain.source.walk() if element.name == element_name]
        assert diagnostic.code == code
        assert diagnostic.severity == "error"
        assert diagnostic.location == source_elements[-1].location

    def test_rejects_duplicate_parameters_with_both_source_locations(self):
        self.given_frontend_action_parameters(
            '<parameter predicate="name" sort="string"/>\n<parameter predicate="name" optional="true"/>'
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_DUPLICATE_SERVICE_PARAMETER", "parameter")
        self.then_the_first_parameter_location_is_reported()

    def then_the_first_parameter_location_is_reported(self):
        first, _ = [element for element in self.parsed.domain.source.walk() if element.name == "parameter"]
        diagnostic, = self.result.diagnostics
        assert diagnostic.related_locations == (first.location, )

    def test_rejects_failure_reasons_on_a_frontend_action(self):
        self.given_service_contracts(
            '<action name="Show"><parameters/><failure-reasons><failure-reason name="unavailable"/></failure-reasons>'
            '<target><frontend/></target></action>'
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INCOMPATIBLE_TARGET", "failure-reason")

    def test_rejects_an_unimplemented_service_parameter_mapping(self):
        self.given_frontend_action_parameters('<parameter predicate="name" sort="string" mapping="other"/>')

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_CONTRACT", "parameter")

    @pytest.mark.parametrize(
        "alternate_predicate,code", [
            ('<predicate name="other" sort="integer"/>', "DDD2_UNKNOWN_SERVICE_PREDICATE"),
            ('<predicate name="name" sort="integer"/>', "DDD2_SERVICE_SORT_MISMATCH"),
        ]
    )
    def test_rejects_parameters_that_disagree_with_the_supplied_ontology(self, alternate_predicate, code):
        self.given_frontend_action_parameters('<parameter predicate="name" sort="string"/>')
        self.given_an_alternate_ontology(alternate_predicate)

        self.when_the_source_is_compiled_against_the_alternate_ontology()

        self.then_compilation_fails_at(code, "parameter")

    def given_an_alternate_ontology(self, declaration):
        alternate_source = f'<domain version="2" id="services"><ontology>{declaration}</ontology></domain>'
        alternate = DDDXMLV2Frontend().parse(alternate_source).domain
        self.alternate_ontology = XMLV2OntologySynthesizer().synthesize(alternate).ontology

    def when_the_source_is_compiled_against_the_alternate_ontology(self):
        self.parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)
        self.result = XMLV2ServiceInterfaceCompiler().compile(self.parsed.domain, self.alternate_ontology)

    @pytest.mark.parametrize(
        "alternate_predicate,code", [
            ('<predicate name="other" sort="string"/>', "DDD2_UNKNOWN_SERVICE_PREDICATE"),
            ('<predicate name="name" sort="integer"/>', "DDD2_SERVICE_SORT_MISMATCH"),
        ]
    )
    def test_rejects_query_results_that_disagree_with_the_supplied_ontology(self, alternate_predicate, code):
        self.given_service_contracts(
            '<query name="name" sort="string"><parameters/>'
            '<target><http endpoint="https://example.invalid/name"/></target></query>'
        )
        self.given_an_alternate_ontology(alternate_predicate)

        self.when_the_source_is_compiled_against_the_alternate_ontology()

        self.then_compilation_fails_at(code, "query")

    @pytest.mark.parametrize(
        "reasons,code,element_name", [
            ("<failure-reasons><failure-reason/></failure-reasons>", "DDD2_INVALID_SERVICE_CONTRACT", "failure-reason"),
            ("<failure-reasons/><failure-reasons/>", "DDD2_INVALID_SERVICE_CONTRACT", "failure-reasons"),
            (
                '<failure-reasons><failure-reason name="unavailable"/><failure-reason name="unavailable"/></failure-reasons>',
                "DDD2_DUPLICATE_SERVICE_FAILURE_REASON", "failure-reason"
            ),
        ]
    )
    def test_rejects_incomplete_or_duplicate_action_failure_reasons(self, reasons, code, element_name):
        self.given_service_contracts(
            f'<action name="Show"><parameters/>{reasons}'
            '<target><http endpoint="https://example.invalid/show"/></target></action>'
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at(code, element_name)

    def test_does_not_emit_a_partial_interface_when_one_contract_is_invalid(self):
        self.given_service_contracts(
            '<action name="First"><parameters/><target><frontend/></target></action>'
            '<action name="Second"><parameters/><target><frontend unknown="option"/></target></action>'
        )

        self.when_the_source_is_compiled()

        self.then_compilation_fails_at("DDD2_INVALID_SERVICE_CONTRACT", "frontend")

    @pytest.mark.parametrize(
        "contract,code", [
            ('<action name="Show"><parameters/></action>', "DDD2_MISSING_SERVICE_CONTRACT"),
            ('<action name="Show"><target><frontend/></target></action>', "DDD2_MISSING_SERVICE_CONTRACT"),
            ('<action name="Show"><parameters/><target><http/></target></action>', "DDD2_MISSING_SERVICE_CONTRACT"),
            (
                '<validator name="Check"><parameters/><target><frontend/></target></validator>',
                "DDD2_INCOMPATIBLE_TARGET"
            ),
        ]
    )
    def test_frontend_blocks_incomplete_contracts_before_compilation(self, contract, code):
        self.given_service_contracts(contract)

        self.when_the_service_source_is_parsed()

        self.then_the_frontend_reports_a_service_error(code)

    def when_the_service_source_is_parsed(self):
        self.parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)

    def then_the_frontend_reports_a_service_error(self, code):
        assert self.parsed.domain is None
        diagnostic, = self.parsed.diagnostics
        assert (diagnostic.code, diagnostic.severity) == (code, "error")
        assert diagnostic.location.source_path == self.source_path

    def test_query_types_cannot_override_a_conflicting_ontology_declaration(self):
        self.given_service_contracts(
            '<query name="name" sort="integer"><parameters/>'
            '<target><http endpoint="https://example.invalid/name"/></target></query>',
            declarations='<ontology><predicate name="name" sort="string"/></ontology>',
        )

        self.when_the_service_source_is_parsed()
        self.when_the_ontology_is_synthesized()

        self.then_the_conflicting_sort_annotations_are_reported()

    def when_the_ontology_is_synthesized(self):
        self.synthesis = XMLV2OntologySynthesizer().synthesize(self.parsed.domain)

    def then_the_conflicting_sort_annotations_are_reported(self):
        assert self.synthesis.ontology is None
        diagnostic, = self.synthesis.diagnostics
        assert diagnostic.code == "DDD2_CONFLICTING_SORTS"
        assert {diagnostic.location, *diagnostic.related_locations} == {
            element.location
            for element in self.parsed.domain.source.walk() if element.name in {"query", "predicate"}
        }

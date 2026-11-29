from pathlib import Path

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "xml_v2"


class TestDDDXMLV2Frontend:
    def test_reads_a_named_perform_plan_as_source_definitions(self):
        self.given_a_named_perform_plan()

        self.when_the_v2_source_is_parsed()

        self.then_domain_names_default_to_its_id()
        self.then_the_named_plan_and_content_are_preserved()
        self.then_the_plan_source_location_is_preserved()

    def given_a_named_perform_plan(self):
        self.source = """<domain version="2" id="reception">
  <plan id="ask-name" preferred="true" resume-feedback="false">
    <goal><perform action="collect-visitor-name"/></goal>
    <content>
      <findout predicate="visitor-name" sort="person_name"/>
    </content>
  </plan>
</domain>"""

    def when_the_v2_source_is_parsed(self):
        self.result = DDDXMLV2Frontend().parse(self.source, source_path="reception.xml")

    def then_domain_names_default_to_its_id(self):
        assert self.result.diagnostics == ()
        assert self.result.domain.id == "reception"
        assert self.result.domain.name == "reception"
        assert self.result.domain.ontology_name == "reception"

    def then_the_named_plan_and_content_are_preserved(self):
        plan, = self.result.domain.plans
        assert plan.id == "ask-name"
        assert plan.goal.name == "perform"
        assert plan.goal.attributes["action"] == "collect-visitor-name"
        assert plan.attributes["preferred"] == "true"
        assert [item.name for item in plan.content] == ["findout"]
        assert plan.content[0].attributes["sort"] == "person_name"

    def then_the_plan_source_location_is_preserved(self):
        plan, = self.result.domain.plans
        assert plan.location.source_path == "reception.xml"
        assert plan.location.line == 2
        assert plan.location.column == 3

    def test_keeps_ordered_candidates_for_two_plans_with_the_same_goal(self):
        self.given_plans(
            self.perform_plan("ask-name", "collect-name"),
            self.perform_plan("badge-name", "collect-name"),
        )

        self.when_the_v2_source_is_parsed()

        self.then_goal_candidates_are("collect-name", ("ask-name", "badge-name"))

    def given_plans(self, *plans, declarations=""):
        self.source = '<domain version="2" id="reception">\n' + "\n".join(plans)
        self.source += "\n" + declarations + "\n</domain>"

    @staticmethod
    def perform_plan(plan_id, action, content=""):
        return (
            f'<plan id="{plan_id}"><goal><perform action="{action}"/></goal>'
            f"<content>{content}</content></plan>"
        )

    def then_goal_candidates_are(self, action, plan_ids):
        assert self.result.diagnostics == ()
        assert self.result.domain.goal_candidates[("perform", action)] == plan_ids

    @pytest.mark.parametrize("version", [None, "1", "3"])
    def test_reports_missing_or_unsupported_v2_version(self, version):
        self.given_a_domain_version(version)

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_UNSUPPORTED_VERSION")

    def given_a_domain_version(self, version):
        version_attribute = "" if version is None else f' version="{version}"'
        self.source = f'<domain{version_attribute} id="reception"/>'

    def then_source_is_rejected_with(self, code):
        assert self.result.domain is None
        assert [diagnostic.code for diagnostic in self.result.diagnostics] == [code]
        diagnostic, = self.result.diagnostics
        assert diagnostic.severity == "error"
        assert diagnostic.location.source_path == "reception.xml"
        assert diagnostic.location.line > 0
        assert diagnostic.location.column > 0

    def then_source_is_accepted(self):
        assert self.result.domain is not None
        assert self.result.diagnostics == ()

    def test_reports_duplicate_plan_ids_with_both_locations(self):
        self.given_plans(self.perform_plan("same", "first"), self.perform_plan("same", "second"))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_DUPLICATE_PLAN_ID")
        self.then_conflicting_plan_locations_are_preserved()

    def then_conflicting_plan_locations_are_preserved(self):
        diagnostic, = self.result.diagnostics
        assert (diagnostic.location.line, diagnostic.location.column) == (3, 1)
        related, = diagnostic.related_locations
        assert (related.line, related.column) == (2, 1)

    @pytest.mark.parametrize("plan_id", ["", "1plan", "a:b", "a/b", "two words"])
    def test_rejects_invalid_plan_identifiers(self, plan_id):
        self.given_plans(self.perform_plan(plan_id, "collect-name"))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_ID")

    @pytest.mark.parametrize(
        "plan", [
            '<plan><goal><perform action="collect-name"/></goal><content/></plan>',
            '<plan id="p"><goal><perform action="collect-name"/></goal></plan>',
            '<plan id="p"><content/></plan>',
            '<plan id="p"><goal><perform action="collect-name"/></goal><content/><content/></plan>',
        ]
    )
    def test_rejects_incomplete_or_duplicate_plan_structure(self, plan):
        self.given_plans(plan)

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_PLAN_STRUCTURE")

    def test_resolves_a_forward_named_plan_target(self):
        self.given_plans(
            self.perform_plan("first", "open-door", '<jumpto plan="second"/>'),
            self.perform_plan("second", "collect-name"),
        )

        self.when_the_v2_source_is_parsed()

        self.then_named_reference_is("jumpto", "first", "second")

    def then_named_reference_is(self, operation, source_id, target_id):
        assert self.result.diagnostics == ()
        reference, = self.result.domain.plan_references
        assert (reference.operation, reference.owner_plan_id,
                reference.referenced_plan_id) == (operation, source_id, target_id)
        assert reference.location.source_path == "reception.xml"

    def test_rejects_an_unknown_named_target(self):
        self.given_plans(self.perform_plan("first", "open-door", '<jumpto plan="missing"/>'))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_UNKNOWN_PLAN_TARGET")

    def test_accepts_explicit_replacement_by_another_plan_for_the_same_goal(self):
        self.given_plans(
            self.perform_plan("first", "collect-name", '<replace-goal plan="second"/>'),
            self.perform_plan("second", "collect-name"),
        )

        self.when_the_v2_source_is_parsed()

        self.then_named_reference_is("replace-goal", "first", "second")

    @pytest.mark.parametrize("target", ['plan="first"', 'action="collect-name"'])
    def test_rejects_replacing_a_plan_or_goal_with_itself(self, target):
        self.given_plans(self.perform_plan("first", "collect-name", f"<replace-goal {target}/>"))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_SELF_REPLACEMENT")

    def test_rejects_replacement_with_a_resolve_plan(self):
        self.given_plans(
            self.perform_plan("first", "collect-name", '<replace-goal plan="second"/>'),
            '<plan id="second"><goal><resolve predicate="visitor-name"/></goal><content/></plan>',
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INCOMPATIBLE_TARGET")

    def test_rejects_a_plan_target_on_assume_issue(self):
        self.given_plans(self.perform_plan("first", "collect-name", '<assume-issue plan="first"/>'))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INCOMPATIBLE_TARGET")

    def test_rejects_ambiguous_action_and_plan_targets(self):
        self.given_plans(
            self.perform_plan("first", "open-door", '<jumpto action="collect-name" plan="second"/>'),
            self.perform_plan("second", "collect-name"),
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_AMBIGUOUS_TARGET")

    def test_rejects_duplicate_question_configurations_not_repeated_uses(self):
        self.given_plans(
            self.perform_plan("first", "collect-name", '<findout predicate="visitor-name"/>'),
            declarations=(
                '<question predicate="visitor-name" sort="person_name"/>\n'
                '<question predicate="visitor-name" always-ground="true"/>'
            ),
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_DUPLICATE_QUESTION")

    @pytest.mark.parametrize(
        "contract", [
            '<query name="visitor-name"><target><http endpoint="https://service.example/name"/></target></query>',
            '<query name="visitor-name"><parameters/></query>',
        ]
    )
    def test_requires_explicit_service_parameters_and_target(self, contract):
        self.given_plans(declarations=f"<service-interface>{contract}</service-interface>")

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_MISSING_SERVICE_CONTRACT")

    def test_collects_independent_reference_and_duplicate_errors(self):
        self.given_plans(
            self.perform_plan("same", "first", '<jumpto plan="missing"/>'),
            self.perform_plan("same", "second"),
        )

        self.when_the_v2_source_is_parsed()

        self.then_no_domain_is_emitted_for_independent_errors()

    def then_no_domain_is_emitted_for_independent_errors(self):
        assert self.result.domain is None
        assert {diagnostic.code
                for diagnostic in self.result.diagnostics} == {"DDD2_DUPLICATE_PLAN_ID", "DDD2_UNKNOWN_PLAN_TARGET"}

    def test_returns_a_source_diagnostic_for_malformed_xml(self):
        self.given_source('<domain version="2" id="reception">')

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_XML")

    def given_source(self, source):
        self.source = source

    def test_rejects_doctype_without_loading_external_definitions(self):
        self.given_source(
            '<!DOCTYPE domain SYSTEM "https://example.invalid/domain.dtd">'
            '<domain version="2" id="reception"/>'
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_UNSUPPORTED_XML")

    def test_rejects_a_non_domain_root(self):
        self.given_source('<other version="2" id="reception"/>')

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_ROOT")

    def test_rejects_an_unknown_plan_item(self):
        self.given_plans(self.perform_plan("first", "collect-name", "<magic/>"))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_UNSUPPORTED_ELEMENT")

    def test_rejects_attribute_and_conditional_preference_together(self):
        self.given_plans(
            '<plan id="p" preferred="true"><goal><perform action="collect-name"/></goal>'
            '<preferred><proposition predicate="ready" value="yes"/></preferred><content/></plan>'
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_CONFLICTING_PREFERENCE")

    def test_rejects_invalid_boolean_metadata(self):
        self.given_plans(
            '<plan id="p" preferred="maybe"><goal><perform action="collect-name"/></goal><content/></plan>'
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_BOOLEAN")

    def test_rejects_blocking_and_an_accommodation_allowlist_together(self):
        self.given_plans(
            '<plan id="p"><goal><perform action="collect-name"/></goal>'
            '<accommodation><blocked/><from-plan ref="p"/></accommodation><content/></plan>'
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_CONFLICTING_ACCOMMODATION")

    def test_preserves_explicit_domain_and_ontology_names(self):
        self.given_source(
            '<domain version="2" id="reception" name="ReceptionDomain">'
            '<ontology name="ReceptionOntology"/></domain>'
        )

        self.when_the_v2_source_is_parsed()

        self.then_explicit_names_are_preserved()

    def then_explicit_names_are_preserved(self):
        assert self.result.diagnostics == ()
        assert self.result.domain.id == "reception"
        assert self.result.domain.name == "ReceptionDomain"
        assert self.result.domain.ontology_name == "ReceptionOntology"

    @pytest.mark.parametrize(
        "invocation", [
            '<invoke-service-action name="Missing"/>',
            '<invoke-service-query predicate="missing"/>',
        ]
    )
    def test_rejects_an_unknown_service_reference(self, invocation):
        self.given_plans(self.perform_plan("first", "collect-name", invocation))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_UNKNOWN_SERVICE_TARGET")

    @pytest.mark.parametrize(
        "kind,name,invocation", [
            ("action", "ConnectNumber", '<invoke-service-action name="ConnectNumber"/>'),
            ("query", "greenwich-mean-time", '<invoke-service-query predicate="greenwich-mean-time"/>'),
        ]
    )
    def test_accepts_explicitly_unbound_legacy_service_references(self, kind, name, invocation):
        self.given_a_plan_with_an_explicitly_unbound_service_reference(kind, name, invocation)

        self.when_the_v2_source_is_parsed()

        self.then_the_unbound_service_reference_is_retained_without_a_target()

    def given_a_plan_with_an_explicitly_unbound_service_reference(self, kind, name, invocation):
        declarations = f'<unbound-service-operation kind="{kind}" name="{name}"/>'
        self.given_plans(self.perform_plan("first", "call", invocation), declarations=declarations)

    def then_the_unbound_service_reference_is_retained_without_a_target(self):
        assert self.result.diagnostics == ()
        assert self.result.domain is not None
        unbound_operation, = self.result.domain.source.children_named("unbound-service-operation")
        assert unbound_operation.attributes["kind"] in {"action", "query"}

    @pytest.mark.parametrize(
        "target, code", [
            ("<target/>", "DDD2_MISSING_SERVICE_CONTRACT"),
            ("<target><frontend/></target>", "DDD2_INCOMPATIBLE_TARGET"),
        ]
    )
    def test_rejects_missing_or_incompatible_query_bindings(self, target, code):
        self.given_plans(
            declarations=(
                '<service-interface><query name="name"><parameters/>' + target + '</query></service-interface>'
            )
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with(code)

    @pytest.mark.parametrize(
        "source", [
            '<domain version="2" id="reception" typo="x"/>',
            '<domain version="2" id="reception"><plan id="p" reraise_on_resume="false">'
            '<goal><perform action="collect-name"/></goal><content/></plan></domain>',
        ]
    )
    def test_rejects_unknown_root_or_plan_metadata(self, source):
        self.given_source(source)

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_UNKNOWN_ATTRIBUTE")

    @pytest.mark.parametrize("value", ["true", "false", "maybe"])
    def test_rejects_the_removed_super_domain_flag(self, value):
        self.given_source(f'<domain version="2" id="reception" is-super-domain="{value}"/>')

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_REMOVED_METADATA")
        self.then_removal_diagnostic_identifies("is-super-domain", "Remove", line=1, column=1)

    def then_removal_diagnostic_identifies(self, name, migration_hint, *, line, column):
        diagnostic, = self.result.diagnostics
        assert name in diagnostic.message
        assert migration_hint in diagnostic.message
        assert (diagnostic.location.line, diagnostic.location.column) == (line, column)

    def test_accepts_a_plan_level_superaction_relationship(self):
        self.given_plans(
            '<plan id="p"><goal><perform action="collect-name"/></goal><content/>\n'
            '  <superaction action="open-door"/>\n</plan>'
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_accepted()

    @pytest.mark.parametrize(
        "plan", [
            '<plan id="p"><goal><resolve predicate="name"/></goal><content/><on-completion/></plan>',
            '<plan id="p" restart-on-completion="true"><goal><perform action="collect-name"/></goal>'
            '<content/><on-completion/></plan>',
        ]
    )
    def test_preserves_completion_hook_goal_restrictions(self, plan):
        self.given_plans(plan)

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_LIFECYCLE")

    def test_source_columns_count_unicode_characters(self):
        self.given_a_plan_after_unicode_metadata()

        self.when_the_v2_source_is_parsed()

        self.then_the_unicode_source_column_is_preserved()

    def given_a_plan_after_unicode_metadata(self):
        self.source = (
            '<domain version="2" id="reception" name="Mårran">' + self.perform_plan("p", "collect-name") + '</domain>'
        )
        self.expected_column = self.source.index("<plan") + 1

    def then_the_unicode_source_column_is_preserved(self):
        assert self.result.diagnostics == ()
        plan, = self.result.domain.plans
        assert plan.location.line == 1
        assert plan.location.column == self.expected_column

    def test_preserves_an_explicit_query_contract_without_executing_it(self):
        self.given_plans(
            self.perform_plan("p", "collect-name", '<invoke-service-query predicate="visitor-name"/>'),
            declarations=(
                '<service-interface><query name="visitor-name"><parameters>'
                '<parameter predicate="badge-id"/></parameters>'
                '<target><http endpoint="https://example.invalid/name"/></target>'
                '</query></service-interface>'
            ),
        )

        self.when_the_v2_source_is_parsed()

        self.then_the_service_contract_is_source_data()

    def then_the_service_contract_is_source_data(self):
        assert self.result.diagnostics == ()
        interface, = self.result.domain.source.children_named("service-interface")
        query, = interface.children_named("query")
        parameters, = query.children_named("parameters")
        assert parameters.children[0].attributes["predicate"] == "badge-id"
        target, = query.children_named("target")
        assert target.children[0].attributes["endpoint"] == "https://example.invalid/name"

    def test_invalid_resolve_target_does_not_cascade_to_unknown_goal(self):
        self.given_plans(self.perform_plan("p", "collect-name", "<jumpto><resolve/></jumpto>"))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_QUESTION")

    @pytest.mark.parametrize("target", ['plan=""', 'action=""'])
    def test_rejects_an_empty_transition_target(self, target):
        self.given_plans(self.perform_plan("p", "collect-name", f"<jumpto {target}/>"))

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_TARGET")

    def test_invalid_questions_do_not_create_duplicate_configuration_errors(self):
        self.given_plans(declarations="<question/>\n<question/>")

        self.when_the_v2_source_is_parsed()

        self.then_only_the_two_invalid_questions_are_reported()

    def then_only_the_two_invalid_questions_are_reported(self):
        assert self.result.domain is None
        assert [diagnostic.code
                for diagnostic in self.result.diagnostics] == ["DDD2_INVALID_QUESTION", "DDD2_INVALID_QUESTION"]

    @pytest.mark.parametrize(
        "operation", [
            '<query><parameters/><target><http endpoint="https://example.invalid/q"/></target></query>',
            '<query name="q"><parameters><parameter/></parameters>'
            '<target><http endpoint="https://example.invalid/q"/></target></query>',
        ]
    )
    def test_requires_named_service_operations_and_parameter_predicates(self, operation):
        self.given_plans(declarations=f"<service-interface>{operation}</service-interface>")

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_MISSING_SERVICE_CONTRACT")

    def test_rejects_duplicate_service_operation_names(self):
        self.given_plans(
            declarations=(
                '<service-interface><query name="q"><parameters/>'
                '<target><http endpoint="https://example.invalid/q"/></target></query>'
                '<query name="q"><parameters/>'
                '<target><http endpoint="https://example.invalid/other"/></target></query></service-interface>'
            )
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_DUPLICATE_SERVICE")

    def test_replacement_cleanup_cannot_redirect_the_goal_transition(self):
        self.given_plans(
            '<plan id="first"><goal><perform action="collect-name"/></goal>'
            '<content><replace-goal plan="second"/></content>'
            '<on-downdate><jumpto plan="second"/></on-downdate></plan>',
            self.perform_plan("second", "review-name"),
        )

        self.when_the_v2_source_is_parsed()

        self.then_source_is_rejected_with("DDD2_INVALID_LIFECYCLE")

    def test_reads_a_v2_xml_file_with_plans_questions_and_service_contracts(self, monkeypatch):
        self.given_the_visitor_reception_xml_file()
        self.given_http_requests_are_forbidden(monkeypatch)

        self.when_the_v2_xml_file_is_read_and_parsed()

        self.then_the_reception_file_plans_are_preserved()
        self.then_the_file_question_configuration_is_preserved()
        self.then_the_file_service_contracts_are_preserved()
        self.then_the_file_forward_reference_is_linked()
        self.then_locations_identify_the_actual_xml_file()

    def given_the_visitor_reception_xml_file(self):
        self.fixture_path = FIXTURE_DIRECTORY / "visitor_reception.xml"

    def given_http_requests_are_forbidden(self, monkeypatch):
        monkeypatch.setattr("requests.sessions.Session.request", self.reject_http_request)

    @staticmethod
    def reject_http_request(*_args, **_kwargs):
        raise AssertionError("Source parsing must not execute HTTP requests")

    def when_the_v2_xml_file_is_read_and_parsed(self):
        self.fixture_source = self.fixture_path.read_text(encoding="utf-8")
        self.result = DDDXMLV2Frontend().parse(self.fixture_source, source_path=str(self.fixture_path))

    def then_the_reception_file_plans_are_preserved(self):
        assert self.result.diagnostics == ()
        domain = self.result.domain
        assert domain.id == "visitor-reception"
        assert tuple(plan.id
                     for plan in domain.plans) == ("open-door", "collect-name-by-asking", "collect-name-using-badge")
        assert domain.goal_candidates[("perform", "collect-visitor-name")
                                      ] == ("collect-name-by-asking", "collect-name-using-badge")

    def then_the_file_question_configuration_is_preserved(self):
        question, = self.result.domain.questions
        assert question.attributes["predicate"] == "visitor-name"
        assert question.attributes["sort"] == "person_name"

    def then_the_file_service_contracts_are_preserved(self):
        interface, = self.result.domain.source.children_named("service-interface")
        assert tuple((operation.name, operation.attributes["name"])
                     for operation in interface.children) == (("query", "visitor-name"), ("action", "OpenDoor"))

    def then_the_file_forward_reference_is_linked(self):
        reference, = [item for item in self.result.domain.plan_references if item.operation == "jumpto"]
        assert reference.owner_plan_id == "open-door"
        assert reference.referenced_plan_id == "collect-name-by-asking"

    def then_locations_identify_the_actual_xml_file(self):
        domain = self.result.domain
        assert domain.source.location.source_path == str(self.fixture_path)
        assert domain.source.location.line == 2
        lines = self.fixture_source.splitlines()
        for plan in domain.plans:
            assert plan.location.source_path == str(self.fixture_path)
            assert lines[plan.location.line - 1].lstrip().startswith(f'<plan id="{plan.id}"')

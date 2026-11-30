import pytest

from tala.ddd.ddd_xml_compiler import DDDXMLCompiler
from tala.model.accommodation_policy import AccommodationPolicy
from tala.model.domain import Domain
from tala.model.goal import PerformGoal
from tala.model.ontology import Ontology
from tala.model.plan import Plan
from tala.utils.json_api import IncludedObject


class TestDomainAccommodationFeedback:
    @pytest.mark.parametrize(
        "v1_flag,policy_feedback,expected", [
            (False, None, True),
            (True, None, False),
            (False, False, False),
            (True, True, True),
        ]
    )
    def test_one_effective_feedback_setting_survives_serialization(self, v1_flag, policy_feedback, expected):
        self.given_a_plan_with_feedback_settings(v1_flag, policy_feedback)

        self.when_the_domain_is_restored()
        self.when_the_effective_feedback_setting_is_read()

        self.then_the_policy_or_v1_setting_supplies_the_feedback_decision(expected)

    def given_a_plan_with_feedback_settings(self, v1_flag, policy_feedback):
        xml = '<ontology name="ReceptionOntology"><action name="collect_name"/></ontology>'
        self.ontology = Ontology(**DDDXMLCompiler().compile_ontology(xml))
        self.goal = PerformGoal(self.ontology.create_action("collect_name"))
        definition = {"goal": self.goal, "plan": Plan(), "accommodate_without_feedback": v1_flag}
        if policy_feedback is not None:
            definition["plan_id"] = "collect-name"
            definition["accommodation_policy"] = AccommodationPolicy(feedback=policy_feedback)
        self.domain = Domain("reception", "ReceptionDomain", self.ontology, [definition])

    def when_the_domain_is_restored(self):
        resource = self.domain.as_json_api_dict()
        self.restored = Domain.create_from_json_api_data(
            resource["data"], IncludedObject(resource["included"]), self.ontology
        )

    def when_the_effective_feedback_setting_is_read(self):
        self.enabled = self.restored.accommodation_feedback_enabled(self.goal)

    def then_the_policy_or_v1_setting_supplies_the_feedback_decision(self, expected):
        assert self.enabled is expected

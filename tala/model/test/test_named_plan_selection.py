from tala.model.action import Action
from tala.model.domain import Domain
from tala.model.goal import Goal, PerformGoal
from tala.model.ontology import Ontology
from tala.model.plan import InvalidPlansException, Plan
from tala.model.plan_item import Log
from tala.utils.json_api import IncludedObject


class TestNamedPlanSelection:
    def test_selects_the_first_preferred_named_plan_for_a_goal(self):
        self.given_two_named_plans_for_one_goal()

        self.when_a_plan_is_selected()

        self.then_the_preferred_plan_is_selected_and_loadable()

    def given_two_named_plans_for_one_goal(self):
        self.ontology = Ontology("visitor", [], [], {}, {"top", "up", "collect-name"})
        self.goal = PerformGoal(Action("collect-name", "visitor"))
        self.domain = Domain(
            "visitor", "visitor", self.ontology, [
                {
                    "plan_id": "ask-name",
                    "goal": self.goal,
                    "plan": Plan([Log("ask name")])
                },
                {
                    "plan_id": "use-badge",
                    "goal": self.goal,
                    "plan": Plan([Log("use badge")]),
                    "preferred": True
                },
            ]
        )

    def when_a_plan_is_selected(self):
        self.selected_plan_id = self.domain.select_plan_id(self.goal, facts=())

    def then_the_preferred_plan_is_selected_and_loadable(self):
        assert self.selected_plan_id == "use-badge"
        assert self.domain.get_plan(self.goal, self.selected_plan_id) == Plan([Log("use badge")])

    def test_keeps_named_candidates_in_domain_json_api_roundtrip(self):
        self.given_two_named_plans_for_one_goal()

        self.when_the_domain_is_restored_from_json_api()

        self.then_both_named_plans_are_selectable()

    def when_the_domain_is_restored_from_json_api(self):
        self.serialized = self.domain.as_json_api_dict()
        self.restored = Domain.create_from_json_api_data(
            self.serialized["data"], IncludedObject(self.serialized["included"]), self.ontology
        )

    def then_both_named_plans_are_selectable(self):
        assert self.restored.select_plan_id(self.goal, facts=()) == "use-badge"
        assert self.domain.all_goals_in_defined_order == [self.goal]
        assert self.restored.get_plan(self.goal, "ask-name") == Plan([Log("ask name")])
        assert self.restored.get_plan(self.goal, "use-badge") == Plan([Log("use badge")])
        assert self.restored.get_goal_for_plan_id("ask-name").selected_plan_id == "ask-name"
        assert self.restored.get_goal_for_plan_id("ask-name") == self.goal

    def test_roundtrips_a_named_plan_and_a_legacy_plan_with_overlapping_id_parts(self):
        self.given_a_named_plan_and_a_legacy_goal_with_colon_in_its_action()

        self.when_the_domain_is_restored_from_json_api()

        self.then_both_plan_bodies_survive_and_the_legacy_resource_id_is_unchanged()

    def given_a_named_plan_and_a_legacy_goal_with_colon_in_its_action(self):
        self.ontology = Ontology("visitor", [], [], {}, {"collect", "collect:ask"})
        self.named_goal = PerformGoal(self.ontology.create_action("collect"))
        self.legacy_goal = PerformGoal(self.ontology.create_action("collect:ask"))
        self.domain = Domain(
            "visitor", "visitor", self.ontology, [
                {
                    "goal": self.named_goal,
                    "plan_id": "ask",
                    "plan": Plan([Log("named plan")])
                },
                {
                    "goal": self.legacy_goal,
                    "plan": Plan([Log("legacy plan")])
                },
            ]
        )

    def then_both_plan_bodies_survive_and_the_legacy_resource_id_is_unchanged(self):
        assert self.restored.get_plan(self.named_goal, "ask") == Plan([Log("named plan")])
        assert self.restored.get_plan(self.legacy_goal) == Plan([Log("legacy plan")])
        named, legacy, *_ = self.serialized["data"]["relationships"]["plans"]["data"]
        assert legacy["id"] == "visitor:PERFORM_GOAL:collect:ask"
        assert named["id"] != legacy["id"]

    def test_roundtrips_the_selected_plan_id_on_an_active_goal(self):
        self.given_a_goal_with_a_selected_plan()

        self.when_the_goal_is_restored_from_json_api()

        self.then_the_selected_plan_id_is_preserved_without_changing_goal_identity()

    def given_a_goal_with_a_selected_plan(self):
        self.goal = PerformGoal(Action("collect-name", "visitor"), selected_plan_id="ask-name")

    def when_the_goal_is_restored_from_json_api(self):
        serialized = self.goal.as_json_api_dict()
        self.restored = Goal.create_from_json_api_data(serialized["data"], IncludedObject(serialized["included"]))

    def then_the_selected_plan_id_is_preserved_without_changing_goal_identity(self):
        assert self.restored.selected_plan_id == "ask-name"
        assert self.restored == PerformGoal(Action("collect-name", "visitor"))
        assert self.restored.as_dict()["selected_plan_id"] == "ask-name"

    def test_gives_selected_same_goal_plans_distinct_json_api_resource_ids(self):
        self.given_two_goal_activations_with_different_selected_plans()

        self.when_both_goal_activations_are_serialized()

        self.then_json_api_ids_distinguish_the_selected_plans()

    def given_two_goal_activations_with_different_selected_plans(self):
        action = Action("collect-name", "visitor")
        self.source_goal = PerformGoal(action, selected_plan_id="ask-name")
        self.target_goal = PerformGoal(action, selected_plan_id="use-badge")
        self.other_ontology_goal = PerformGoal(Action("collect-name", "other"), selected_plan_id="ask-name")
        self.legacy_goal = PerformGoal(Action("collect-name:ask-name", "visitor"))

    def when_both_goal_activations_are_serialized(self):
        self.source_data = self.source_goal.as_json_api_dict()["data"]
        self.target_data = self.target_goal.as_json_api_dict()["data"]
        self.other_ontology_data = self.other_ontology_goal.as_json_api_dict()["data"]
        self.legacy_data = self.legacy_goal.as_json_api_dict()["data"]

    def then_json_api_ids_distinguish_the_selected_plans(self):
        assert self.source_data["id"] != self.target_data["id"]
        assert self.source_data["id"] != self.other_ontology_data["id"]
        assert self.source_data["id"] != self.legacy_data["id"]
        assert self.source_data["attributes"]["selected_plan_id"] == "ask-name"
        assert self.target_data["attributes"]["selected_plan_id"] == "use-badge"

    def test_omits_runtime_plan_selection_from_legacy_goal_serialization(self):
        self.given_a_legacy_goal()

        self.when_the_legacy_goal_is_serialized()

        self.then_no_plan_id_is_added_to_the_legacy_goal_data()

    def given_a_legacy_goal(self):
        self.goal = PerformGoal(Action("collect-name", "visitor"))

    def when_the_legacy_goal_is_serialized(self):
        self.serialized_goal = self.goal.as_dict()
        self.legacy_resource = self.goal.as_json_api_dict()["data"]

    def then_no_plan_id_is_added_to_the_legacy_goal_data(self):
        assert "selected_plan_id" not in self.serialized_goal
        assert "_selected_plan_id" not in self.serialized_goal
        assert "selected_plan_id" not in self.legacy_resource["attributes"]
        assert self.legacy_resource["id"] == "PERFORM_GOAL.SYS:collect-name"

    def test_falls_back_to_the_first_named_plan_when_none_is_preferred(self):
        self.given_two_named_plans_without_preference()

        self.when_a_plan_is_selected()

        self.then_the_first_named_plan_is_selected()

    def given_two_named_plans_without_preference(self):
        self.ontology = Ontology("visitor", [], [], {}, {"top", "up", "collect-name"})
        self.goal = PerformGoal(Action("collect-name", "visitor"))
        self.domain = Domain(
            "visitor", "visitor", self.ontology, [
                {
                    "plan_id": "ask-name",
                    "goal": self.goal,
                    "plan": Plan([Log("ask name")])
                },
                {
                    "plan_id": "use-badge",
                    "goal": self.goal,
                    "plan": Plan([Log("use badge")])
                },
            ]
        )

    def then_the_first_named_plan_is_selected(self):
        assert self.selected_plan_id == "ask-name"

    def test_keeps_v1_rejection_for_unnamed_duplicate_goal_plans(self):
        self.given_two_legacy_plans_for_one_goal()

        self.when_legacy_domain_is_constructed()

        self.then_duplicate_v1_goal_plans_are_rejected()

    def given_two_legacy_plans_for_one_goal(self):
        self.ontology = Ontology("visitor", [], [], {}, {"top", "up", "collect-name"})
        self.goal = PerformGoal(Action("collect-name", "visitor"))
        self.plans = [
            {
                "goal": self.goal,
                "plan": Plan([Log("first")])
            },
            {
                "goal": self.goal,
                "plan": Plan([Log("second")])
            },
        ]

    def when_legacy_domain_is_constructed(self):
        self.domain = None
        try:
            Domain("visitor", "visitor", self.ontology, self.plans)
        except InvalidPlansException as error:
            self.error = error

    def then_duplicate_v1_goal_plans_are_rejected(self):
        assert self.domain is None
        assert self.error.args[0].startswith("multiple plans for goal")

    def test_legacy_plan_decoding_preserves_the_existing_return_shape(self):
        self.given_a_legacy_domain_plan()

        self.when_the_legacy_domain_plan_is_decoded()

        self.then_the_existing_plan_decoder_shape_is_preserved()

    def given_a_legacy_domain_plan(self):
        self.given_a_legacy_goal()
        self.plan = Plan([Log("ask name")])
        self.document = self.plan.as_json_api_dict(
            self.goal, postplan=[], downdate_conditions=[], superactions=[], max_answers=0
        )

    def when_the_legacy_domain_plan_is_decoded(self):
        self.decoded = Plan.create_from_json_api_data(self.document["data"], IncludedObject(self.document["included"]))

    def then_the_existing_plan_decoder_shape_is_preserved(self):
        assert len(self.decoded) == 12
        assert self.decoded[:2] == (self.goal, self.plan)

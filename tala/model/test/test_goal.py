from tala.model.goal import Goal, ResolveGoal, PerformGoal
from tala.model import speaker
from tala.testing.lib_test_case import LibTestCase
from tala.utils.json_api import IncludedObject


class GoalTests(LibTestCase):
    def setUp(self):
        self.setUpLibTestCase()

    def test_equality(self):
        goal = Goal("type 1", speaker.SYS)
        identical_goal = Goal("type 1", speaker.SYS)
        self.assert_eq_returns_true_and_ne_returns_false_symmetrically(identical_goal, goal)

    def test_is_goal_false_by_default(self):
        non_goal_object = self.top_action
        self.assertFalse(non_goal_object.is_goal())


class ResolveGoalTest(LibTestCase):
    def test_equality(self):
        goal = ResolveGoal(self.price_question, speaker.SYS)
        identical_goal = ResolveGoal(self.price_question, speaker.SYS)
        self.assert_eq_returns_true_and_ne_returns_false_symmetrically(identical_goal, goal)

    def test_inequality_due_to_question(self):
        goal1 = ResolveGoal(self.dest_city_question, speaker.SYS)
        goal2 = ResolveGoal(self.price_question, speaker.SYS)
        self.assert_eq_returns_false_and_ne_returns_true_symmetrically(goal1, goal2)

    def test_inequality_due_to_target(self):
        goal1 = ResolveGoal(self.dest_city_question, speaker.USR)
        goal2 = ResolveGoal(self.dest_city_question, speaker.SYS)
        self.assert_eq_returns_false_and_ne_returns_true_symmetrically(goal1, goal2)

    def test_hashable(self):
        goal = ResolveGoal(self.price_question, speaker.SYS)
        {goal}  # noqa

    def test_is_goal(self):
        goal = ResolveGoal(self.price_question, speaker.SYS)
        self.assertTrue(goal.is_goal())

    def test_str_with_target_sys(self):
        goal = ResolveGoal(self.price_question, speaker.SYS)
        self.assertEqual("resolve(?X.price(X))", str(goal))

    def test_str_with_target_user(self):
        goal = ResolveGoal(self.price_question, speaker.USR)
        self.assertEqual("resolve_user(?X.price(X))", str(goal))

    def setUp(self):
        self.setUpLibTestCase()


class PerformGoalTest(LibTestCase):
    def test_perform_goal_roundtrips_without_a_target(self):
        self.given_a_perform_goal_with_a_selected_plan()
        self.when_the_goal_is_serialized_and_restored()
        self.then_the_action_and_selected_plan_are_preserved_without_a_target()

    def given_a_perform_goal_with_a_selected_plan(self):
        self.goal = PerformGoal(self.buy_action, selected_plan_id="example-plan")

    def when_the_goal_is_serialized_and_restored(self):
        serialized = self.goal.as_json_api_dict()
        self.goal_resource = serialized["data"]
        self.restored_goal = Goal.create_from_json_api_data(self.goal_resource, IncludedObject(serialized["included"]))

    def then_the_action_and_selected_plan_are_preserved_without_a_target(self):
        assert "target" not in self.goal_resource["attributes"]
        assert "_target" not in self.goal.as_dict()
        assert self.restored_goal == self.goal
        assert hash(self.restored_goal) == hash(self.goal)
        assert self.restored_goal.selected_plan_id == "example-plan"

    def test_equality(self):
        goal = PerformGoal(self.top_action)
        identical_goal = PerformGoal(self.top_action)
        self.assert_eq_returns_true_and_ne_returns_false_symmetrically(identical_goal, goal)

    def test_inequality_due_to_action(self):
        goal1 = PerformGoal(self.buy_action)
        goal2 = PerformGoal(self.top_action)
        self.assert_eq_returns_false_and_ne_returns_true_symmetrically(goal1, goal2)

    def test_hashable(self):
        goal = PerformGoal(self.top_action)
        {goal}

    def test_is_goal(self):
        goal = PerformGoal(self.top_action)
        self.assertTrue(goal.is_goal())

    def setUp(self):
        self.setUpLibTestCase()

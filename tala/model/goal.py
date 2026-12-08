import json

from tala.model.move_base import Ask, Request
from tala.model.question import Question
from tala.model.action import Action
from tala.model import speaker
from tala.model.semantic_object import SemanticObject, SemanticObjectWithContent
from tala.utils.as_semantic_expression import AsSemanticExpressionMixin

PERFORM = "PERFORM_GOAL"
RESOLVE = "RESOLVE_GOAL"
_NO_TARGET = object()


class Goal(SemanticObject, AsSemanticExpressionMixin):
    @classmethod
    def create_from_json_api_data(cls, data, included):
        content = included.get_object_from_relationship(data["relationships"]["content"]["data"])
        type_ = data["attributes"]["type_"]
        selected_plan_id = data["attributes"].get("selected_plan_id")

        if type_.endswith(RESOLVE):
            question = Question.create_from_json_api_data(content, included)
            return Resolve(question, data["attributes"]["target"], selected_plan_id)
        if type_.endswith(PERFORM):
            action = Action.create_from_json_api_data(content, included)
            return Perform(action, selected_plan_id=selected_plan_id)
        raise Exception(f"Unsupported goal: '{type_}'")

    def __init__(self, goal_type, target=_NO_TARGET, selected_plan_id=None):
        self._goal_type = goal_type
        if target is not _NO_TARGET:
            self._target = target
        self._selected_plan_id = selected_plan_id

    def is_goal(self):
        return True

    def is_perform_goal(self):
        return False

    def is_resolve_goal(self):
        return False

    def is_top_goal(self):
        return False

    @property
    def type_(self):
        return self._goal_type

    @property
    def target(self):
        return self._target

    @property
    def selected_plan_id(self):
        return self._selected_plan_id

    @selected_plan_id.setter
    def selected_plan_id(self, value):
        self._selected_plan_id = value

    def as_dict(self):
        attributes = super().as_dict()
        attributes.pop("_selected_plan_id")
        if self.selected_plan_id is not None:
            attributes["selected_plan_id"] = self.selected_plan_id
        return attributes

    def __eq__(self, other):
        try:
            return other._goal_kind_key() == self._goal_kind_key() and not other.has_semantic_content()
        except AttributeError:
            return False

    def __hash__(self):
        return hash(self._goal_kind_key())

    def __repr__(self):
        return "%s(%s)" % (Goal.__name__, ", ".join(map(str, self._goal_kind_key())))

    def __str__(self):
        return repr(self)

    @staticmethod
    def goal_target_filter(target_speaker):
        def matches(goal):
            try:
                return goal.target == target_speaker
            except AttributeError:
                return False

        return matches

    def _goal_kind_key(self):
        try:
            return self.type_, self.target
        except AttributeError:
            return (self.type_,)


class GoalWithSemanticContent(Goal, SemanticObjectWithContent):
    def __init__(self, goal_type, content, *, target=_NO_TARGET, selected_plan_id=None):
        Goal.__init__(self, goal_type, target, selected_plan_id)
        SemanticObjectWithContent.__init__(self, content)

    @property
    def content(self):
        return self._content

    def is_goal_with_semantic_content(self):
        return True

    def __hash__(self):
        key = (self._goal_kind_key(), self._content)
        try:
            return hash((*key, self.ontology_name))
        except NotImplementedError:
            return hash(key)

    def __repr__(self):
        values = (*self._goal_kind_key(), self._content)
        try:
            values = (self.ontology_name, *values)
        except NotImplementedError:
            pass
        return "%s(%s)" % (GoalWithSemanticContent.__name__, ", ".join(map(str, values)))

    def __eq__(self, other):
        def ontologies_match():
            if self.is_ontology_specific():
                return other.is_ontology_specific() and other.ontology_name == self.ontology_name
            return not other.is_ontology_specific()

        try:
            return other.is_goal() \
                and other.has_semantic_content() \
                and other.content == self.content \
                and other._goal_kind_key() == self._goal_kind_key() \
                and ontologies_match()
        except AttributeError:
            pass
        except NotImplementedError:
            pass
        return False

    def as_move(self):
        raise NotImplementedError()

    @property
    def json_api_id(self):
        goal_kind = ".".join(map(str, self._goal_kind_key()))
        identifier = f"{goal_kind}:{self.content}"
        if self.selected_plan_id is not None:
            ontology = self.ontology_name if self.is_ontology_specific() else None
            return "selected-plan:" + json.dumps((identifier, ontology, self.selected_plan_id), separators=(",", ":"))
        return identifier

    @property
    def json_api_attributes(self):
        attributes = ["type_"]
        if self.is_resolve_goal():
            attributes.append("target")
        if self.selected_plan_id is not None:
            attributes.append("selected_plan_id")
        return attributes

    @property
    def json_api_relationships(self):
        return ["content"]


class Perform(GoalWithSemanticContent):
    def __init__(self, action, *, selected_plan_id=None):
        assert action.is_action()
        super().__init__(PERFORM, action, selected_plan_id=selected_plan_id)

    def is_perform_goal(self):
        return True

    @property
    def action(self):
        return self.content

    def __str__(self):
        return f"perform({self.action.name})"

    def as_move(self):
        return Request(self.content)

    def is_top_goal(self):
        return self.action.is_top_action()


class PerformGoal(Perform):
    pass


class Resolve(GoalWithSemanticContent):
    def __init__(self, question, target, selected_plan_id=None):
        assert question.is_question()
        super().__init__(RESOLVE, question, target=target, selected_plan_id=selected_plan_id)

    def is_resolve_goal(self):
        return True

    @property
    def question(self):
        return self.content

    @property
    def issue(self):
        return self.content

    def __str__(self):
        result = ""
        if self._target == speaker.USR:
            result += "resolve_user"
        else:
            result += "resolve"
        result += "(%s" % self.question
        result += ")"
        return result

    def as_move(self):
        return Ask(self.content)


class ResolveGoal(Resolve):
    pass

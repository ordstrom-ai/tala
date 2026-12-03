import copy
import uuid

import tala
from tala.model.error import OntologyError
from tala.model.move_base import Answer
from tala.model.polarity import Polarity
from tala.model.predicate import Predicate
from tala.model.individual import Individual
from tala.model.semantic_object import SemanticObject, OntologySpecificSemanticObject, SemanticObjectWithContent
from tala.utils.as_semantic_expression import AsSemanticExpressionMixin
from tala.utils.unicodify import unicodify
from tala.utils import json_api
from tala.utils.json_api import JSONAPIObject


class PropositionsFromDifferentOntologiesException(Exception):
    pass


class UnexpectedGoalException(Exception):
    pass


class MissingIndividualException(Exception):
    pass


class Proposition(SemanticObject, AsSemanticExpressionMixin):
    UNDERSTANDING = "UNDERSTANDING"
    GOAL = "GOAL"
    PREDICATE = "PREDICATE"
    PRECONFIRMATION = "PRECONFIRMATION"
    PREREPORT = "PREREPORT"
    MUTE = "MUTE"
    UNMUTE = "UNMUTE"
    QUIT = "QUIT"
    PREDICTED = "PREDICTED"
    REJECTED = "REJECTED"
    RESOLVEDNESS = "RESOLVEDNESS"
    SERVICE_RESULT = "SERVICE_RESULT"
    SERVICE_ACTION_STARTED = "SERVICE_ACTION_STARTED"
    SERVICE_ACTION_TERMINATED = "SERVICE_ACTION_TERMINATED"
    PROPOSITION_SET = "PROPOSITION_SET"
    SEARCH_CONSTRAINT = "SEARCH_CONSTRAINT"
    KNOWLEDGE_PRECONDITION = "KNOWLEDGE_PRECONDITION"
    ACTION_STATUS = "ACTION_STATUS"
    QUESTION_STATUS = "QUESTION_STATUS"
    IMPLICATION = "IMPLICATION"
    NUMBER_OF_ALTERNATIVES = "NUMBER_OF_ALTERNATIVES"

    TYPES = [
        UNDERSTANDING,
        GOAL,
        PREDICATE,
        PRECONFIRMATION,
        PREREPORT,
        MUTE,
        UNMUTE,
        QUIT,
        PREDICTED,
        REJECTED,
        RESOLVEDNESS,
        SERVICE_RESULT,
        SERVICE_ACTION_STARTED,
        SERVICE_ACTION_TERMINATED,
        PROPOSITION_SET,
        SEARCH_CONSTRAINT,
        KNOWLEDGE_PRECONDITION,
        ACTION_STATUS,
        QUESTION_STATUS,
        IMPLICATION,
        NUMBER_OF_ALTERNATIVES
    ]  # yapf: disable

    @classmethod
    def create_from_json_api_data(cls, proposition_data, included):
        class_name = proposition_data["type"].rsplit(".", 1)[-1]
        target_cls = globals().get(class_name)

        if target_cls is not None:
            if target_cls.create_from_json_api_data == cls.create_from_json_api_data:
                attributes = proposition_data.get("attributes", {})
                if issubclass(target_cls, ControlProposition):
                    return target_cls()
                if issubclass(target_cls, PropositionWithSemanticContent):
                    content_data = included.get_data_for_relationship("content", proposition_data)
                    if content_data is None:
                        content_data = included.get_data_for_relationship("prediction", proposition_data)
                    content = json_api.create_from_json_api_data(content_data, included)
                    polarity = attributes.get("polarity")
                    if issubclass(target_cls, UnderstandingProposition):
                        return target_cls(attributes.get("speaker"), content, polarity)
                    if issubclass(target_cls, ActionStatusProposition):
                        return target_cls(content, attributes.get("status"))
                    if issubclass(target_cls, QuestionStatusProposition):
                        return target_cls(content, attributes.get("status"))
                    try:
                        return target_cls(content, polarity)
                    except TypeError:
                        return target_cls(content)
                return target_cls(attributes.get("type_"), attributes.get("polarity"))
            return target_cls.create_from_json_api_data(proposition_data, included)
        raise Exception(f"cannot instantiate object of class {class_name}")

    def __init__(self, type, polarity=None):
        SemanticObject.__init__(self)
        self._type = type
        if polarity is None:
            polarity = Polarity.POS
        self._polarity = polarity
        self._predicted = False
        self._confidence_estimates = None

    @property
    def json_api_id(self):
        return f"{self._type}:{self.polarity}"

    @property
    def json_api_attributes(self):
        return ["type_", "polarity"]

    @property
    def json_api_relationships(self):
        return []

    def __eq__(self, other):
        try:
            return other.is_proposition() and self.type_ == other.type_ and self.polarity == other.polarity
        except AttributeError:
            return False

    def __hash__(self):
        return hash((self.type_, self.polarity))

    @property
    def confidence_estimates(self):
        return self._confidence_estimates

    @confidence_estimates.setter
    def confidence_estimates(self, confidence):
        self._confidence_estimates = confidence

    @property
    def polarity_prefix(self):
        if self._polarity == Polarity.NEG:
            return "~"
        else:
            return ""

    @property
    def type_(self):
        return self._type

    def is_proposition(self):
        return True

    def is_understanding_proposition(self):
        return self._type == Proposition.UNDERSTANDING

    def is_predicate_proposition(self):
        return self._type == Proposition.PREDICATE

    def is_search_constraint_proposition(self):
        return self._type == Proposition.SEARCH_CONSTRAINT

    def is_preconfirmation_proposition(self):
        return self._type == Proposition.PRECONFIRMATION

    def is_prereport_proposition(self):
        return self._type == Proposition.PREREPORT

    def is_service_result_proposition(self):
        return self._type == Proposition.SERVICE_RESULT

    def is_mute_proposition(self):
        return self._type == Proposition.MUTE

    def is_unmute_proposition(self):
        return self._type == Proposition.UNMUTE

    def is_quit_proposition(self):
        return self._type == Proposition.QUIT

    def is_goal_proposition(self):
        return self._type == Proposition.GOAL

    def is_rejected_proposition(self):
        return self._type == Proposition.REJECTED

    def is_resolvedness_proposition(self):
        return self._type == Proposition.RESOLVEDNESS

    def is_service_action_started_proposition(self):
        return self._type == Proposition.SERVICE_ACTION_STARTED

    def is_service_action_terminated_proposition(self):
        return self._type == Proposition.SERVICE_ACTION_TERMINATED

    def is_predicted_proposition(self):
        return self._type == Proposition.PREDICTED

    def is_knowledge_precondition_proposition(self):
        return self._type == Proposition.KNOWLEDGE_PRECONDITION

    def is_implication_proposition(self):
        return self._type == Proposition.IMPLICATION

    def is_number_of_alternatives_proposition(self):
        return self._type == Proposition.NUMBER_OF_ALTERNATIVES

    @property
    def polarity(self):
        return self._polarity

    def is_positive(self):
        return self.polarity == Polarity.POS

    def is_predicted(self):
        return self._predicted

    def negate(self):
        proposition_copy = copy.copy(self)
        if proposition_copy.is_positive():
            proposition_copy._polarity = Polarity.NEG
        else:
            proposition_copy._polarity = Polarity.POS
        return proposition_copy

    def is_incompatible_with(self, other):
        return False

    def is_true_given_proposition_set(self, facts):
        return self in facts

    def __repr__(self):
        return "%s%s" % (Proposition.__name__, (self._type, self._polarity))


class PropositionWithSemanticContent(Proposition, SemanticObjectWithContent):
    def __init__(self, type_, content, polarity=None):
        Proposition.__init__(self, type_, polarity)
        SemanticObjectWithContent.__init__(self, content)
        self._content = content

    @property
    def json_api_id(self):
        return f"{self._type}:{self.polarity}"

    @property
    def json_api_attributes(self):
        return ["type_", "polarity"]

    @property
    def json_api_relationships(self):
        return ["content"]

    @property
    def content(self):
        return self._content

    def __eq__(self, other):
        try:
            return other.is_proposition() and \
                other.has_semantic_content() and \
                self.content == other.content and \
                self.type_ == other.type_ \
                and self.polarity == other.polarity
        except AttributeError:
            return False

    def __repr__(self):
        return "%s%s" % (PropositionWithSemanticContent.__name__, (self._type, self.content, self._polarity))


class ControlProposition(Proposition):
    def __init__(self, type, polarity=None):
        Proposition.__init__(self, type, polarity)

    def __ne__(self, other):
        return not self == other

    def __str__(self):
        return self._type

    def __hash__(self):
        return self._type.__hash__()


class MuteProposition(ControlProposition):
    def __init__(self=None):
        Proposition.__init__(self, Proposition.MUTE)


class UnmuteProposition(ControlProposition):
    def __init__(self=None):
        Proposition.__init__(self, Proposition.UNMUTE)


class QuitProposition(ControlProposition):
    def __init__(self=None):
        Proposition.__init__(self, Proposition.QUIT)


class PredicateProposition(PropositionWithSemanticContent):
    @classmethod
    def create_from_json_api_data(cls, proposition_data, included):
        predicate_entry = included.get_object_from_relationship(proposition_data["relationships"]["predicate"]["data"])
        predicate = Predicate.create_from_json_api_data(predicate_entry, included)
        try:
            individual_entry = included.get_object_from_relationship(
                proposition_data["relationships"]["individual"]["data"]
            )
            individual = Individual.create_from_json_api_data(individual_entry, included)
        except KeyError:
            individual = None

        polarity = proposition_data["attributes"]["polarity"]
        predicted = proposition_data["attributes"]["_predicted"]
        return cls(predicate, individual, polarity, predicted)

    def __init__(self, predicate, individual=None, polarity=None, predicted=False):
        if polarity is None:
            polarity = Polarity.POS
        PropositionWithSemanticContent.__init__(self, Proposition.PREDICATE, predicate, polarity=polarity)
        self.predicate = predicate
        self.individual = individual
        self._predicted = predicted
        if individual is not None and individual.sort != predicate.sort:
            raise OntologyError(("Sortal mismatch between predicate %s " + "(sort %s) and individual %s (sort %s)") %
                                (predicate, predicate.sort, individual, individual.sort))

    def as_move(self):
        if self.individual is None:
            raise MissingIndividualException(f"Expected an individual but got none for {self!r}")
        return Answer(self)

    def is_incompatible_with(self, other):
        if self.negate() == other:
            return True

        if self._proposes_other_individual_of_same_predicate(other) and not self.predicate.allows_multiple_instances():
            return True

        if self._is_feature_of_the_following_negative_proposition(other):
            return True

        if self._polarity == Polarity.NEG and self._is_feature(other):
            return True

        return False

    def _proposes_other_individual_of_same_predicate(self, other):
        return other.is_predicate_proposition() \
            and self.predicate == other.predicate \
            and self.is_positive() \
            and other.is_positive() \
            and self.individual != other.individual

    def _is_feature_of_the_following_negative_proposition(self, other):
        return (
            other.is_predicate_proposition() and self.predicate.is_feature_of(other.predicate)
            and other.polarity == Polarity.NEG
        )

    def _is_feature(self, answer):
        return (answer.is_predicate_proposition() and answer.predicate.is_feature_of(self.predicate))

    def __eq__(self, other):
        try:
            return other is not None and other.is_proposition() and other.is_predicate_proposition(
            ) and self.predicate == other.predicate and self.individual == other.individual and self.polarity == other.polarity
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __str__(self):
        if self.individual is None:
            return f"{self.polarity_prefix}{self.predicate}"
        else:
            return f"{self.polarity_prefix}{self.predicate}({self.individual})"

    def __hash__(self):
        return hash((self.predicate, self.individual, self.polarity))

    def __repr__(self):
        return "%s%s" % (self.__class__.__name__, (self.predicate, self.individual, self._polarity, self._predicted))

    @property
    def json_api_id(self):
        try:
            return f"{self.ontology_name}:{self.predicate}:{self.individual}:{self.polarity}:{self._predicted}"
        except Exception:
            return self.name

    @property
    def json_api_attributes(self):
        return ["ontology_name", "polarity", "_predicted"]

    @property
    def json_api_relationships(self):
        if self.individual is None:
            return ["predicate"]
        return ["predicate", "individual"]


class GoalProposition(PropositionWithSemanticContent):
    @classmethod
    def create_from_json_api_data(cls, goal_prop_data, included):
        goal_entry = included.get_object_from_relationship(goal_prop_data["relationships"]["goal"]["data"])
        goal = tala.model.goal.Goal.create_from_json_api_data(goal_entry, included)
        polarity = goal_prop_data["attributes"]["polarity"]

        return cls(goal, polarity)

    def __init__(self, goal, polarity=None):
        PropositionWithSemanticContent.__init__(self, Proposition.GOAL, goal, polarity=polarity)
        self._goal = goal

    def as_move(self):
        if self._goal.is_goal_with_semantic_content():
            return self._goal.as_move()
        raise UnexpectedGoalException(f"Expected goal with semantic content, but got {self._goal!r}")

    @property
    def goal(self):
        return self._goal

    @property
    def json_api_id(self):
        return f"{self._type}:{self.polarity}:{self.goal}"

    @property
    def json_api_attributes(self):
        return ["polarity"]

    @property
    def json_api_relationships(self):
        return ["goal"]

    def __eq__(self, other):
        try:
            return other.is_proposition() and other.is_goal_proposition() and self._goal == other.goal \
                and self._polarity == other.polarity
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __str__(self):
        return "%sgoal(%s)" % (self.polarity_prefix, self._goal)

    def __hash__(self):
        return hash((self._goal, self._polarity))


class PreconfirmationProposition(Proposition, OntologySpecificSemanticObject):
    def __init__(self, ontology_name, service_action, arguments, polarity=None):
        self.service_action = service_action
        self._arguments = list(arguments)
        Proposition.__init__(self, Proposition.PRECONFIRMATION, polarity)
        OntologySpecificSemanticObject.__init__(self, ontology_name)

    @property
    def service_action(self):
        return self._service_action

    @service_action.setter
    def service_action(self, value):
        self._service_action = value

    @property
    def arguments(self):
        return list(self._arguments)

    @arguments.setter
    def arguments(self, value):
        self._arguments = list(value)

    @property
    def json_api_id(self):
        return f"{self.ontology_name}:{self.type_}:{self.service_action}:{self.polarity}:{self._arguments}"

    @property
    def json_api_attributes(self):
        return ["ontology_name", "type_", "service_action", "polarity"]

    @property
    def json_api_relationships(self):
        return ["arguments"]

    @classmethod
    def create_from_json_api_data(cls, data, included):
        arguments_data = included.get_data_for_relationship("arguments", data)
        arguments = json_api.create_from_json_api_data(arguments_data, included) or []
        attributes = data.get("attributes", {})
        return cls(
            attributes.get("ontology_name"),
            attributes.get("service_action"),
            arguments,
            attributes.get("polarity"),
        )

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_preconfirmation_proposition()
                and other.ontology_name == self.ontology_name and other.type_ == self.type_
                and other.service_action == self.service_action and other.polarity == self.polarity
                and other.arguments == self.arguments
            )
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __str__(self):
        return "%spreconfirmed(%s, %s)" % (self.polarity_prefix, str(self.service_action), unicodify(self._arguments))

    def __hash__(self):
        return hash((self.service_action, frozenset(self.arguments)))

    def as_dict(self):
        result = {
            "arguments": [proposition for proposition in self.arguments],
            "service_action": self.service_action,
            "polarity": self.polarity
        }
        ontology_specific_dict = OntologySpecificSemanticObject.as_dict(self)
        return ontology_specific_dict | result


class PrereportProposition(Proposition, OntologySpecificSemanticObject):
    def __init__(self, ontology_name, service_action, argument_list):
        self.service_action = service_action
        self.argument_set = frozenset(argument_list)
        Proposition.__init__(self, Proposition.PREREPORT)
        OntologySpecificSemanticObject.__init__(self, ontology_name)

    @property
    def service_action(self):
        return self._service_action

    @service_action.setter
    def service_action(self, value):
        self._service_action = value

    @property
    def argument_set(self):
        return self._argument_set

    @argument_set.setter
    def argument_set(self, value):
        self._argument_set = value

    @property
    def arguments(self):
        return list(self._argument_set)

    @property
    def json_api_id(self):
        return f"{self.ontology_name}:{self.type_}:{self.service_action}:{self.polarity}:{self.argument_set}"

    @property
    def json_api_attributes(self):
        return ["ontology_name", "type_", "service_action", "polarity"]

    @property
    def json_api_relationships(self):
        return ["arguments"]

    @classmethod
    def create_from_json_api_data(cls, data, included):
        arguments_data = included.get_data_for_relationship("arguments", data)
        arguments = json_api.create_from_json_api_data(arguments_data, included) or []
        attributes = data.get("attributes", {})
        return cls(attributes.get("ontology_name"), attributes.get("service_action"), arguments)

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_prereport_proposition()
                and other.ontology_name == self.ontology_name and other.service_action == self.service_action
                and other.polarity == self.polarity and other.argument_set == self.argument_set
            )
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __hash__(self):
        return hash((self.ontology_name, self.service_action, self.argument_set))

    def __str__(self):
        return "prereported(%s, %s)" % (str(self.service_action), str(self.arguments))

    def as_dict(self):
        result = {
            "argument_set": [proposition for proposition in self.argument_set],
        }
        return super().as_dict() | result


class ServiceActionTerminatedProposition(Proposition, OntologySpecificSemanticObject):
    def __init__(self, ontology_name, service_action, polarity=None):
        self.service_action = service_action
        Proposition.__init__(self, Proposition.SERVICE_ACTION_TERMINATED, polarity)
        OntologySpecificSemanticObject.__init__(self, ontology_name)

    @property
    def service_action(self):
        return self._service_action

    @service_action.setter
    def service_action(self, value):
        self._service_action = value

    @property
    def json_api_id(self):
        return f"{self.ontology_name}:{self.type_}:{self.service_action}:{self.polarity}"

    @property
    def json_api_attributes(self):
        return ["ontology_name", "type_", "service_action", "polarity"]

    def __str__(self):
        return "%sservice_action_terminated(%s)" % (self.polarity_prefix, str(self.service_action))

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_service_action_terminated_proposition()
                and other.ontology_name == self.ontology_name and other.service_action == self.service_action
                and other.polarity == self.polarity
            )
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __hash__(self):
        return hash(self.service_action)

    def __repr__(self):
        return "%s(%r, %r, %r)" % (self.__class__.__name__, self.ontology_name, self.service_action, self.polarity)

    @classmethod
    def create_from_json_api_data(cls, data, included):
        _ = included
        attributes = data.get("attributes", {})
        return cls(
            attributes.get("ontology_name"),
            attributes.get("service_action"),
            attributes.get("polarity"),
        )


class PredictedProposition(PropositionWithSemanticContent):
    def __init__(self, prediction, polarity=None):
        PropositionWithSemanticContent.__init__(self, Proposition.PREDICTED, prediction, polarity)

    def __str__(self):
        return "%spredicted(%s)" % (self.polarity_prefix, self.prediction)

    def __eq__(self, other):
        try:
            return other.is_proposition() \
                and other.is_predicted_proposition() \
                and other.prediction == self.prediction \
                and other.polarity == self.polarity
        except AttributeError:
            return False

    @property
    def prediction(self):
        return self.content

    @property
    def json_api_id(self):
        return f"{self.type_}:{self.polarity}:{self.prediction}"

    @property
    def json_api_attributes(self):
        return ["polarity"]

    @property
    def json_api_relationships(self):
        return ["prediction"]

    def __ne__(self, other):
        return not (self == other)

    def __hash__(self):
        return hash((self.type_, self.prediction))


class ServiceResultProposition(Proposition, OntologySpecificSemanticObject):
    STARTED = "STARTED"
    ENDED = "ENDED"

    def __init__(self, ontology_name, service_action, arguments, result, status=None):
        self.service_action = service_action
        self.arguments = arguments
        self.result = result
        self._manage_status(status)
        Proposition.__init__(self, Proposition.SERVICE_RESULT)
        OntologySpecificSemanticObject.__init__(self, ontology_name)

    @property
    def service_action(self):
        return self._service_action

    @service_action.setter
    def service_action(self, value):
        self._service_action = value

    @property
    def arguments(self):
        return self._arguments

    @arguments.setter
    def arguments(self, value):
        self._arguments = value

    @property
    def result(self):
        return self._result

    @result.setter
    def result(self, value):
        self._result = value

    @property
    def status(self):
        return self._status

    @status.setter
    def status(self, value):
        self._status = value

    @property
    def json_api_id(self):
        return f"{self.service_action}:{self.ontology_name}"

    @property
    def json_api_attributes(self):
        return ["service_action"]

    @property
    def json_api_relationships(self):
        return ["arguments", "result"]

    def as_json_api_dict(self):
        result_obj = JSONAPIObject(
            self.json_api_type,
            self.json_api_id,
            {"service_action": self.service_action, "ontology_name": self.ontology_name},
        )
        result_obj.add_relationship("arguments", json_api.list_as_json_api_entry(self.arguments))
        result_obj.add_relationship("result", json_api.as_json_api_entry(self.result))
        return result_obj.as_dict

    @classmethod
    def create_from_json_api_data(cls, data, included):
        arguments_data = included.get_data_for_relationship("arguments", data)
        result_data = included.get_data_for_relationship("result", data)
        arguments = json_api.create_from_json_api_data(arguments_data, included) or []
        result = json_api.create_from_json_api_data(result_data, included)
        attributes = data.get("attributes", {})
        service_action = attributes.get("service_action")
        return cls(attributes.get("ontology_name"), service_action, arguments, result)

    def _manage_status(self, status):
        if not status:
            self.status = ServiceResultProposition.ENDED
        else:
            self.status = status

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_service_result_proposition()
                and other.service_action == self.service_action and other.arguments == self.arguments
                and other.result == self.result
            )
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __str__(self):
        return "ServiceResultProposition(%s, %s, %s)" % (self.service_action, unicodify(self.arguments), self.result)

    def __hash__(self):
        return hash((self.service_action, self.result))

    def as_dict(self):
        result = {"result": self.result.as_json(), "ontology_name": self.ontology_name}
        return super().as_dict() | result


class ServiceActionStartedProposition(Proposition, OntologySpecificSemanticObject):
    def __init__(self, ontology_name, service_action, parameters=None):
        if parameters is None:
            parameters = []
        self.service_action = service_action
        self.parameters = parameters
        Proposition.__init__(self, Proposition.SERVICE_ACTION_STARTED)
        OntologySpecificSemanticObject.__init__(self, ontology_name)

    @property
    def service_action(self):
        return self._service_action

    @service_action.setter
    def service_action(self, value):
        self._service_action = value

    @property
    def parameters(self):
        return self._parameters

    @parameters.setter
    def parameters(self, value):
        self._parameters = value

    @property
    def json_api_id(self):
        return f"{self.service_action}:{self.ontology_name}"

    @property
    def json_api_attributes(self):
        return ["service_action", "ontology_name", "type_"]

    @property
    def json_api_relationships(self):
        return ["parameters"]

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_service_action_started_proposition()
                and other.ontology_name == self.ontology_name and other.service_action == self.service_action
                and other.polarity == self.polarity
            )
        except AttributeError:
            return False

    def __hash__(self):
        return hash((self.ontology_name, self.service_action, self.polarity))

    def __ne__(self, other):
        return not self.__eq__(other)

    def __str__(self):
        return "ServiceActionStartedProposition(%s, %s)" % (self.service_action, unicodify(self.parameters))

    def as_dict(self):
        result = {
            "service_action": self.service_action,
            "parameters": self.parameters,
            "ontology_name": self.ontology_name
        }
        return super().as_dict() | result

    @classmethod
    def create_from_json_api_data(cls, data, included):
        parameters_data = included.get_data_for_relationship("parameters", data)
        parameters = json_api.create_from_json_api_data(parameters_data, included) or []
        attributes = data.get("attributes", {})
        return cls(attributes.get("ontology_name"), attributes.get("service_action"), parameters)


class RejectedPropositions(PropositionWithSemanticContent):
    def __init__(self, rejected_combination, polarity=None, reason=None):
        self.rejected_combination = rejected_combination
        self.reason_for_rejection = reason
        PropositionWithSemanticContent.__init__(self, Proposition.REJECTED, rejected_combination, polarity)

    @property
    def rejected_combination(self):
        return self._rejected_combination

    @rejected_combination.setter
    def rejected_combination(self, value):
        self._rejected_combination = value

    @property
    def reason_for_rejection(self):
        return self._reason_for_rejection

    @reason_for_rejection.setter
    def reason_for_rejection(self, value):
        self._reason_for_rejection = value

    @property
    def reason(self):
        return self._reason_for_rejection

    @property
    def json_api_id(self):
        return f"{self.rejected_combination}:{self.reason_for_rejection}"

    @property
    def json_api_attributes(self):
        return ["reason_for_rejection"]

    @property
    def json_api_relationships(self):
        return ["rejected_combination"]

    def __str__(self):
        if self.reason_for_rejection:
            return "%srejected(%s, %s)" % (self.polarity_prefix, self.rejected_combination, self.reason_for_rejection)
        else:
            return "%srejected(%s)" % (self.polarity_prefix, str(self.rejected_combination))

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_rejected_proposition()
                and other.rejected_combination == self.rejected_combination and other.reason == self.reason
                and other.polarity == self.polarity
            )
        except AttributeError:
            return False

    def __hash__(self):
        return hash((self.rejected_combination, self.reason_for_rejection, self.polarity))

    def __ne__(self, other):
        return not (self == other)


class PropositionSet(Proposition):
    @classmethod
    def create_from_json_api_data(cls, data, included):
        if data["relationships"]:
            relationships = data["relationships"]["propositions_data"]["data"]
        else:
            relationships = []
        propositions_data = [included.get_object_from_relationship(relationship) for relationship in relationships]
        propositions = [Proposition.create_from_json_api_data(data, included) for data in propositions_data]
        polarity = data["attributes"]["polarity"]
        return cls(propositions, polarity)

    def __init__(self, propositions, polarity=Polarity.POS):
        self._propositions = propositions
        self._hash = hash(frozenset(propositions))
        Proposition.__init__(self, Proposition.PROPOSITION_SET, polarity)

    def is_proposition_set(self):
        return True

    def __iter__(self):
        return self.propositions.__iter__()

    def __hash__(self):
        return self._hash

    @property
    def propositions(self):
        return self._propositions

    def unicode_propositions(self):
        return "[%s]" % ", ".join([str(proposition) for proposition in self.propositions])

    def is_single_alt(self):
        return len(self.propositions) == 1

    def is_multi_alt(self):
        return len(self.propositions) > 1

    @property
    def single_alt(self):
        for proposition in self.propositions:
            return proposition

    def is_goal_alts(self):
        for proposition in self.propositions:
            if proposition.is_goal_proposition():
                return True
        return False

    def is_true_given_proposition_set(self, proposition_set):
        is_match = all(proposition in proposition_set for proposition in self.propositions)
        if self.polarity == Polarity.NEG:
            return not is_match
        return is_match

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_proposition_set() and self.polarity == other.polarity
                and self.propositions == other.propositions
            )
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __str__(self):
        return "%sset(%s)" % (self.polarity_prefix, self.unicode_propositions())

    def __repr__(self):
        return "%s(%r, %r)" % (self.__class__.__name__, self.propositions, self._polarity)

    @property
    def predicate(self):
        predicates = {proposition.predicate for proposition in self.propositions}
        if len(predicates) == 1:
            return list(predicates)[0]
        else:
            raise Exception("cannot get predicate for proposition set with zero or mixed predicates")

    def is_ontology_specific(self):
        if not all([proposition.is_ontology_specific() for proposition in self.propositions]):
            return False
        if not any([proposition.is_ontology_specific() for proposition in self.propositions]):
            return False
        return self._all_propositions_from_same_ontology()

    def _all_propositions_from_same_ontology(self):
        first_ontology_name = self._ontology_names[0]
        return all([name == first_ontology_name for name in self._ontology_names])

    @property
    def ontology_name(self):
        if self.is_ontology_specific() and self._all_propositions_from_same_ontology:
            return self.propositions[0].ontology_name

        message = "Expected all propositions %s\n\nin ontology %s\n\nbut they're from %s" % (
            self.propositions, self.propositions[0].ontology_name, self._ontology_names
        )
        raise PropositionsFromDifferentOntologiesException(message)

    @property
    def _ontology_names(self):
        ontology_names = [proposition.ontology_name for proposition in self.propositions]
        return ontology_names

    def has_semantic_content(self):
        return True

    def as_json_api_dict(self):
        obj = JSONAPIObject.create_from_dict(super().as_json_api_dict())
        obj.set_id(str(uuid.uuid4()))
        for proposition in self.propositions:
            obj.append_relationship("propositions_data", proposition.as_json_api_dict())
        obj.add_attribute("polarity", self.polarity)
        return obj.as_dict


class SearchConstraintProposition(Proposition):
    ONE_OF = "one_of"
    INCLUDE = "include"
    INTERVAL = "interval"
    OPERATORS = {ONE_OF, INCLUDE, INTERVAL}

    @classmethod
    def create_from_json_api_data(cls, data, included):
        predicate_entry = included.get_object_from_relationship(data["relationships"]["predicate"]["data"])
        predicate = Predicate.create_from_json_api_data(predicate_entry, included)
        operator = data["attributes"]["operator"]
        polarity = data["attributes"]["polarity"]
        values = cls._individuals_from_relationship("values", data, included)
        bounds = cls._individuals_from_relationship("bounds", data, included)
        if operator == cls.INTERVAL:
            return cls(
                predicate,
                operator,
                lower=bounds[0],
                upper=bounds[1],
                lower_inclusive=data["attributes"]["lower_inclusive"],
                upper_inclusive=data["attributes"]["upper_inclusive"],
                polarity=polarity,
            )
        return cls(predicate, operator, values=values, polarity=polarity)

    @staticmethod
    def _individuals_from_relationship(name, data, included):
        relationship = data.get("relationships", {}).get(name)
        if relationship is None:
            return []
        relationships = relationship["data"]
        if relationships is None:
            return []
        try:
            relationships[0]
        except (TypeError, KeyError, IndexError):
            relationships = [relationships]
        return [
            Individual.create_from_json_api_data(included.get_object_from_relationship(item), included)
            for item in relationships
        ]

    def __init__(
        self,
        predicate,
        operator,
        values=None,
        lower=None,
        upper=None,
        lower_inclusive=True,
        upper_inclusive=True,
        polarity=None,
    ):
        super().__init__(Proposition.SEARCH_CONSTRAINT, polarity)
        if operator not in self.OPERATORS:
            raise ValueError(f"Unsupported search-constraint operator {operator!r}")
        self.predicate = predicate
        self.operator = operator
        self.values = tuple(values or ())
        self.lower = lower
        self.upper = upper
        self.lower_inclusive = lower_inclusive
        self.upper_inclusive = upper_inclusive
        self._validate_constraint()

    def _validate_constraint(self):
        if self.operator in {self.ONE_OF, self.INCLUDE}:
            if not self.values:
                raise ValueError(f"Search constraint {self.operator!r} requires at least one value")
            if self.lower is not None or self.upper is not None:
                raise ValueError(f"Search constraint {self.operator!r} cannot have interval bounds")
            values = self.values
        else:
            if self.values or self.lower is None or self.upper is None:
                raise ValueError("Interval search constraints require exactly two bounds")
            values = (self.lower, self.upper)
        if any(value.sort != self.predicate.sort for value in values):
            raise ValueError(f"Search constraint values must have sort {self.predicate.sort.name!r}")

    def is_search_constraint_proposition(self):
        return True

    def is_ontology_specific(self):
        return self.predicate.is_ontology_specific()

    @property
    def ontology_name(self):
        return self.predicate.ontology_name

    def is_incompatible_with(self, other):
        if not self.is_positive():
            return False
        try:
            if not other.is_search_constraint_proposition() or other.predicate != self.predicate:
                return False
            return self.operator != self.INCLUDE or other.operator == self.INTERVAL
        except AttributeError:
            return False

    def as_json_api_dict(self):
        obj = JSONAPIObject(
            self.json_api_type,
            self.json_api_id,
            attributes={
                "operator": self.operator,
                "polarity": self.polarity,
                "lower_inclusive": self.lower_inclusive,
                "upper_inclusive": self.upper_inclusive,
            },
        )
        obj.add_relationship("predicate", json_api.as_json_api_entry(self.predicate))
        for individual in self.values:
            obj.append_relationship("values", json_api.as_json_api_entry(individual))
        if self.operator == self.INTERVAL:
            obj.append_relationship("bounds", json_api.as_json_api_entry(self.lower))
            obj.append_relationship("bounds", json_api.as_json_api_entry(self.upper))
        return obj.as_dict

    def as_dict(self):
        return {
            "_type": self.type_,
            "_polarity": self.polarity,
            "predicate": self.predicate,
            "operator": self.operator,
            "values": list(self.values),
            "lower": self.lower,
            "upper": self.upper,
            "lower_inclusive": self.lower_inclusive,
            "upper_inclusive": self.upper_inclusive,
        }

    def as_service_value(self, unit=None):
        value = {"operator": self.operator, "sort": self.predicate.sort.name}
        if self.operator in {self.ONE_OF, self.INCLUDE}:
            value["values"] = [individual.sort.value_as_basic_type(individual.value) for individual in self.values]
        else:
            value.update({
                "lower": self.lower.sort.value_as_basic_type(self.lower.value),
                "upper": self.upper.sort.value_as_basic_type(self.upper.value),
                "lower_inclusive": self.lower_inclusive,
                "upper_inclusive": self.upper_inclusive,
            })
        if unit is not None:
            value["unit"] = unit
        return value

    @property
    def json_api_id(self):
        return f"{self.type_}:{self.polarity}:{self}"

    def __str__(self):
        negation = "" if self.is_positive() else "~"
        if self.operator in {self.ONE_OF, self.INCLUDE}:
            values = ", ".join(str(value) for value in self.values)
            return f"{negation}search_constraint({self.predicate.name}, {self.operator}, [{values}])"
        lower_inclusive = str(self.lower_inclusive).lower()
        upper_inclusive = str(self.upper_inclusive).lower()
        return (
            f"{negation}search_constraint({self.predicate.name}, interval, {self.lower}, {self.upper}, "
            f"{lower_inclusive}, {upper_inclusive})"
        )

    def __eq__(self, other):
        try:
            return (
                other.is_search_constraint_proposition() and self.predicate == other.predicate
                and self.operator == other.operator and self.values == other.values and self.lower == other.lower
                and self.upper == other.upper and self.lower_inclusive == other.lower_inclusive
                and self.upper_inclusive == other.upper_inclusive and self.polarity == other.polarity
            )
        except AttributeError:
            return False

    def __hash__(self):
        return hash((
            self.type_, self.predicate, self.operator, self.values, self.lower, self.upper, self.lower_inclusive,
            self.upper_inclusive, self.polarity
        ))


class UnderstandingProposition(PropositionWithSemanticContent):
    def __init__(self, speaker, content, polarity=Polarity.POS):
        PropositionWithSemanticContent.__init__(self, Proposition.UNDERSTANDING, content, polarity=polarity)
        self._speaker = speaker
        self._content = content

    @property
    def speaker(self):
        return self._speaker

    @property
    def json_api_attributes(self):
        return ["type_", "polarity", "speaker"]

    def __str__(self):
        return "und(%s, %s)" % (str(self._speaker), str(self._content))

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_understanding_proposition() and self.speaker == other.speaker
                and self.content == other.content
            )
        except AttributeError:
            return False

    @property
    def json_api_id(self):
        try:
            content_id = self.content.json_api_id
        except AttributeError:
            content_id = str(self.content)
        return f"{self.type_}:{self.polarity}:{self.speaker}:{content_id}"

    def __ne__(self, other):
        return not (self == other)

    def __hash__(self):
        return hash((self._content, self._speaker))


class ResolvednessProposition(PropositionWithSemanticContent):
    def __init__(self, issue):
        self.issue = issue
        PropositionWithSemanticContent.__init__(self, Proposition.RESOLVEDNESS, issue)

    @property
    def issue(self):
        return self._issue

    @issue.setter
    def issue(self, value):
        self._issue = value

    def __str__(self):
        return "resolved(%s)" % self.issue

    @property
    def json_api_id(self):
        try:
            issue_id = self.issue.json_api_id
        except AttributeError:
            issue_id = str(self.issue)
        return f"{self.type_}:{self.polarity}:{issue_id}"

    def __eq__(self, other):
        try:
            return (other.is_proposition() and other.is_resolvedness_proposition() and other.issue == self.issue)
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def __hash__(self):
        return hash(self.issue)


class KnowledgePreconditionProposition(PropositionWithSemanticContent):
    def __init__(self, question, polarity):
        PropositionWithSemanticContent.__init__(self, Proposition.KNOWLEDGE_PRECONDITION, question, polarity)

    @property
    def embedded_question(self):
        return self.content

    def __eq__(self, other):
        try:
            return (
                other.is_proposition() and other.is_knowledge_precondition_proposition()
                and other.embedded_question == self.embedded_question and other.polarity == self.polarity
            )
        except AttributeError:
            return False

    def __str__(self):
        return f"{self.polarity_prefix}know_answer({self.embedded_question})"

    def __hash__(self):
        return hash(self.embedded_question)


def _json_api_id_for_content(content):
    try:
        return f"{content.ontology_name}:{content.name}"
    except AttributeError:
        try:
            return content.json_api_id
        except AttributeError:
            return str(content)


def _json_api_id_for_status(status):
    try:
        return status.as_semantic_expression()
    except AttributeError:
        try:
            return f"{status.__class__.__name__}:{status.reason}"
        except AttributeError:
            return str(status)


class ActionStatusProposition(PropositionWithSemanticContent):
    @classmethod
    def create_from_json_api_data(cls, proposition_data, included):
        content_data = included.get_data_for_relationship("content", proposition_data)
        status_data = included.get_data_for_relationship("status", proposition_data)
        content = json_api.create_from_json_api_data(content_data, included)
        status = json_api.create_from_json_api_data(status_data, included)
        attributes = proposition_data.get("attributes", {})
        polarity = attributes.get("polarity")
        instance = cls(content, status)
        if polarity is not None:
            instance._polarity = polarity
        return instance

    def __init__(self, action, status):
        PropositionWithSemanticContent.__init__(self, Proposition.ACTION_STATUS, action)
        self._status = status

    @property
    def status(self):
        return self._status

    @property
    def action(self):
        return self.content

    @property
    def json_api_id(self):
        action_id = _json_api_id_for_content(self.content)
        status_id = _json_api_id_for_status(self.status)
        return f"{self.type_}:{self.polarity}:{action_id}:{status_id}"

    @property
    def json_api_attributes(self):
        return ["type_", "polarity"]

    @property
    def json_api_relationships(self):
        return ["content", "status"]

    def __eq__(self, other):
        try:
            return (other.content == self.content and other.status == self.status and self.type_ == other.type_)
        except AttributeError:
            return False

    def __str__(self):
        return f"action_status({self.content.name}, {self.status})"

    def __hash__(self):
        return hash((self.content, self.status))


class QuestionStatusProposition(PropositionWithSemanticContent):
    @classmethod
    def create_from_json_api_data(cls, proposition_data, included):
        content_data = included.get_data_for_relationship("content", proposition_data)
        status_data = included.get_data_for_relationship("status", proposition_data)
        content = json_api.create_from_json_api_data(content_data, included)
        status = json_api.create_from_json_api_data(status_data, included)
        attributes = proposition_data.get("attributes", {})
        polarity = attributes.get("polarity")
        instance = cls(content, status)
        if polarity is not None:
            instance._polarity = polarity
        return instance

    def __init__(self, question, status):
        PropositionWithSemanticContent.__init__(self, Proposition.QUESTION_STATUS, question)
        self._status = status

    @property
    def status(self):
        return self._status

    @property
    def json_api_id(self):
        question_id = _json_api_id_for_content(self.content)
        status_id = _json_api_id_for_status(self.status)
        return f"{self.type_}:{self.polarity}:{question_id}:{status_id}"

    @property
    def json_api_attributes(self):
        return ["type_", "polarity"]

    @property
    def json_api_relationships(self):
        return ["content", "status"]

    def __eq__(self, other):
        try:
            return (other.content == self.content and other.status == self.status and self.type_ == other.type_)
        except AttributeError:
            return False

    def __str__(self):
        return f"question_status({self.content}, {self.status})"

    def __hash__(self):
        return hash((self.content, self.status))


class ImplicationProposition(PropositionWithSemanticContent):
    @classmethod
    def create_from_json_api_data(cls, data, included):
        antecedent_entry = included.get_data_for_relationship("antecedent", data)
        consequent_entry = included.get_data_for_relationship("consequent", data)
        antecedent = json_api.create_from_json_api_data(antecedent_entry, included)
        consequent = PredicateProposition.create_from_json_api_data(consequent_entry, included)

        return cls(antecedent, consequent)

    def __init__(self, antecedent, consequent):
        self._antecedent = antecedent
        self._consequent = consequent
        PropositionWithSemanticContent.__init__(self, Proposition.IMPLICATION, (antecedent, consequent))

    @property
    def antecedent(self):
        return self._antecedent

    @property
    def consequent(self):
        return self._consequent

    def is_ontology_specific(self):
        return True

    @property
    def ontology_name(self):
        return self._antecedent.ontology_name

    def __eq__(self, other):
        try:
            return (other.antecedent == self.antecedent and other.consequent == self.consequent)
        except AttributeError:
            return False

    def __hash__(self):
        return hash(self.__class__.__name__) + hash(tuple(self.__dict__.items()))

    def __repr__(self):
        return "implies(%s, %s)" % (self.antecedent, self.consequent)

    def __str__(self):
        return repr(self)

    @property
    def json_api_id(self):
        return f"{self.ontology_name}:{self.antecedent}:{self.consequent}"

    @property
    def json_api_attributes(self):
        return ["ontology_name"]

    @property
    def json_api_relationships(self):
        return ["antecedent", "consequent"]


class NumberOfAlternativesProposition(PropositionWithSemanticContent):
    def __init__(self, content):
        PropositionWithSemanticContent.__init__(self, Proposition.NUMBER_OF_ALTERNATIVES, content)

    def __repr__(self):
        return f"{self.polarity_prefix}number_of_alternatives({self._content})"

    def __str__(self):
        return repr(self)

import hashlib
import json

from tala.model.common import Modality
from tala.model.confidence_estimate import ConfidenceEstimates
from tala.model.speaker import USR, SYS
from tala.model.semantic_object import SemanticObject, OntologySpecificSemanticObject, SemanticObjectWithContent
from tala.utils.as_semantic_expression import AsSemanticExpressionMixin
from tala.utils import float_comparison
from tala.utils.unicodify import unicodify


class MoveException(Exception):
    pass


QUIT = "quit"
GREET = "greet"
THANK_YOU = "thanks"
THANK_YOU_RESPONSE = "thank_you_response"
INSULT_RESPONSE = "insult_response"
INSULT = "insult"
NO_MOVE = "no_move"
MUTE = "mute"
UNMUTE = "unmute"

ASK = "ask"
ANSWER = "answer"
REQUEST = "request"
REPORT = "report"
PREREPORT = "prereport"


class Move(SemanticObject, AsSemanticExpressionMixin):
    QUIT = QUIT
    GREET = GREET
    THANK_YOU = THANK_YOU
    THANK_YOU_RESPONSE = THANK_YOU_RESPONSE
    INSULT_RESPONSE = INSULT_RESPONSE
    INSULT = INSULT
    NO_MOVE = NO_MOVE
    MUTE = MUTE
    UNMUTE = UNMUTE

    ASK = ASK
    ANSWER = ANSWER
    REQUEST = REQUEST
    REPORT = REPORT
    PREREPORT = PREREPORT

    def __init__(
        self,
        type,
        understanding_confidence=None,
        speaker=None,
        modality=None,
        weighted_understanding_confidence=None,
        utterance=None,
        ddd_name=None,
        perception_confidence=None
    ):
        SemanticObject.__init__(self)
        self._type = type
        self._speaker = None
        self._modality = None
        self._ddd_name = None
        self._utterance = None
        self._confidence_estimates = ConfidenceEstimates()
        if (
            understanding_confidence is not None or speaker is not None or modality is not None or utterance is not None
            or ddd_name is not None or perception_confidence is not None
        ):
            self.set_realization_data(
                understanding_confidence=understanding_confidence,
                speaker=speaker,
                modality=modality,
                utterance=utterance,
                ddd_name=ddd_name,
                perception_confidence=perception_confidence
            )
            if weighted_understanding_confidence is not None:
                self.weighted_understanding_confidence = weighted_understanding_confidence

    def __eq__(self, other):
        try:
            if self._type == other._type \
               and self._speaker == other._speaker \
               and self._modality == other._modality \
               and self._utterance == other._utterance \
               and self._ddd_name == other._ddd_name \
               and self._confidence_estimates == other._confidence_estimates:
                if hasattr(self, "weighted_understanding_confidence"):
                    return self.weighted_understanding_confidence == other.weighted_understanding_confidence
                else:
                    return True
        except AttributeError:
            pass
        return False

    def is_move(self):
        return True

    @property
    def type_(self):
        return self._type

    @property
    def move_type(self):
        return self._type

    @property
    def speaker(self):
        return self._speaker

    @speaker.setter
    def speaker(self, value):
        self._speaker = value

    @property
    def confidence_estimates(self):
        return self._confidence_estimates

    @property
    def perception_confidence(self):
        return self._confidence_estimates.perception_confidence

    @property
    def understanding_confidence(self):
        return self._confidence_estimates.understanding_confidence

    @property
    def weighted_understanding_confidence(self):
        return self._confidence_estimates.weighted_understanding_confidence

    @weighted_understanding_confidence.setter
    def weighted_understanding_confidence(self, confidence):
        self._confidence_estimates.weighted_understanding_confidence = confidence

    @property
    def confidence(self):
        return self._confidence_estimates.confidence

    @property
    def weighted_confidence(self):
        return self._confidence_estimates.weighted_confidence

    @property
    def modality(self):
        return self._modality

    @modality.setter
    def modality(self, value):
        self._modality = value

    @property
    def utterance(self):
        return self._utterance

    @utterance.setter
    def utterance(self, value):
        self._utterance = value

    def set_ddd_name(self, ddd_name):
        self._ddd_name = ddd_name

    @property
    def ddd_name(self):
        return self._ddd_name

    @property
    def ddd(self):
        return self._ddd_name

    @ddd_name.setter
    def ddd_name(self, value):
        self._ddd_name = value

    def set_realization_data(
        self,
        understanding_confidence=None,
        speaker=None,
        modality=None,
        utterance=None,
        ddd_name=None,
        perception_confidence=None
    ):
        self._confidence_estimates.set_realization_data(
            perception_confidence=perception_confidence, understanding_confidence=understanding_confidence
        )
        self._speaker = speaker
        self._modality = modality or Modality.SPEECH
        self._utterance = utterance
        self._ddd_name = ddd_name

    def is_realized(self):
        return self.understanding_confidence is not None or self._speaker is not None or self._modality is not None \
               or (self._speaker == USR and self._ddd_name is not None)

    def _verify_realization_data(self, understanding_confidence=None, speaker=None, modality=None, ddd_name=None):
        if self.is_realized():
            raise MoveException("realization data already set")
        if speaker is None:
            raise MoveException("speaker must be supplied")
        if speaker == SYS:
            if understanding_confidence is not None and understanding_confidence != 1.0:
                raise MoveException("understanding confidence below 1.0 not allowed for system moves")
        if speaker == USR:
            if understanding_confidence is None:
                raise MoveException("understanding confidence must be supplied for user moves")
            if ddd_name is None:
                raise MoveException("ddd_name must be supplied")
        if modality not in Modality.MODALITIES:
            raise MoveException(f"unsupported modality: '{modality}'")

    def __hash__(self):
        return hash((
            self.__class__.__name__, self._type, self.perception_confidence, self.understanding_confidence,
            self.weighted_understanding_confidence, self._speaker, self._utterance, self._ddd_name
        ))

    def __str__(self):
        return self._get_semantic_expression(include_attributes=True)

    def _get_semantic_expression(self, include_attributes):
        string = "Move("
        string += self._type
        if include_attributes:
            string += self._build_string_from_attributes()
        string += ")"
        return string

    def _build_string_from_attributes(self):
        string = ""
        if self._ddd_name:
            string += f", ddd_name={self._ddd_name!r}"
        if self._speaker:
            string += f", speaker={self._speaker}"
        string += self._confidence_estimates.build_string_from_attributes()
        if self._modality:
            string += f", modality={self._modality}"
        if self._utterance:
            string += f", utterance={self._utterance!r}"
        return string

    def semantic_expression_without_realization_data(self):
        return self._get_semantic_expression(include_attributes=False)

    @staticmethod
    def _is_confidence_equal(this, other):
        if this is None:
            return other is None
        return float_comparison.isclose(this, other)

    def _are_understanding_confidences_equal(self, other):
        return self._is_confidence_equal(self.understanding_confidence,
                                         other.understanding_confidence) and self._is_confidence_equal(
                                             self.weighted_understanding_confidence,
                                             other.weighted_understanding_confidence
                                         )

    def _are_perception_confidences_equal(self, other):
        return self._is_confidence_equal(self.perception_confidence, other.perception_confidence)

    def class_internal_move_content_equals(self, other):
        return True

    def move_content_equals(self, other):
        try:
            return (self.type_ == other.type_ and self.class_internal_move_content_equals(other))
        except AttributeError:
            return False

    def __ne__(self, other):
        return not (self == other)

    def is_icm(self):
        return False

    def is_question_raising(self):
        return False

    def is_yes_no_answer(self):
        return self.type_ == Move.ANSWER and (self.content.is_yes() or self.content.is_no())

    def is_turn_yielding(self):
        return self.is_question_raising()

    def to_rich_string(self):
        return f"{str(self)}:{self._speaker}:{self.understanding_confidence}"

    def uprank(self, amount):
        self._confidence_estimates.uprank(amount)

    def downrank(self, amount):
        self._confidence_estimates.downrank(amount)

    def as_dict(self):
        return {
            "ddd": self._ddd_name,
            "speaker": self._speaker,
            "modality": self._modality,
            "utterance": self._utterance,
            "understanding_confidence": self.understanding_confidence,
            "perception_confidence": self.perception_confidence,
            "move_type": self._type
        }

    def as_semantic_expression(self):
        return self._type

    @property
    def json_api_id(self):
        return f"{self.json_api_type}:{_json_api_id_hash(self)}"

    @property
    def json_api_attributes(self):
        return [
            "move_type",
            "speaker",
            "modality",
            "utterance",
            "understanding_confidence",
            "perception_confidence",
            "ddd",
            "weighted_understanding_confidence",
        ]

    @property
    def json_api_relationships(self):
        return []


class MoveWithSemanticContent(Move, SemanticObjectWithContent):
    def __init__(self, type, content, *args, **kwargs):
        Move.__init__(self, type, *args, **kwargs)
        SemanticObjectWithContent.__init__(self, content)
        self._content = content

    @property
    def content(self):
        return self._content

    def __eq__(self, other):
        try:
            if super().__eq__(other):
                return self.content == other.content
        except AttributeError:
            pass
        return False

    def __hash__(self):
        return hash((
            self.__class__.__name__, self._type, self.perception_confidence, self.understanding_confidence,
            self.weighted_understanding_confidence, self._speaker, self._utterance, self._ddd_name
        ))

    def _get_semantic_expression(self, include_attributes):
        string = "Move("
        string += f"{self._type}({str(self._content)}"
        string += ")"
        if include_attributes:
            string += self._build_string_from_attributes()
        string += ")"
        return string

    def as_dict(self):
        result = {
            "content": self.content.as_dict() if self.content else None,
        }
        return super().as_dict() | result

    @property
    def json_api_relationships(self):
        return ["content"]

    def class_internal_move_content_equals(self, other):
        return self._content == other._content


class Report(MoveWithSemanticContent):
    def __init__(self, content, *args, **kwargs):
        MoveWithSemanticContent.__init__(self, Move.REPORT, content, *args, **kwargs)

    def as_semantic_expression(self):
        return f"report({self.content.as_semantic_expression()})"

    def is_turn_yielding(self):
        return True

    def _get_semantic_expression(self, include_attributes):
        string = f"report({unicodify(self.content)}"
        if include_attributes:
            string += self._build_string_from_attributes()
        string += ")"
        return string

    def class_internal_move_content_equals(self, other):
        return self.content == other.content


class Prereport(Move, OntologySpecificSemanticObject):
    def __init__(self, ontology_name, service_action, arguments):
        self.service_action = service_action
        self.arguments = arguments
        Move.__init__(self, Move.PREREPORT)
        OntologySpecificSemanticObject.__init__(self, ontology_name)

    def __eq__(self, other):
        try:
            if super().__eq__(other):
                return self.class_internal_move_content_equals(other)
        except AttributeError:
            pass
        return False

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

    def __str__(self):
        return self.get_semantic_expression(include_attributes=True)

    def get_semantic_expression(self, include_attributes=True):
        string = f"prereport({self.service_action}, {unicodify(self.arguments)}"
        if include_attributes:
            string += self._build_string_from_attributes()
        string += ")"
        return string

    def semantic_expression_without_realization_data(self):
        return self.get_semantic_expression(include_attributes=False)

    def as_semantic_expression(self):
        return str(self)

    def class_internal_move_content_equals(self, other):
        return (self.service_action == other.service_action and self.arguments == other.arguments)

    @property
    def json_api_attributes(self):
        return super().json_api_attributes + [
            "ontology_name",
            "service_action",
        ]

    @property
    def json_api_relationships(self):
        return ["arguments"]

    def as_dict(self):
        return super().as_dict() | {
            "arguments": self.arguments,
            "service_action": self.service_action,
            "ontology_name": self.ontology_name
        }


class NoMove(Move):
    def __init__(self, *args, **kwargs):
        super(NoMove, self).__init__(Move.NO_MOVE, *args, **kwargs)


class Greet(Move):
    def __init__(self, *args, **kwargs):
        super(Greet, self).__init__(Move.GREET, *args, **kwargs)

    def is_turn_yielding(self):
        return True


class ThankYou(Move):
    def __init__(self, *args, **kwargs):
        super(ThankYou, self).__init__(Move.THANK_YOU, *args, **kwargs)


class ThankYouResponse(Move):
    def __init__(self, *args, **kwargs):
        super(ThankYouResponse, self).__init__(Move.THANK_YOU_RESPONSE, *args, **kwargs)


class InsultResponse(Move):
    def __init__(self, *args, **kwargs):
        super(InsultResponse, self).__init__(Move.INSULT_RESPONSE, *args, **kwargs)


class Insult(Move):
    def __init__(self, *args, **kwargs):
        super(Insult, self).__init__(Move.INSULT, *args, **kwargs)


class Mute(Move):
    def __init__(self, *args, **kwargs):
        super(Mute, self).__init__(Move.MUTE, *args, **kwargs)


class Unmute(Move):
    def __init__(self, *args, **kwargs):
        super(Unmute, self).__init__(Move.UNMUTE, *args, **kwargs)


def _json_api_id_hash(move):
    payload = {
        "move_type": move.type_,
        "ddd": move.ddd_name,
        "speaker": move.speaker,
        "modality": move.modality,
        "utterance": move.utterance,
        "understanding_confidence": move.understanding_confidence,
        "perception_confidence": move.perception_confidence,
        "weighted_understanding_confidence": move.weighted_understanding_confidence,
    }
    polarity = getattr(move, "polarity", None)
    if polarity is not None:
        payload["polarity"] = polarity
    content_speaker = getattr(move, "content_speaker", None)
    if content_speaker is not None:
        payload["content_speaker"] = content_speaker
    accommodation_context = _safe_attr(move, "accommodation_context")
    if accommodation_context is not None:
        payload["accommodation_context"] = accommodation_context
    ontology_name = _safe_attr(move, "ontology_name")
    if ontology_name is not None:
        payload["ontology_name"] = ontology_name
    service_action = _safe_attr(move, "service_action")
    if service_action is not None:
        payload["service_action"] = service_action
    content = _safe_attr(move, "content")
    if content is not None:
        payload["content"] = _json_api_id_for_value(content)
    arguments = _safe_attr(move, "arguments")
    if arguments is not None:
        try:
            arguments = list(arguments)
        except TypeError:
            arguments = None
        if arguments is not None:
            payload["arguments"] = [_json_api_id_for_value(arg) for arg in arguments]
    payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha1(payload_json.encode("ascii")).hexdigest()


def _json_api_id_for_value(value):
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return [_json_api_id_for_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_api_id_for_value(val) for key, val in sorted(value.items())}
    try:
        return value.json_api_id
    except AttributeError:
        try:
            return value.as_semantic_expression()
        except Exception:
            return str(value)


def _safe_attr(obj, name):
    try:
        return getattr(obj, name)
    except Exception:
        return None


class Quit(Move):
    def __init__(self, *args, **kwargs):
        super(Quit, self).__init__(Move.QUIT, *args, **kwargs)


class Ask(MoveWithSemanticContent):
    def __init__(self, question, *args, **kwargs):
        MoveWithSemanticContent.__init__(self, Move.ASK, question, *args, **kwargs)

    def as_semantic_expression(self):
        return f"ask({self.question.as_semantic_expression()})"

    @property
    def question(self):
        return self.content

    def is_question_raising(self):
        return True


class Answer(MoveWithSemanticContent):
    def __init__(self, answer, *args, **kwargs):
        MoveWithSemanticContent.__init__(self, Move.ANSWER, answer, *args, **kwargs)

    def as_semantic_expression(self):
        return f"answer({self._content.as_semantic_expression()})"

    @property
    def answer_content(self):
        return self.content


class Request(MoveWithSemanticContent):
    def __init__(self, action, *args, **kwargs):
        MoveWithSemanticContent.__init__(self, Move.REQUEST, action, *args, **kwargs)

    def as_semantic_expression(self):
        return f"request({self.action.as_semantic_expression()})"

    @property
    def action(self):
        return self.content

    def is_turn_yielding(self):
        return True

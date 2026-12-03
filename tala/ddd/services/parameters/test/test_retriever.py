import unittest

from unittest.mock import Mock

from tala.model.ontology import Ontology
from tala.model.person_name import PersonName
from tala.model.date_time import DateTime

from tala.ddd.services.parameters.retriever import (
    ParameterRetriever, ParameterNotFoundException, UnsupportedSearchConstraintException
)
from tala.ddd.services.parameters.binding import (SingleInstanceParameterBinding, MultiInstanceParameterBinding)
from tala.ddd.services.service_interface import (
    ServiceInterface, ServiceActionInterface, ServiceQueryInterface, HttpTarget, ServiceParameter, ParameterField
)
from tala.model.individual import Individual
from tala.model.lambda_abstraction import LambdaAbstractedPredicateProposition
from tala.model.set import Set
from tala.model.polarity import Polarity
from tala.model.predicate import Predicate
from tala.model.proposition import PredicateProposition, ResolvednessProposition, SearchConstraintProposition
from tala.model.sort import CustomSort, StringSort, IntegerSort, PersonNameSort, BuiltinSort, DateTimeSort


class ParameterRetrieverTestCase(unittest.TestCase):
    def setUp(self):
        self._mocked_service_interface = None
        self._parameter_retriever = None
        self._ontology = None

    def _given_ontology(self, name="mock_ontology", sorts=None, predicates=None, individuals=None, actions=None):
        if sorts is None:
            sorts = set()
        if predicates is None:
            predicates = set()
        if individuals is None:
            individuals = {}
        if actions is None:
            actions = set()

        self._ontology = Ontology(name, sorts, predicates, individuals, actions)

    def _custom_proposition(self, predicate, individual, sort_name, polarity=Polarity.POS, multiple_instances=False):
        sort = self._sort(sort_name)
        return self._proposition(predicate, individual, sort, polarity=polarity, multiple_instances=multiple_instances)

    def _proposition(self, predicate, individual, sort, polarity=Polarity.POS, multiple_instances=False):
        return PredicateProposition(
            self._predicate(predicate, sort, multiple_instances), self._individual(individual, sort), polarity=polarity
        )

    def _predicate(self, name, sort, multiple_instances=False, search_constraints=None):
        return Predicate(
            "mocked_ontology", name, sort, multiple_instances=multiple_instances, search_constraints=search_constraints
        )

    def _individual(self, name, sort):
        return Individual("mocked_ontology", name, sort)

    def _sort(self, name, is_dynamic=False):
        return CustomSort("mocked_ontology", name, is_dynamic)

    def _lambda_abstraction(self, predicate, sort_name):
        sort = self._sort(sort_name)
        return LambdaAbstractedPredicateProposition(self._predicate(predicate, sort), "mocked_ontology")

    def _given_service_interface(self, action):
        self._mocked_service_interface = Mock(spec=ServiceInterface)
        self._mocked_service_interface.get_action.return_value = action

    def _given_created_parameter_retriever(self):
        self._parameter_retriever = ParameterRetriever(self._mocked_service_interface, self._ontology)

    def _then_result_is(self, expected_result):
        self.assertEqual(self._result, expected_result)

    def test_preprocess_arguments_base_case(self):
        self._given_ontology(
            sorts=set([self._sort("city")]), predicates=set([self._predicate("dest_city", self._sort("city"))])
        )
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"), [ServiceParameter("dest_city")], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments(
            name="MakeReservation", facts=Set([
                self._custom_proposition("dest_city", "paris", "city"),
            ])
        )
        self._then_result_is([
            SingleInstanceParameterBinding(
                ServiceParameter("dest_city"), "paris", self._custom_proposition("dest_city", "paris", "city")
            )
        ])

    def test_query_parameter_binds_choice_constraints_as_one_of(self):
        self._given_ontology(
            sorts={self._sort("city")},
            predicates={self._predicate("search_city", self._sort("city"), search_constraints=["one_of", "include"])},
        )
        self._given_constraint_query("search_city", {"one_of", "include"})
        self._given_created_parameter_retriever()
        self._given_finite_choice_and_an_added_value()

        self._when_preprocessing_query_arguments()

        self._then_query_argument_is_one_of_the_committed_values()

    def test_query_parameter_binds_a_typed_interval_and_unit(self):
        self._given_an_interval_search_query()
        self._given_created_parameter_retriever()
        self._given_an_interval_constraint()

        self._when_preprocessing_query_arguments()

        self._then_query_argument_preserves_interval_bounds_and_unit()

    def test_query_parameter_binds_iso_datetime_bounds_without_a_unit(self):
        self._given_a_datetime_interval_search_query()
        self._given_created_parameter_retriever()
        self._given_an_exclusive_datetime_interval_constraint()

        self._when_preprocessing_query_arguments()

        self._then_query_argument_preserves_iso_datetime_bounds()

    def test_query_parameter_binds_calendar_date_bounds_without_locale_conversion(self):
        self._given_a_datetime_interval_search_query()
        self._given_created_parameter_retriever()
        self._given_a_calendar_date_interval_constraint()

        self._when_preprocessing_query_arguments()

        self._then_query_argument_preserves_calendar_date_bounds()

    def test_query_parameter_rejects_constraint_not_declared_by_predicate(self):
        self._given_interval_query_for_a_predicate_without_capability()
        self._given_created_parameter_retriever()
        self._given_an_interval_constraint_for_unsupported_predicate()

        self._when_query_arguments_are_preprocessed()

        self._then_search_constraint_is_rejected()

    def _given_constraint_query(self, predicate_name, supported_constraints):
        query = ServiceQueryInterface(
            "search_city",
            HttpTarget("https://some-service.se/search"),
            [ServiceParameter(predicate_name, search_constraints=supported_constraints)],
        )
        self._mocked_service_interface = Mock(spec=ServiceInterface)
        self._mocked_service_interface.get_query.return_value = query

    def _given_finite_choice_and_an_added_value(self):
        predicate = self._predicate("search_city", self._sort("city"), search_constraints=["one_of", "include"])
        paris = self._individual("paris", self._sort("city"))
        london = self._individual("london", self._sort("city"))
        self._constraints = Set([
            SearchConstraintProposition(predicate, SearchConstraintProposition.ONE_OF, values=[paris]),
            SearchConstraintProposition(predicate, SearchConstraintProposition.INCLUDE, values=[london]),
        ])

    def _when_preprocessing_query_arguments(self):
        self._result = self._parameter_retriever.preprocess_query_arguments("search_city", self._constraints, {})

    def _then_query_argument_is_one_of_the_committed_values(self):
        self.assertEqual(1, len(self._result))
        self.assertTrue(self._result[0].is_search_constraint_binding)
        self.assertEqual({"operator": "one_of", "sort": "city", "values": ["paris", "london"]}, self._result[0].value)

    def _given_an_interval_search_query(self):
        rate_sort = IntegerSort()
        predicate = self._predicate("hourly_rate", rate_sort, search_constraints=["interval"])
        self._given_ontology(sorts={rate_sort}, predicates={predicate})
        query = ServiceQueryInterface(
            "search_rooms",
            HttpTarget("https://some-service.se/search"),
            [ServiceParameter("hourly_rate", search_constraints={"interval"}, unit="SEK/hour")],
        )
        self._mocked_service_interface = Mock(spec=ServiceInterface)
        self._mocked_service_interface.get_query.return_value = query

    def _given_an_interval_constraint(self):
        predicate = self._predicate("hourly_rate", IntegerSort(), search_constraints=["interval"])
        self._constraints = Set([
            SearchConstraintProposition(
                predicate,
                SearchConstraintProposition.INTERVAL,
                lower=self._individual(40, IntegerSort()),
                upper=self._individual(55, IntegerSort()),
            )
        ])

    def _then_query_argument_preserves_interval_bounds_and_unit(self):
        self.assertEqual({
            "operator": "interval",
            "sort": "integer",
            "lower": 40,
            "upper": 55,
            "lower_inclusive": True,
            "upper_inclusive": True,
            "unit": "SEK/hour",
        }, self._result[0].value)

    def _given_a_datetime_interval_search_query(self):
        date_sort = DateTimeSort()
        predicate = self._predicate("event_date", date_sort, search_constraints=["interval"])
        self._given_ontology(sorts={date_sort}, predicates={predicate})
        query = ServiceQueryInterface(
            "search_events",
            HttpTarget("https://some-service.se/events"),
            [ServiceParameter("event_date", search_constraints={"interval"})],
        )
        self._mocked_service_interface = Mock(spec=ServiceInterface)
        self._mocked_service_interface.get_query.return_value = query

    def _given_an_exclusive_datetime_interval_constraint(self):
        date_sort = DateTimeSort()
        predicate = self._predicate("event_date", date_sort, search_constraints=["interval"])
        self._constraints = Set([
            SearchConstraintProposition(
                predicate,
                SearchConstraintProposition.INTERVAL,
                lower=self._ontology.create_individual(DateTime("2027-04-10T00:00:00+02:00"), date_sort),
                upper=self._ontology.create_individual(DateTime("2027-04-20T00:00:00+02:00"), date_sort),
                lower_inclusive=False,
                upper_inclusive=True,
            )
        ])

    def _then_query_argument_preserves_iso_datetime_bounds(self):
        self.assertEqual({
            "operator": "interval",
            "sort": "datetime",
            "lower": "2027-04-10T00:00:00+02:00",
            "upper": "2027-04-20T00:00:00+02:00",
            "lower_inclusive": False,
            "upper_inclusive": True,
        }, self._result[0].value)

    def _given_a_calendar_date_interval_constraint(self):
        date_sort = DateTimeSort()
        predicate = self._predicate("event_date", date_sort, search_constraints=["interval"])
        self._constraints = Set([
            SearchConstraintProposition(
                predicate,
                SearchConstraintProposition.INTERVAL,
                lower=self._ontology.create_individual(DateTime("2027-04-10"), date_sort),
                upper=self._ontology.create_individual(DateTime("2027-04-20"), date_sort),
            )
        ])

    def _then_query_argument_preserves_calendar_date_bounds(self):
        self.assertEqual({
            "operator": "interval",
            "sort": "datetime",
            "lower": "2027-04-10",
            "upper": "2027-04-20",
            "lower_inclusive": True,
            "upper_inclusive": True,
        }, self._result[0].value)

    def _given_interval_query_for_a_predicate_without_capability(self):
        rate_sort = IntegerSort()
        predicate = self._predicate("hourly_rate", rate_sort)
        self._given_ontology(sorts={rate_sort}, predicates={predicate})
        query = ServiceQueryInterface(
            "search_rooms",
            HttpTarget("https://some-service.se/search"),
            [ServiceParameter("hourly_rate", search_constraints={"interval"}, unit="SEK/hour")],
        )
        self._mocked_service_interface = Mock(spec=ServiceInterface)
        self._mocked_service_interface.get_query.return_value = query

    def _given_an_interval_constraint_for_unsupported_predicate(self):
        predicate = self._predicate("hourly_rate", IntegerSort())
        self._constraints = Set([
            SearchConstraintProposition(
                predicate,
                SearchConstraintProposition.INTERVAL,
                lower=self._individual(40, IntegerSort()),
                upper=self._individual(55, IntegerSort()),
            )
        ])

    def _when_query_arguments_are_preprocessed(self):
        self._error = None
        try:
            self._when_preprocessing_query_arguments()
        except UnsupportedSearchConstraintException as error:
            self._error = error

    def _then_search_constraint_is_rejected(self):
        self.assertIsNotNone(self._error)

    def test_non_predicate_proposition_in_facts_is_tolerated(self):
        self._given_ontology(
            sorts=set([self._sort("city")]), predicates=set([self._predicate("dest_city", self._sort("city"))])
        )
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"), [ServiceParameter("dest_city")], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments(
            name="MakeReservation",
            facts=Set([
                self._custom_proposition("dest_city", "paris", "city"),
                ResolvednessProposition(self._lambda_abstraction("dest_country", "country")),
            ])
        )
        self._then_result_is([
            SingleInstanceParameterBinding(
                ServiceParameter("dest_city"), "paris", self._custom_proposition("dest_city", "paris", "city")
            )
        ])

    def _when_preprocessing_action_arguments(self, name, facts):
        self._result = self._parameter_retriever.preprocess_action_arguments(name, facts, {})

    def _then_result_has_values(self, expected_values):
        actual_values = [binding.value for binding in self._result]
        self.assertEqual(expected_values, actual_values)

    def test_negative_propositions_in_facts_are_ignored(self):
        self._given_ontology(
            sorts=set([self._sort("city")]), predicates=set([self._predicate("dest_city", self._sort("city"))])
        )
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"), [ServiceParameter("dest_city")], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments_then_exception_is_raised(
            name="MakeReservation",
            facts=Set([self._custom_proposition("dest_city", "paris", "city", polarity=Polarity.NEG)]),
            expected_exception=ParameterNotFoundException,
            expected_message="failed to get argument 'dest_city'"
        )

    def test_exception_raised_for_missing_required_parameter(self):
        self._given_ontology(
            sorts=set([self._sort("city")]), predicates=set([self._predicate("dest_city", self._sort("city"))])
        )
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"), [ServiceParameter("dest_city")], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments_then_exception_is_raised(
            name="MakeReservation",
            facts=Set([]),
            expected_exception=ParameterNotFoundException,
            expected_message="failed to get argument 'dest_city'"
        )

    def _when_preprocessing_action_arguments_then_exception_is_raised(
        self, name, facts, expected_exception, expected_message
    ):
        with self.assertRaisesRegex(expected_exception, expected_message):
            self._parameter_retriever.preprocess_action_arguments(name, facts, {})

    def test_multiple_instance_argument_bound_to_all_values_and_propositions(self):
        self._given_ontology(
            sorts=set([self._sort("city")]),
            predicates=set([self._predicate("dest_city", self._sort("city"), multiple_instances=True)])
        )
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"), [ServiceParameter("dest_city")], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments(
            name="MakeReservation",
            facts=Set([
                self._custom_proposition("dest_city", "paris", "city", multiple_instances=True),
                self._custom_proposition("dest_city", "london", "city", multiple_instances=True),
            ])
        )
        self._then_result_is([
            MultiInstanceParameterBinding(
                ServiceParameter("dest_city", is_optional=False),
                values=["paris", "london"],
                propositions=[
                    self._custom_proposition("dest_city", "paris", "city", multiple_instances=True),
                    self._custom_proposition("dest_city", "london", "city", multiple_instances=True)
                ]
            )
        ])

    def _given_an_individual_of_builtin_sort(self, value):
        self._mock_builtin_sort = Mock(spec=BuiltinSort)
        self._mock_builtin_sort.is_builtin.return_value = True
        self._individual_of_builtin_sort = Mock(spec=Individual)
        self._individual_of_builtin_sort.getSort.return_value = self._mock_builtin_sort
        self._individual_of_builtin_sort.getValue.return_value = value

    def _fact(self, predicate_name, individual, polarity=Polarity.POS, multiple_instances=False):
        sort = individual.getSort()
        return PredicateProposition(
            self._predicate(predicate_name, sort, multiple_instances), individual, polarity=polarity
        )

    def _then_generator_for_individual_of_builtin_sort_is_called_with(
        self, MockGeneratorForIndividualOfBuiltinSort, *args
    ):
        MockGeneratorForIndividualOfBuiltinSort.generate.assert_called_once_with(*args)

    def test_string_parameter(self):
        self._given_ontology(
            sorts=set([self._sort("city")]), predicates=set([self._predicate("dest_city", self._sort("city"))])
        )
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"),
                [ServiceParameter("dest_city", format=ParameterField.VALUE)], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments(
            name="MakeReservation", facts=Set([
                self._proposition("dest_city", "Paris", StringSort()),
            ])
        )
        self._then_result_has_values(["Paris"])

    def test_integer_parameter(self):
        self._given_ontology(predicates=set([self._predicate("n_stops", IntegerSort())]))
        self._given_service_interface(
            action=ServiceActionInterface(
                "MakeReservation", HttpTarget("https://some-service.se"), [ServiceParameter("n_stops")], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments(
            name="MakeReservation", facts=Set([
                self._proposition("n_stops", 3, IntegerSort()),
            ])
        )
        self._then_result_has_values([3])

    def test_value_of_person_name_parameter(self):
        self._given_ontology(predicates=set([self._predicate("name_of_contact_to_call", PersonNameSort())]))
        self._given_service_interface(
            action=ServiceActionInterface(
                "Call", HttpTarget("https://some-service.se"),
                [ServiceParameter("name_of_contact_to_call", ParameterField.VALUE)], []
            )
        )
        self._given_created_parameter_retriever()
        self._when_preprocessing_action_arguments(
            name="Call",
            facts=Set([
                self._proposition("name_of_contact_to_call", PersonName("Anna"), PersonNameSort()),
            ])
        )
        self._then_result_has_values(["Anna"])

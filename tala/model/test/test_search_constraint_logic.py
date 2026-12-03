from tala.model.lambda_abstraction import LambdaAbstractedPredicateProposition
from tala.model.predicate import Predicate
from tala.model.proposition import SearchConstraintProposition
from tala.model.semantic_logic import LambdaAbstractedPredicatePropositionLogic
from tala.testing.lib_test_case import LibTestCase


class SearchConstraintQuestionLogicTests(LibTestCase):
    def setUp(self):
        self.setUpLibTestCase()

    def test_unsupported_search_constraint_does_not_resolve_a_scalar_question(self):
        self.given_a_scalar_search_question_and_a_choice_constraint()

        self.when_the_constraint_is_checked_against_the_question()

        self.then_the_question_remains_unresolved()

    def given_a_scalar_search_question_and_a_choice_constraint(self):
        self.search_question_logic = LambdaAbstractedPredicatePropositionLogic(
            self.ontology, self.lambda_abstracted_dest_city_prop
        )
        self.search_constraint = SearchConstraintProposition(
            self.predicate_dest_city,
            SearchConstraintProposition.ONE_OF,
            values=[self.individual_paris, self.individual_london],
        )

    def when_the_constraint_is_checked_against_the_question(self):
        self.is_relevant = self.search_question_logic.relevant(self.search_constraint)
        self.is_resolved = self.search_question_logic.is_resolved_by(self.search_constraint)

    def then_the_question_remains_unresolved(self):
        assert not self.is_relevant
        assert not self.is_resolved

    def test_declared_choice_constraint_resolves_its_search_question(self):
        self.given_a_search_question_that_accepts_choice_constraints()

        self.when_the_constraint_is_checked_against_the_question()

        self.then_the_search_question_accepts_the_choice_constraint()

    def test_negative_choice_constraint_does_not_resolve_its_search_question(self):
        self.given_a_search_question_with_a_negative_choice_constraint()

        self.when_the_constraint_is_checked_against_the_question()

        self.then_the_negative_constraint_is_preserved_and_the_question_remains_unresolved()

    def given_a_search_question_that_accepts_choice_constraints(self):
        predicate = Predicate(
            self.ontology_name,
            "search_city",
            self.sort_city,
            search_constraints=[SearchConstraintProposition.ONE_OF],
        )
        self.search_question_logic = LambdaAbstractedPredicatePropositionLogic(
            self.ontology, LambdaAbstractedPredicateProposition(predicate, self.ontology_name)
        )
        self.search_constraint = SearchConstraintProposition(
            predicate,
            SearchConstraintProposition.ONE_OF,
            values=[self.individual_paris, self.individual_london],
        )

    def then_the_search_question_accepts_the_choice_constraint(self):
        assert self.is_relevant
        assert self.is_resolved

    def given_a_search_question_with_a_negative_choice_constraint(self):
        self.given_a_search_question_that_accepts_choice_constraints()
        self.search_constraint = self.search_constraint.negate()

    def then_the_negative_constraint_is_preserved_and_the_question_remains_unresolved(self):
        assert not self.is_relevant
        assert not self.is_resolved
        assert self.search_constraint.as_semantic_expression().startswith("~search_constraint(")

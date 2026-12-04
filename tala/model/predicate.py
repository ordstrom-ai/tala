from tala.model.semantic_object import OntologySpecificSemanticObject
from tala.model.sort import Sort
from tala.utils.as_semantic_expression import AsSemanticExpressionMixin

VALID_SEARCH_CONSTRAINTS = {"one_of", "include", "interval"}


class Predicate(OntologySpecificSemanticObject, AsSemanticExpressionMixin):
    @classmethod
    def create_from_json_api_data(cls, predicate_entry, included):
        sort_entry = included.get_object_from_relationship(predicate_entry["relationships"]["sort"]["data"])
        sort = Sort.create_from_json_api_data(sort_entry, included)
        ontology_name = predicate_entry["attributes"]["ontology_name"]
        name = predicate_entry["attributes"]["name"]
        feature_of_name = predicate_entry["attributes"]["feature_of_name"]
        multiple_instances = predicate_entry["attributes"]["_multiple_instances"]
        search_constraints = predicate_entry["attributes"].get("search_constraints", ())
        return cls(ontology_name, name, sort, feature_of_name, multiple_instances, search_constraints)

    def __init__(
        self, ontology_name, name, sort, feature_of_name=None, multiple_instances=False, search_constraints=None
    ):
        OntologySpecificSemanticObject.__init__(self, ontology_name)
        self._name = name
        self._sort = sort
        self._feature_of_name = feature_of_name
        self._multiple_instances = multiple_instances
        self._search_constraints = tuple(search_constraints or ())
        unsupported_constraints = set(self._search_constraints) - VALID_SEARCH_CONSTRAINTS
        if unsupported_constraints:
            raise ValueError(f"Unsupported search constraints: {sorted(unsupported_constraints)}")
        if len(set(self._search_constraints)) != len(self._search_constraints):
            raise ValueError("Search-constraint capabilities must be unique")

    @property
    def name(self):
        return self._name

    @property
    def sort(self):
        return self._sort

    @property
    def feature_of_name(self):
        return self._feature_of_name

    def is_feature_of(self, other):
        return self.feature_of_name == other.name

    def allows_multiple_instances(self):
        return self._multiple_instances

    @property
    def search_constraints(self):
        return self._search_constraints

    def supports_search_constraint(self, operator):
        return operator in self.search_constraints

    def is_predicate(self):
        return True

    @property
    def json_api_id(self):
        return f"{self.ontology_name}:{self.name}"

    @property
    def json_api_attributes(self):
        attributes = ["ontology_name", "name", "feature_of_name", "_multiple_instances"]
        if self.search_constraints:
            attributes.append("search_constraints")
        return attributes

    @property
    def json_api_relationships(self):
        return ["sort"]

    def __eq__(self, other):
        try:
            return other.name == self.name \
                and other.sort == self.sort \
                and other.feature_of_name == self.feature_of_name \
                and other.allows_multiple_instances() == self.allows_multiple_instances() \
                and other.search_constraints == self.search_constraints
        except AttributeError:
            return False

    def __lt__(self, other):
        return self.name < other.name

    def __ne__(self, other):
        return not (self == other)

    def __hash__(self):
        return hash((self.name, self.sort, self.feature_of_name, self._multiple_instances, self.search_constraints))

    def __str__(self):
        return self.name

    def __repr__(self):
        arguments = (self.name, self.sort, self.feature_of_name, self._multiple_instances)
        if self.search_constraints:
            arguments = (*arguments, self.search_constraints)
        return "%s%s" % (self.__class__.__name__, arguments)

    def as_dict(self):
        definition = {
            "name": self._name,
            "sort": self._sort.as_dict(),
            "feature_of_name": self._feature_of_name,
            "ontology_name": self.ontology_name,
            "multiple_instances": self._multiple_instances,
        }
        if self.search_constraints:
            definition["search_constraints"] = list(self.search_constraints)
        return definition

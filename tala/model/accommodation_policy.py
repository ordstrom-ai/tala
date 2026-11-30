from dataclasses import dataclass

from tala.model.goal import Goal


@dataclass(frozen=True)
class AccommodationPolicy:
    """Context restrictions for one named plan, independent of answer relevance."""
    blocked: bool = False
    feedback: bool = True
    from_plans: tuple[Goal, ...] = ()
    from_goals: tuple[Goal, ...] = ()

    def allows_context(self, top_goal: Goal | None, *, default_context_allowed: bool) -> bool:
        if self.blocked:
            return False
        if not self.from_plans and not self.from_goals:
            return default_context_allowed
        if top_goal is None:
            return False
        return top_goal in self.from_goals or any(
            top_goal == source and top_goal.selected_plan_id == source.selected_plan_id for source in self.from_plans
        )

    def add_to_plan_resource(self, resource):
        resource.add_attribute("accommodation_policy", {"blocked": self.blocked, "feedback": self.feedback})
        for source in self.from_plans:
            resource.append_relationship("accommodation_from_plans", source.as_json_api_dict())
        for source in self.from_goals:
            resource.append_relationship("accommodation_from_goals", source.as_json_api_dict())

    @classmethod
    def from_plan_resource(cls, plan_data, included):
        attributes = plan_data["attributes"].get("accommodation_policy")
        if attributes is None:
            return None
        return cls(
            blocked=attributes["blocked"], feedback=attributes["feedback"],
            from_plans=cls._read_sources(plan_data, included, "accommodation_from_plans"),
            from_goals=cls._read_sources(plan_data, included, "accommodation_from_goals"),
        )

    @staticmethod
    def _read_sources(plan_data, included, relationship):
        sources = included.get_data_for_relationship(relationship, plan_data) or []
        return tuple(Goal.create_from_json_api_data(source, included) for source in sources)

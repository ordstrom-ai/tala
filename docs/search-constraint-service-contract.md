# Search-constraint service contract

Search constraints are typed query inputs, not scalar parameter values. A
predicate and its query parameter must both declare the operators they support.
Only query parameters accept search constraints.

## Operators and bounds

- `one_of` means that a result may match any listed value.
- `include` adds a value to the active finite-choice set. Tala binds compatible
  `one_of` and `include` commitments into one `one_of` query value.
- `interval` carries typed `lower` and `upper` bounds plus
  `lower_inclusive` and `upper_inclusive` booleans. Both endpoints are inclusive
  by default; a false flag excludes that endpoint. The service must apply both
  flags, including when the interval is empty or contradictory.

Interval values must use the predicate's `integer`, `real`, or `datetime` sort.
Numeric interval parameters declare a unit in the service contract; Tala passes
the values in that unit and does not convert them. Datetime interval parameters
omit a unit and pass ISO 8601 values. These values are locale-independent. A
calendar date or timestamp without an offset denotes UTC; services should
compare offset-bearing timestamps as instants.

For example, an interval from `2027-04-10T00:00:00+02:00` to
`2027-04-20T00:00:00+02:00` is passed with the same ISO 8601 strings and the
authored endpoint flags. A date-only value such as `2027-04-10` denotes
midnight UTC; it is not expanded to the full calendar day. Tala does not parse
localized date phrases or convert values to a service-specific timezone.

## Unsupported constraints

If a positive or negative constraint cannot be represented by the declared
query parameter, parameter binding raises
`UnsupportedSearchConstraintException`. The caller must not drop the constraint
and send a broader query. It should reject the search or ask for a supported
constraint; it must not describe the failure as an empty result set.

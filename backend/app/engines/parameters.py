"""Canonical parameter catalogue shared by regulatory provisions and mining plan profiles.

A provision that references `parameter_key="water_consumption"` and a plan profile field with the same key
meet at the compliance step. Adding a parameter here makes it extractable from plans and checkable
deterministically.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    dimension: str  # see units.CANONICAL
    value_type: str  # number | boolean | text
    category: str
    description: str


_P = Parameter
CATALOGUE: dict[str, Parameter] = {
    p.key: p
    for p in [
        # Location and scale
        _P("location", "Mine location", "text", "text", "land_use", "Village/district/state or coordinates of the lease"),
        _P("lease_area", "Mining lease area", "area", "number", "land_use", "Total area of the mining lease"),
        _P("mining_area", "Area under active mining", "area", "number", "land_use", "Area to be excavated/disturbed"),
        _P("forest_land_area", "Forest land involved", "area", "number", "land_use", "Forest land within the lease"),
        _P("distance_to_habitation", "Distance to nearest habitation", "length", "number", "land_use", "Distance from lease boundary to nearest habitation"),
        _P("distance_to_water_body", "Distance to nearest water body", "length", "number", "environment", "Distance from lease boundary to nearest river/lake/stream"),
        _P("distance_to_protected_area", "Distance to protected area", "length", "number", "environment", "Distance to nearest national park/sanctuary/eco-sensitive zone"),
        # Operations
        _P("mining_method", "Mining method", "text", "text", "operations", "Opencast / underground / mixed, manual / semi-mechanised / mechanised"),
        _P("annual_production_capacity", "Annual production capacity", "mass_rate", "number", "operations", "Peak rated production"),
        _P("mine_life", "Mine life", "time", "number", "operations", "Planned life of mine"),
        _P("max_bench_height", "Maximum bench height", "length", "number", "safety", "Maximum height of a bench"),
        _P("min_bench_width", "Minimum bench width", "length", "number", "safety", "Minimum width of a bench"),
        _P("max_pit_depth", "Maximum pit depth", "length", "number", "operations", "Ultimate depth of working"),
        _P("ultimate_pit_slope", "Overall pit slope angle", "angle", "number", "safety", "Overall slope angle of the ultimate pit"),
        _P("blasting_danger_zone", "Blasting danger zone radius", "length", "number", "safety", "Radius of the blasting danger zone"),
        _P("equipment_list", "Major equipment", "text", "text", "equipment", "Excavators, dumpers, drills, etc."),
        _P("workforce_total", "Total workforce", "count", "number", "operations", "Total persons employed"),
        # Resources
        _P("water_consumption", "Total water consumption", "volume_rate", "number", "water", "Total water requirement"),
        _P("groundwater_extraction", "Groundwater extraction", "volume_rate", "number", "water", "Water drawn from groundwater"),
        _P("energy_requirement", "Power requirement", "power", "number", "operations", "Connected/maximum power demand"),
        # Environment and safety
        _P("green_belt_area", "Green belt area", "area", "number", "environment", "Area allocated to green belt / plantation"),
        _P("green_belt_percentage", "Green belt as % of lease area", "percent", "number", "environment", "Share of lease area under green belt"),
        _P("environmental_management_plan", "Environmental management plan present", "boolean", "boolean", "environment", "Plan contains an EMP"),
        _P("dust_suppression_measures", "Dust suppression measures", "boolean", "boolean", "environment", "Water sprinkling / dust suppression provided"),
        _P("air_quality_monitoring", "Air quality monitoring", "boolean", "boolean", "environment", "Ambient air quality monitoring provided"),
        _P("waste_management_plan", "Waste/overburden management plan", "boolean", "boolean", "environment", "Plan for overburden/waste dumps"),
        _P("safety_management_plan", "Safety management plan", "boolean", "boolean", "safety", "Safety management plan / risk assessment present"),
        _P("reclamation_plan", "Progressive/final reclamation plan", "boolean", "boolean", "reclamation", "Mine closure / reclamation plan present"),
        _P("reclamation_area", "Area to be reclaimed", "area", "number", "reclamation", "Area reclaimed at closure"),
        _P("financial_assurance", "Financial assurance / closure bond", "currency", "number", "financial", "Amount of financial assurance or performance guarantee"),
        # Costs
        _P("total_project_cost", "Estimated total project cost", "currency", "number", "financial",
           "Overall cost estimate as stated in the plan (used when capex/opex are not given separately)"),
        _P("capex", "Capital expenditure", "currency", "number", "financial", "Total estimated capital cost"),
        _P("opex_annual", "Annual operating expenditure", "currency", "number", "financial", "Total annual operating cost"),
        _P("equipment_cost", "Equipment cost (capital)", "currency", "number", "financial", "Capital cost of equipment"),
        _P("labour_cost_annual", "Annual labour cost", "currency", "number", "financial", "Annual wages and salaries"),
        _P("maintenance_cost_annual", "Annual maintenance cost", "currency", "number", "financial", "Annual maintenance"),
        _P("environmental_cost_annual", "Annual environmental management cost", "currency", "number", "financial", "Annual EMP cost"),
        _P("other_cost_annual", "Other annual costs", "currency", "number", "financial", "Other recurring costs"),
    ]
}

OPEX_COMPONENTS = ["labour_cost_annual", "maintenance_cost_annual", "environmental_cost_annual", "other_cost_annual"]


def get_parameter(key: str | None) -> Parameter | None:
    if not key:
        return None
    return CATALOGUE.get(key)


def catalogue_for_prompt() -> str:
    lines = []
    for p in CATALOGUE.values():
        lines.append(f"- {p.key} [{p.value_type}, {p.dimension}] — {p.label}: {p.description}")
    return "\n".join(lines)

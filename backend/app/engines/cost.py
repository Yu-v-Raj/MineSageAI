"""Deterministic cost and technical metrics. Missing costs are never treated as zero."""

from __future__ import annotations

from app.agents.schemas.cost import PlanCostEvaluation
from app.agents.schemas.plan import PlanProfile
from app.agents.schemas.preferences import EvaluationPreferences
from app.engines.parameters import CATALOGUE, OPEX_COMPONENTS


def annuity_factor(years: float, rate_pct: float) -> float:
    """Present-value factor for a constant annual amount paid at the end of each year."""
    if rate_pct == 0:
        return years
    r = rate_pct / 100
    return (1 - (1 + r) ** (-years)) / r


def _num(profile: PlanProfile, key: str) -> float | None:
    f = profile.field(key)
    if f is None or not f.usable:
        return None
    return f.normalized_value


def evaluate_plan_cost(profile: PlanProfile, prefs: EvaluationPreferences) -> PlanCostEvaluation:
    missing: list[str] = []
    notes: list[str] = []

    capex = _num(profile, "capex")
    if capex is None:
        missing.append(_missing_label(profile, "capex"))

    components = {k: _num(profile, k) for k in OPEX_COMPONENTS}
    opex = _num(profile, "opex_annual")
    derived = False
    if opex is None:
        if all(v is not None for v in components.values()):
            opex = sum(v for v in components.values() if v is not None)
            derived = True
            notes.append("Annual opex derived as the sum of labour, maintenance, environmental and other annual costs.")
        else:
            missing.append(_missing_label(profile, "opex_annual"))
            absent = [CATALOGUE[k].label for k, v in components.items() if v is None]
            notes.append("Annual opex could not be derived from components; missing: " + ", ".join(absent))

    factor = annuity_factor(prefs.horizon_years, prefs.discount_rate_pct)
    computed = capex + opex * factor if capex is not None and opex is not None else None
    stated_total = _num(profile, "total_project_cost")
    capacity = _num(profile, "annual_production_capacity")
    horizon_label = f"capex + annual opex over {prefs.horizon_years:g} years"

    use_stated = stated_total is not None and (prefs.cost_basis == "stated_total" or computed is None)
    if use_stated:
        total, basis, missing = stated_total, "stated_total", []
        years_for_unit_cost = _num(profile, "mine_life")
        if computed is None:
            notes.append("Total cost is the plan's own stated estimate (no complete capex/opex breakdown to cross-check).")
        elif abs(computed - stated_total) > 0.02 * max(computed, stated_total):
            notes.append(f"Ranked on the plan's stated estimate ({stated_total:,.0f}). Cross-check: {horizon_label} = "
                         f"{computed:,.0f}, which differs by more than 2% — the plan's total may cover a different period.")
    elif computed is not None:
        total, basis = computed, "computed"
        years_for_unit_cost = prefs.horizon_years
        if stated_total is not None and abs(computed - stated_total) > 0.02 * max(computed, stated_total):
            notes.append(f"Ranked on {horizon_label} ({computed:,.0f}); the plan's own stated estimate is "
                         f"{stated_total:,.0f} (differs by more than 2%).")
    else:
        total, basis, years_for_unit_cost = None, None, None
        missing.append(_missing_label(profile, "total_project_cost"))

    cost_per_tonne = None
    if total is not None and capacity and years_for_unit_cost:
        cost_per_tonne = total / (capacity * years_for_unit_cost)
    elif total is not None:
        notes.append("Cost per tonne unavailable: production capacity" + (" or mine life" if basis == "stated_total" else "") + " not stated.")

    water = _num(profile, "water_consumption")
    technical = {
        "annual_production_capacity_tpa": capacity,
        "mine_life_years": _num(profile, "mine_life"),
        "water_consumption_kld": water,
        "water_intensity_litres_per_tonne": (water * 1000 * 365 / capacity) if water is not None and capacity else None,
        "energy_requirement_kw": _num(profile, "energy_requirement"),
        "workforce_total": _num(profile, "workforce_total"),
        "lease_area_ha": _num(profile, "lease_area"),
        "mining_method": (profile.field("mining_method").value_text if profile.field("mining_method") and profile.field("mining_method").usable else None),  # type: ignore[union-attr]
    }
    breakdown = {
        "capex": capex,
        "equipment_cost": _num(profile, "equipment_cost"),
        "opex_annual": opex,
        **{k: v for k, v in components.items()},
        "opex_over_horizon": opex * factor if opex is not None else None,
    }
    return PlanCostEvaluation(
        plan_id=profile.plan_id,
        plan_name=profile.plan_name,
        currency=prefs.currency,
        horizon_years=prefs.horizon_years,
        capex=capex,
        opex_annual=opex,
        opex_derived_from_components=derived,
        total_cost=total,
        cost_basis=basis,
        stated_total_cost=stated_total,
        computed_total_cost=computed,
        cost_per_tonne=cost_per_tonne,
        breakdown=breakdown,
        technical_metrics=technical,
        complete=total is not None,
        missing_items=missing,
        notes=notes,
    )


def _missing_label(profile: PlanProfile, key: str) -> str:
    f = profile.field(key)
    label = CATALOGUE[key].label
    if f is None or f.status.value == "missing":
        return f"{label}: not stated in plan"
    return f"{label}: {f.status.value.replace('_', ' ')}{' — ' + f.note if f.note else ''}"

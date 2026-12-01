"""Deterministic detection of conflicting regulatory provisions."""

from __future__ import annotations

from collections import defaultdict

from app.agents.schemas.regulatory import ProvisionConflict, ProvisionRecord
from app.engines import units
from app.engines.compliance import normalize_threshold

_UPPER = {"lte", "lt"}
_LOWER = {"gte", "gt"}


def detect_conflicts(provisions: list[ProvisionRecord]) -> list[ProvisionConflict]:
    """Two approved provisions bounding the same parameter in the same direction with different thresholds conflict.

    Both stay in force (the stricter one decides the outcome), and the conflict is surfaced for human review.
    """
    groups: dict[tuple[str, str], list[tuple[ProvisionRecord, float]]] = defaultdict(list)
    for p in provisions:
        if p.requirement_type != "numeric_threshold" or not p.parameter_key or p.threshold_value is None:
            continue
        family = "upper" if p.comparator in _UPPER else "lower" if p.comparator in _LOWER else None
        if family is None:
            continue
        try:
            value = normalize_threshold(p.threshold_value, p.unit, p.parameter_key)
        except units.UnitError:
            continue
        groups[(p.parameter_key, family)].append((p, value))

    conflicts: list[ProvisionConflict] = []
    for (param, family), items in groups.items():
        values = {round(v, 9) for _, v in items}
        if len(items) < 2 or len(values) < 2:
            continue
        governing = min(items, key=lambda t: t[1]) if family == "upper" else max(items, key=lambda t: t[1])
        conflicts.append(
            ProvisionConflict(
                parameter_key=param,
                provision_ids=[p.id for p, _ in items],
                requirement_codes=[p.requirement_code for p, _ in items],
                description=(
                    f"{len(items)} active provisions set different {'upper' if family == 'upper' else 'lower'} limits for "
                    f"{param}: " + ", ".join(f"{p.requirement_code} ({v:g})" for p, v in items)
                    + f". The stricter limit ({governing[0].requirement_code}) governs; human review required."
                ),
                governing_provision_id=governing[0].id,
            )
        )
    return conflicts

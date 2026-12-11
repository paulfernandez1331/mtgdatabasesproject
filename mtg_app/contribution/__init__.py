"""Per-card category contribution magnitudes (Phase 1)."""

from .formula import (
    FORMULA_VERSION,
    card_contribution,
    diminish_factor,
    diminishing_sum,
    load_weights,
    score_category_rows,
)

__all__ = [
    "FORMULA_VERSION",
    "card_contribution",
    "diminish_factor",
    "diminishing_sum",
    "load_weights",
    "score_category_rows",
]

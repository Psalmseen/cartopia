"""Implicit-feedback matrix factorisation (alternating least squares, Hu et al. 2008), the
method behind "shoppers like you" (plan §5.2, tier T3)."""

import numpy as np

# One row of the interaction matrix: the other side's index -> how strong the interaction was.
Rows = list[dict[int, float]]


def _solve(rows: Rows, fixed: np.ndarray, reg: float, alpha: float) -> np.ndarray:
    factors = fixed.shape[1]
    base = fixed.T @ fixed + reg * np.eye(factors)
    out = np.zeros((len(rows), factors))
    for i, row in enumerate(rows):
        if not row:
            continue
        index = np.fromiter(row.keys(), dtype=int)
        extra = alpha * np.fromiter(row.values(), dtype=float)  # confidence above 1
        seen = fixed[index]
        out[i] = np.linalg.solve(base + (seen.T * extra) @ seen, seen.T @ (1 + extra))
    return out


def factorize(
    users: Rows,
    n_items: int,
    *,
    max_factors: int = 32,
    iterations: int = 12,
    reg: float = 3.0,
    alpha: float = 10.0,
    seed: int = 7,
) -> tuple[np.ndarray, np.ndarray]:
    """User and item factors; `users[u] @ items.T` predicts how much user `u` would like each
    item (about 1 for things like what they've engaged with, about 0 otherwise)."""
    # Few factors for little data: with as many as there are products the model would just
    # memorise who saw what, and never suggest anything new.
    factors = max(1, min(max_factors, min(len(users), n_items) // 4))
    items: Rows = [{} for _ in range(n_items)]
    for u, row in enumerate(users):
        for i, weight in row.items():
            items[i][u] = weight
    item_factors = np.random.default_rng(seed).normal(0, 0.1, (n_items, factors))
    user_factors = np.zeros((len(users), factors))
    for _ in range(iterations):
        user_factors = _solve(users, item_factors, reg, alpha)
        item_factors = _solve(items, user_factors, reg, alpha)
    return user_factors, item_factors

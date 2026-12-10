from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

Pair = tuple[int, int]


def _components(edges: Iterable[Pair]) -> list[tuple[tuple[int, ...], tuple[int, ...]]]:
    base: dict[int, list[int]] = {}
    target: dict[int, list[int]] = {}
    for left, right in edges:
        base.setdefault(left, []).append(right)
        target.setdefault(right, []).append(left)

    components = []
    seen_base: set[int] = set()
    seen_target: set[int] = set()
    for start in sorted(base):
        if start in seen_base:
            continue
        rows = [start]
        columns: list[int] = []
        seen_base.add(start)
        for left in rows:
            for right in base[left]:
                if right in seen_target:
                    continue
                columns.append(right)
                seen_target.add(right)
                for neighbor in target[right]:
                    if neighbor not in seen_base:
                        rows.append(neighbor)
                        seen_base.add(neighbor)
        components.append((tuple(sorted(rows)), tuple(sorted(columns))))
    return components


def _maximum_weight_assignment(
    base: tuple[int, ...],
    target: tuple[int, ...],
    weights: Mapping[Pair, float],
    *,
    excluded: Pair | None = None,
) -> tuple[Pair, ...]:
    """Rectangular Hungarian minimization with one zero-cost dummy column per row."""
    if not base or not target:
        return ()
    transposed = len(base) > len(target)
    rows, columns = (target, base) if transposed else (base, target)
    n, real_columns = len(rows), len(columns)
    m = real_columns + n
    row_potential = [0.0] * (n + 1)
    col_potential = [0.0] * (m + 1)
    owner = [0] * (m + 1)
    previous = [0] * (m + 1)

    def pair(row: int, column: int) -> Pair:
        a, b = rows[row - 1], columns[column - 1]
        return (b, a) if transposed else (a, b)

    for row in range(1, n + 1):
        owner[0] = row
        column = 0
        slack = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[column] = True
            current = owner[column]
            delta, next_column = float("inf"), 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                if j <= real_columns:
                    edge = pair(current, j)
                    weight = None if edge == excluded else weights.get(edge)
                    cost = 1.0 if weight is None else -weight
                else:
                    cost = 0.0
                reduced = cost - row_potential[current] - col_potential[j]
                if reduced < slack[j]:
                    slack[j], previous[j] = reduced, column
                if slack[j] < delta:
                    delta, next_column = slack[j], j
            for j in range(m + 1):
                if used[j]:
                    row_potential[owner[j]] += delta
                    col_potential[j] -= delta
                else:
                    slack[j] -= delta
            column = next_column
            if owner[column] == 0:
                break
        while column:
            predecessor = previous[column]
            owner[column] = owner[predecessor]
            column = predecessor

    return tuple(sorted(pair(owner[j], j) for j in range(1, real_columns + 1) if owner[j]))


def _inversions(target_indices: Sequence[int]) -> set[int]:
    result: set[int] = set()
    upper = -1
    for index in target_indices:
        if index < upper:
            result.add(index)
        upper = max(upper, index)
    lower = upper + 1
    for index in reversed(target_indices):
        if index > lower:
            result.add(index)
        lower = min(lower, index)
    return result

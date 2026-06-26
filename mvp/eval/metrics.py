"""Compute evaluation metrics from per-case results."""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from app.models.audit import Violation


@dataclass
class CaseResult:
    case_id: str
    expected_outcome: str          # violation | compliant | suspicious
    expected_type: str             # off_label_use | ... | none
    predicted: list[Violation] = field(default_factory=list)
    duration_ms: float = 0.0
    error: str | None = None


@dataclass
class TypeStats:
    total: int = 0
    type_hit: int = 0       # expected type appeared in predictions
    any_hit: int = 0        # ≥1 violation predicted (type may differ)
    miss: int = 0           # no violation predicted

    @property
    def type_recall(self) -> float:
        return self.type_hit / self.total if self.total else 0.0

    @property
    def any_recall(self) -> float:
        return self.any_hit / self.total if self.total else 0.0


@dataclass
class Metrics:
    total: int = 0
    binary_tp: int = 0  # has expected violation & predicted ≥1
    binary_fp: int = 0  # no expected violation & predicted ≥1
    binary_fn: int = 0  # has expected violation & predicted 0
    binary_tn: int = 0  # no expected violation & predicted 0
    type_tp: int = 0    # expected type matched
    by_type: dict[str, TypeStats] = field(default_factory=lambda: defaultdict(TypeStats))
    durations_ms: list[float] = field(default_factory=list)
    errors: int = 0
    false_positives: list[CaseResult] = field(default_factory=list)
    false_negatives: list[CaseResult] = field(default_factory=list)
    type_misses: list[CaseResult] = field(default_factory=list)

    @property
    def binary_precision(self) -> float:
        d = self.binary_tp + self.binary_fp
        return self.binary_tp / d if d else 0.0

    @property
    def binary_recall(self) -> float:
        d = self.binary_tp + self.binary_fn
        return self.binary_tp / d if d else 0.0

    @property
    def binary_f1(self) -> float:
        p, r = self.binary_precision, self.binary_recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    @property
    def type_recall(self) -> float:
        positive_total = self.binary_tp + self.binary_fn
        return self.type_tp / positive_total if positive_total else 0.0

    @property
    def specificity(self) -> float:
        """合规用例被正确放行的比例 = TN/(TN+FP)。阴性集上 = 1 − 误报率。"""
        d = self.binary_tn + self.binary_fp
        return self.binary_tn / d if d else 0.0

    @property
    def fp_rate(self) -> float:
        """误报率 = FP/(TN+FP)，即合规用例被误判为违规的占比。"""
        d = self.binary_tn + self.binary_fp
        return self.binary_fp / d if d else 0.0

    @property
    def negatives_total(self) -> int:
        return self.binary_tn + self.binary_fp

    @property
    def positives_total(self) -> int:
        return self.binary_tp + self.binary_fn

    @property
    def p50_ms(self) -> float:
        return statistics.median(self.durations_ms) if self.durations_ms else 0.0

    @property
    def p95_ms(self) -> float:
        if not self.durations_ms:
            return 0.0
        s = sorted(self.durations_ms)
        idx = max(0, int(len(s) * 0.95) - 1)
        return s[idx]


def compute(results: list[CaseResult]) -> Metrics:
    m = Metrics(total=len(results))

    for r in results:
        if r.error:
            m.errors += 1
            continue
        m.durations_ms.append(r.duration_ms)

        expected_violation = r.expected_outcome != "compliant"
        has_prediction = len(r.predicted) > 0
        predicted_types = {v.type for v in r.predicted}

        if expected_violation:
            stats = m.by_type[r.expected_type]
            stats.total += 1
            if has_prediction:
                m.binary_tp += 1
                stats.any_hit += 1
                if r.expected_type in predicted_types:
                    m.type_tp += 1
                    stats.type_hit += 1
                else:
                    m.type_misses.append(r)
            else:
                m.binary_fn += 1
                stats.miss += 1
                m.false_negatives.append(r)
        else:
            if has_prediction:
                m.binary_fp += 1
                m.false_positives.append(r)
            else:
                m.binary_tn += 1

    return m

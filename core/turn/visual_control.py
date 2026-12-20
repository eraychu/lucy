"""Bounded visual feedback, driven by a model-specified policy over measured landmarks."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    target: str
    offset: int
    lead: int

    @classmethod
    def parse(cls, values, targets):
        target = values["target"]
        offset, lead = values["offset"], values["lead"]
        if (target not in targets or type(offset) is not int or type(lead) is not int
                or abs(offset) > 120 or not 0 <= lead <= 20):
            raise ValueError("Geçersiz hedef, sapma veya öngörü")
        return cls(target, offset, lead)


class AxisControl:
    """Choose a signed step toward a projected relative position. A missing sample breaks velocity history."""

    def __init__(self, reference, closing, departing, step, axis=1):
        if axis not in (0, 1):
            raise ValueError("Geçersiz eksen")
        self.reference = reference
        self.closing = closing
        self.alternative = None
        self.departing = departing
        self.step = step
        self.axis = axis
        self.previous = {}
        self.losses = self.recoveries = 0
        self.lost = False

    def decide(self, points, *, closing=None):
        previous, self.previous = self.previous, dict(points)
        if "self" not in points or self.reference not in points:
            self.previous = {}
            self.losses += 1
            self.lost = True
            return 0
        if self.lost:
            self.recoveries += 1
            self.lost = False
        axis = self.axis
        other = 1 - axis

        def distance(sample):
            return abs(sample[self.reference][other] - sample["self"][other])

        away = self.reference in previous and "self" in previous and distance(points) > distance(previous)
        rule = self.departing if away else (closing or self.closing)
        if rule.target not in points:
            return 0
        y = points[rule.target][axis]
        velocity = y - previous.get(rule.target, points[rule.target])[axis]
        error = y + velocity * rule.lead + rule.offset - points["self"][axis]
        if abs(error) <= self.step / 2:
            return 0
        return 1 if error > 0 else -1

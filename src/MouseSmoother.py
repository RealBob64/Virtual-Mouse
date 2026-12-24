"""Steadies the 21 hand landmarks that MediaPipe reports, frame to frame.

MediaPipe re-estimates every landmark on every frame, so even a hand that is held still
makes the points shiver (worst for a curled, mouse-style grip where fingers hide each
other). This runs a 1-Euro filter on every coordinate of every landmark: heavy smoothing
while the hand is still, almost none while it moves quickly, so the shaking goes away
without adding visible lag.
"""
from MouseController import _OneEuro


class LandmarkSmoother:
    GAP_SECONDS = 0.4          # no hand for this long -> forget the old positions

    def __init__(self, min_cutoff=1.0, beta=10.0, count=21):
        self.filters = [[_OneEuro(min_cutoff, beta) for _ in range(3)] for _ in range(count)]

    def reset(self):
        for trio in self.filters:
            for f in trio:
                f.reset()

    def smooth(self, landmarks, now):
        """landmarks: [(x, y, z)] * 21  ->  the same list, steadied."""
        return [tuple(f(v, now) for f, v in zip(trio, point))
                for trio, point in zip(self.filters, landmarks)]

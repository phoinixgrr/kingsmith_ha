"""Calorie estimate for walking and running on a level belt.

The pad does not report calories in anything we could verify, so they are estimated with the ACSM equations for
level ground:

    walking  VO2 [ml/kg/min] = 3.5 + 0.1 * speed [m/min]
    running  VO2 [ml/kg/min] = 3.5 + 0.2 * speed [m/min]
    energy [kcal/min] = VO2 * weight [kg] / 200

(about 5 kcal per litre of oxygen). The walking equation holds up to about 6 km/h and the running one from about
8 km/h, so between the two the result moves smoothly from one to the other instead of jumping. It is a gross
figure, resting metabolism included, as most treadmill displays show it. It is an estimate and depends on the body
weight that is configured.
"""

from __future__ import annotations

WALKING_UP_TO_KMH = 6.0
RUNNING_FROM_KMH = 8.0


def kcal_per_minute(speed_kmh: float, weight_kg: float) -> float:
    """Energy use at ``speed_kmh`` for a person of ``weight_kg``."""
    metres_per_minute = speed_kmh * 1000 / 60
    walking = 3.5 + 0.1 * metres_per_minute
    running = 3.5 + 0.2 * metres_per_minute
    if speed_kmh <= WALKING_UP_TO_KMH:
        vo2 = walking
    elif speed_kmh >= RUNNING_FROM_KMH:
        vo2 = running
    else:
        share = (speed_kmh - WALKING_UP_TO_KMH) / (RUNNING_FROM_KMH - WALKING_UP_TO_KMH)
        vo2 = walking * (1 - share) + running * share
    return vo2 * weight_kg / 200

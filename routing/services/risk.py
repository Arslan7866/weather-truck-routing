"""Weather risk classification and load-weight escalation rules.

Thresholds follow the assessment table exactly:

    Condition   Low          Moderate     High         Severe        No Travel
    Wind        < 25 mph     25-34        35-44        45-54         >= 55 mph
    Rain        < 0.10 in/h  0.10-0.25    0.25-0.50    0.50-1.00     > 1.00
    Snow        < 0.5 in/h   0.5-1.0      1.0-2.0      2.0-3.0       > 3.0

Load rules:
    wind >= 55 mph                          -> No Travel for any load
    45 <= wind < 55 mph and load > 30,000   -> No Travel
    35 <= wind < 45 mph and load > 40,000   -> Severe (never downgrades)
"""
from __future__ import annotations

from typing import Dict, List, Optional

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = 1, 2, 3, 4, 5

RISK_LABELS: Dict[int, str] = {
    LOW: "Low",
    MODERATE: "Moderate",
    HIGH: "High",
    SEVERE: "Severe",
    NO_TRAVEL: "No Travel",
}

RISK_KEYS: Dict[int, str] = {
    LOW: "low",
    MODERATE: "moderate",
    HIGH: "high",
    SEVERE: "severe",
    NO_TRAVEL: "no_travel",
}

HEAVY_LOAD_LBS = 30000
VERY_HEAVY_LOAD_LBS = 40000


def wind_risk(wind_mph: float) -> int:
    if wind_mph < 25:
        return LOW
    if wind_mph < 35:
        return MODERATE
    if wind_mph < 45:
        return HIGH
    if wind_mph < 55:
        return SEVERE
    return NO_TRAVEL


def rain_risk(rain_in_hr: float) -> int:
    if rain_in_hr < 0.10:
        return LOW
    if rain_in_hr <= 0.25:
        return MODERATE
    if rain_in_hr <= 0.50:
        return HIGH
    if rain_in_hr <= 1.00:
        return SEVERE
    return NO_TRAVEL


def snow_risk(snow_in_hr: float) -> int:
    if snow_in_hr < 0.5:
        return LOW
    if snow_in_hr <= 1.0:
        return MODERATE
    if snow_in_hr <= 2.0:
        return HIGH
    if snow_in_hr <= 3.0:
        return SEVERE
    return NO_TRAVEL


def _fmt(value: float) -> str:
    return f"{value:,.0f}"


def classify_checkpoint(
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_weight_lbs: float,
    wind_gust_mph: Optional[float] = None,
) -> Dict:
    """Classify one checkpoint and apply the load-weight escalation rules.

    Sustained wind (10 m) drives the wind thresholds. Gusts are reported for
    context but do not change the classification, so the rules stay exactly as
    written in the specification.
    """
    wind_mph = max(0.0, float(wind_mph or 0.0))
    rain_in_hr = max(0.0, float(rain_in_hr or 0.0))
    snow_in_hr = max(0.0, float(snow_in_hr or 0.0))

    w = wind_risk(wind_mph)
    r = rain_risk(rain_in_hr)
    s = snow_risk(snow_in_hr)
    base = max(w, r, s)

    reasons: List[str] = []
    if w > LOW:
        reasons.append(f"Wind {wind_mph:.1f} mph is {RISK_LABELS[w]} risk")
    if r > LOW:
        reasons.append(f"Rain {rain_in_hr:.2f} in/hr is {RISK_LABELS[r]} risk")
    if s > LOW:
        reasons.append(f"Snow {snow_in_hr:.2f} in/hr is {RISK_LABELS[s]} risk")
    if not reasons:
        reasons.append("Wind, rain and snow are all within Low limits")

    final = base
    escalated = False

    if wind_mph >= 55:
        reasons.append("Wind at or above 55 mph: No Travel for any load")
        final = NO_TRAVEL
    elif 45 <= wind_mph < 55 and load_weight_lbs > HEAVY_LOAD_LBS:
        if base < NO_TRAVEL:
            escalated = True
            reasons.append(
                f"Load rule: wind {wind_mph:.1f} mph (45-54) with {_fmt(load_weight_lbs)} lb "
                f"(over 30,000 lb) raises risk from {RISK_LABELS[base]} to No Travel"
            )
        final = NO_TRAVEL
    elif 35 <= wind_mph < 45 and load_weight_lbs > VERY_HEAVY_LOAD_LBS:
        if base < SEVERE:
            escalated = True
            reasons.append(
                f"Load rule: wind {wind_mph:.1f} mph (35-44) with {_fmt(load_weight_lbs)} lb "
                f"(over 40,000 lb) raises risk from {RISK_LABELS[base]} to Severe"
            )
        final = max(base, SEVERE)

    return {
        "wind_risk": RISK_LABELS[w],
        "rain_risk": RISK_LABELS[r],
        "snow_risk": RISK_LABELS[s],
        "base_risk": RISK_LABELS[base],
        "base_risk_score": base,
        "risk": RISK_LABELS[final],
        "risk_score": final,
        "load_escalated": escalated,
        "risk_reasons": reasons,
    }


def heatmap_risk_score(
    wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_weight_lbs: float
) -> int:
    return classify_checkpoint(wind_mph, rain_in_hr, snow_in_hr, load_weight_lbs)["risk_score"]

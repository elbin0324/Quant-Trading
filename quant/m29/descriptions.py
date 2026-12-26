"""Compact definitions for the structural terms in exported SPY forecasts."""

DESCRIPTIONS = {
    "z_room": "Headroom toward resistance minus headroom down to support. Distances saturate at six current minute ranges.",
    "z_defense": "Strongest nearby support weight less strongest resistance weight. Distance, family count and defense quality affect weights.",
    "z_memory": "Evidence of the preceding defense at the focal zone, signed by approach side and reduced with age and distance.",
    "z_fatigue": "Weakening of two consecutive same-side defenses, signed toward a possible breach.",
    "z_rejection": "Signed recent bounce quality, including an incomplete bounce if the latest close remains on the approach side.",
    "z_breakout": "Signed recent breach quality, including incomplete attempts when the close passes the center.",
    "z_acceptance": "Signed persistence beyond a break, based on closes, distance across the level and elapsed time.",
    "z_pullback": "Retreat from the best close after a breach, signed toward the broken side while price is still beyond the center.",
    "z_retest": "Resolved hold or failed retest after a breach, signed toward the actual departure.",
    "z_interaction": "The current response multiplied by evidence from the preceding defense.",
    "z_contact": "Proximity to the focal center on a scale of two current minute ranges.",
    "z_strength": "Strength of the latest or ongoing visit from speed, close location, body, activity and clearance.",
    "z_freshness": "One during a visit, then exponential decay over six minutes.",
    "z_repeat": "Completed visits before this response, divided by four and capped at one. Idle states have zero.",
    "z_cluster": "Distinct families beyond the first, divided by three and capped at one.",
    "support": "Nearest mapped center with its whole band below spot. Zero means none.",
    "resistance": "Nearest mapped center with its whole band above spot. Zero means none.",
    "pivot": "Center selected by proximity, response recency and number of level families.",
    "tests": "Earlier completed visits to the focal center at the latest arrival. An idle reset leaves this field at zero.",
    "event_age": "Minutes since the last response. Zero while a visit is active and minus one if idle.",
    "prior_trend": "Difference in evidence between two preceding defenses approached from the same side.",
    "prior_quality": "Previous visit evidence combines departure quality and subsequent expansion before the next visit.",
    "prior_move": "Best favorable closing distance after the last visit, in frozen separation units.",
    "adverse": "Farthest intravisit penetration beyond the center relative to the approach side, in separation units.",
    "push": "Close location within the current visit range, from minus one at the low to one at the high.",
    "activity": "Mean minute volume relative to each preceding 20-minute baseline, capped at four per minute.",
    "score_geometry": "Contribution of room, defense, proximity, clustering and trend with proximity, in dollars per share.",
    "score_response": "Other direct and activity-dependent response terms, in dollars per share.",
    "score_memory": "Contribution of memory, fatigue, repeat count, interaction and trend with repeat count, in dollars per share.",
    "score_joint": "Forecast interactions between recent responses and market context, in dollars per share.",
    "score_zones": "Sum of geometry, response, memory and joint contributions. Already included in the annual model score.",
}
for key in ("breakout", "rejection", "acceptance", "pullback", "retest"):
    DESCRIPTIONS["z_active_" + key] = f"Signed {key} multiplied by five-minute log relative volume."
for key in ("contact", "strength", "repeat"):
    DESCRIPTIONS["z_trend_" + key] = (
        f"Focal {key} multiplied by a bounded blend of session return and distance from VWAP."
    )
for key in ("rejection", "breakout", "retest"):
    DESCRIPTIONS["j_term_" + key] = (
        f"Signed {key} multiplied by the prior volatility term structure."
    )
    DESCRIPTIONS["j_noise_" + key] = (
        f"Signed {key} multiplied by absolute distance from the usual intraday range."
    )

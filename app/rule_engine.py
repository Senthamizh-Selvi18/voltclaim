"""
VoltClaim rule engine — the core compensation logic.

Multi-state design
-------------------
Every Indian state has its own electricity regulator and its own version
of these restoration-time/compensation rules (TNERC's DSOP Regulations
are Tamil Nadu's specific version). This engine is structured so a new
state is just a new entry in STATE_RULES — but **only Tamil Nadu is
actually populated with real, verified figures** (TNERC DSOP Regulations,
2004, amended upto 31-03-2024). Adding another state means researching
and verifying that state's actual regulation, not guessing plausible
numbers — using invented figures would misstate a legal entitlement,
which is worse than refusing to calculate at all. Calling
calculate_compensation() with an unconfigured state raises
UnsupportedStateError rather than silently falling back to Tamil Nadu's
numbers (which would be simply wrong for a different state) or a guess.

"Not Sure" fault-type handling (unchanged from earlier versions)
-------------------------------------------------------------------
If the consumer (or the automatic classifier) can't pin down the fault
type, we do NOT silently guess. Instead we compute compensation for
every fault type at the given area/duration and return the min-max
range, flagging needsManualReview so a human confirms the real fault
type before a claim is ever filed.
"""

import math

from app.models import FaultType, AreaType


class UnsupportedStateError(ValueError):
    """Raised when calculate_compensation() is asked for a state that
    isn't in STATE_RULES yet — deliberately loud rather than silently
    using the wrong state's numbers."""
    def __init__(self, state: str):
        self.state = state
        configured = ", ".join(STATE_RULES.keys())
        super().__init__(
            f"'{state}' has no verified compensation rules configured yet. "
            f"Currently configured: {configured}. Add a real, verified "
            f"entry to STATE_RULES in app/rule_engine.py before using this "
            f"state — do not estimate or reuse another state's figures."
        )


STATE_RULES = {
    "tamil_nadu": {
        "citation": (
            "Tamil Nadu Electricity Distribution Standards of Performance "
            "(DSOP) Regulations, 2004, amended upto 31-03-2024 "
            "(Notification TNERC/DSOP/SPR 9/1-13, dated 26.12.2023, "
            "effective 21-02-2024)."
        ),
        "restoration_hours": {
            FaultType.ht_supply_failure: {
                AreaType.corporation: 1, AreaType.urban: 3, AreaType.municipality: 6, AreaType.rural: 12,
            },
            FaultType.transformer_lt_pillar: {
                AreaType.corporation: 2, AreaType.urban: 4, AreaType.municipality: 6, AreaType.rural: 12,
            },
            FaultType.distribution_transformer: {
                AreaType.corporation: 24, AreaType.urban: 48, AreaType.municipality: 48, AreaType.rural: 48,
            },
            FaultType.individual: {
                AreaType.corporation: 3, AreaType.urban: 9, AreaType.municipality: 12, AreaType.rural: 24,
            },
        },
        "rate_per_block": 100,      # Rs. per block
        "block_size_hours": 6,
        "max_compensation": 2000,   # Rs. cap
    },
    # -- Add more states here ONLY once their real regulation has been
    # researched and verified. Example skeleton (deliberately left
    # unpopulated so it can never be used by accident):
    #
    # "karnataka": {
    #     "citation": "KERC [Standards of Performance] Regulations, <year> — VERIFY BEFORE USE",
    #     "restoration_hours": {...},   # <- fill in from the real regulation
    #     "rate_per_block": None,        # <- fill in from the real regulation
    #     "block_size_hours": None,
    #     "max_compensation": None,
    # },
}

CLASSIFIABLE_FAULT_TYPES = [
    FaultType.ht_supply_failure,
    FaultType.transformer_lt_pillar,
    FaultType.distribution_transformer,
    FaultType.individual,
]

DEFAULT_STATE = "tamil_nadu"


def _compute_for_known_fault(rules: dict, fault_type: FaultType, area_type: AreaType, outage_hours: float) -> dict:
    standard_hours = rules["restoration_hours"][fault_type][area_type]
    delay_hours = max(0.0, outage_hours - standard_hours)

    if delay_hours <= 0:
        return {"standardHours": standard_hours, "delayHours": 0, "compensationAmount": 0, "blocks": 0}

    blocks = math.ceil(delay_hours / rules["block_size_hours"])
    compensation = min(blocks * rules["rate_per_block"], rules["max_compensation"])
    return {"standardHours": standard_hours, "delayHours": delay_hours, "compensationAmount": compensation, "blocks": blocks}


def calculate_compensation(fault_type: FaultType, area_type: AreaType, outage_hours: float, state: str = DEFAULT_STATE) -> dict:
    if state not in STATE_RULES:
        raise UnsupportedStateError(state)
    rules = STATE_RULES[state]

    if fault_type != FaultType.not_sure:
        result = _compute_for_known_fault(rules, fault_type, area_type, outage_hours)
        result["needsManualReview"] = False
        result["possibleRange"] = None
        return result

    outcomes = [_compute_for_known_fault(rules, ft, area_type, outage_hours) for ft in CLASSIFIABLE_FAULT_TYPES]
    amounts = [o["compensationAmount"] for o in outcomes]

    return {
        "standardHours": None,
        "delayHours": None,
        "compensationAmount": None,
        "blocks": None,
        "needsManualReview": True,
        "possibleRange": {"minCompensation": min(amounts), "maxCompensation": max(amounts)},
    }

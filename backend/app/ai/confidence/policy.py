"""Centralized provisional policy bounds for Phase 7 matching & confirmation.

PRD Section 12.5 states that final confidence thresholds must be calibrated from
real-store labeled evaluation datasets rather than guessed universal numbers (e.g. 0.8/0.9).
All provisional uncalibrated matching bounds are therefore isolated here with
`IS_THRESHOLD_CALIBRATED = False` so calibration updates require zero service refactoring.
"""

IS_THRESHOLD_CALIBRATED = False
CALIBRATION_POLICY_NOTE = (
    "Provisional uncalibrated matching bounds pending real-store Yogyakarta labeled "
    "audio evaluation (PRD Section 12.5). Human confirmation remains mandatory."
)

# Minimum uncalibrated similarity score to surface a candidate product for cashier review
PROVISIONAL_CANDIDATE_MIN_SCORE = 0.58

# Minimum uncalibrated similarity score to treat a single fuzzy candidate as top match
# (Note: ConfidenceEvaluator still flags fuzzy matches as NEEDS_CONFIRMATION!)
PROVISIONAL_FUZZY_SINGLE_MIN_SCORE = 0.80

# Minimum score lead over the runner-up candidate; closer candidates become AMBIGUOUS
PROVISIONAL_AMBIGUITY_SCORE_MARGIN = 0.08

# Minimum per-token similarity for a mention token to count as aligned with a catalog token
PROVISIONAL_TOKEN_MATCH_MIN_RATIO = 0.74

# Maximum ranked candidates returned per item for cashier disambiguation UI
MAX_MATCH_CANDIDATES = 5

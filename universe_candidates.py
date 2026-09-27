from universe_baseline import analyze_universe


# ==========================================
# CANDIDATE ENGINE CONFIGURATION
# ==========================================

# These thresholds are intentionally
# conservative and diagnostic-only.

MIN_VOLUME_24H = 100_000

MIN_ABS_MOVE_1H = 0.50

MOVE_RATIO_WATCH = 2.0
MOVE_RATIO_CANDIDATE = 3.0

VOLUME_RATIO_WATCH = 1.25
VOLUME_RATIO_CANDIDATE = 1.50


# ==========================================
# QUALITY GATE
# ==========================================

def passes_quality_gate(result):

    if not result["ready"]:
        return False, "baseline warming"

    if result["price"] is None:
        return False, "missing price"

    if result["price"] <= 0:
        return False, "invalid price"

    if result["volume_24h"] is None:
        return False, "missing volume"

    if result["volume_24h"] < MIN_VOLUME_24H:
        return False, "insufficient volume"

    if result["move_1h"] is None:
        return False, "missing 1h movement"

    return True, "quality gate passed"


# ==========================================
# CANDIDATE CLASSIFICATION
# ==========================================

def classify_candidate(result):

    passed, quality_reason = passes_quality_gate(
        result
    )

    if not passed:

        return {
            **result,
            "candidate_state": "IGNORE",
            "candidate_score": 0.0,
            "candidate_reason": quality_reason,
        }

    move_ratio = result["move_1h_ratio"]
    volume_ratio = result["volume_ratio"]

    abs_move_1h = abs(
        result["move_1h"]
    )

    score = 0.0
    reasons = []

    # --------------------------------------
    # RELATIVE PRICE ABNORMALITY
    # --------------------------------------

    if move_ratio is not None:

        score += move_ratio

        if move_ratio >= MOVE_RATIO_CANDIDATE:

            reasons.append(
                f"1h movement {move_ratio:.2f}x baseline"
            )

        elif move_ratio >= MOVE_RATIO_WATCH:

            reasons.append(
                f"1h movement elevated "
                f"({move_ratio:.2f}x baseline)"
            )

    # --------------------------------------
    # RELATIVE VOLUME ABNORMALITY
    # --------------------------------------

    if volume_ratio is not None:

        score += volume_ratio

        if volume_ratio >= VOLUME_RATIO_CANDIDATE:

            reasons.append(
                f"volume {volume_ratio:.2f}x baseline"
            )

        elif volume_ratio >= VOLUME_RATIO_WATCH:

            reasons.append(
                f"volume elevated "
                f"({volume_ratio:.2f}x baseline)"
            )

    # --------------------------------------
    # ABSOLUTE MOVEMENT SANITY CHECK
    # --------------------------------------

    meaningful_move = (
        abs_move_1h >= MIN_ABS_MOVE_1H
    )

    # --------------------------------------
    # CLASSIFICATION
    # --------------------------------------

    strong_relative_move = (
        move_ratio is not None
        and move_ratio >= MOVE_RATIO_CANDIDATE
    )

    strong_volume_change = (
        volume_ratio is not None
        and volume_ratio >= VOLUME_RATIO_CANDIDATE
    )

    elevated_relative_move = (
        move_ratio is not None
        and move_ratio >= MOVE_RATIO_WATCH
    )

    elevated_volume = (
        volume_ratio is not None
        and volume_ratio >= VOLUME_RATIO_WATCH
    )

    if (
        meaningful_move
        and strong_relative_move
        and strong_volume_change
    ):

        state = "CANDIDATE"

    elif (
        meaningful_move
        and (
            elevated_relative_move
            or elevated_volume
        )
    ):

        state = "WATCH"

    else:

        state = "NORMAL"

    if not reasons:
        reasons.append("within normal baseline")

    return {
        **result,
        "candidate_state": state,
        "candidate_score": score,
        "candidate_reason": ", ".join(reasons),
    }


# ==========================================
# UNIVERSE PROCESSING
# ==========================================

def generate_candidates():

    baseline_results = analyze_universe()

    results = []

    for result in baseline_results:

        try:

            classified = classify_candidate(
                result
            )

            results.append(classified)

        except Exception as error:

            print(
                f"WARNING: candidate analysis "
                f"failed for "
                f"{result.get('coin_id', 'UNKNOWN')}: "
                f"{error}"
            )

    return results


# ==========================================
# DISPLAY
# ==========================================

def format_pct(value):

    if value is None:
        return "N/A"

    return f"{value:+.2f}%"


def format_ratio(value):

    if value is None:
        return "N/A"

    return f"{value:.2f}x"


def display_candidates(results):

    ready = [
        result
        for result in results
        if result["ready"]
    ]

    interesting = [
        result
        for result in ready
        if result["candidate_state"]
        in ("WATCH", "CANDIDATE")
    ]

    interesting.sort(
        key=lambda result:
            result["candidate_score"],
        reverse=True
    )

    print()
    print("=" * 120)
    print("SENTINEL UNIVERSE CANDIDATE ENGINE")
    print("=" * 120)

    print()
    print(
        f"Coins analyzed: {len(results)}"
    )

    print(
        f"Baseline ready: {len(ready)}"
    )

    print(
        f"Interesting markets: "
        f"{len(interesting)}"
    )

    print()

    if not interesting:

        print(
            "No WATCH or CANDIDATE markets "
            "currently detected."
        )

        print()
        print(
            "This is expected while universe "
            "baselines are warming."
        )

        print("=" * 120)

        return

    print(
        f"{'SYM':<10}"
        f"{'STATE':<12}"
        f"{'1H':>10}"
        f"{'1H RATIO':>12}"
        f"{'VOL RATIO':>12}"
        f"{'SCORE':>10}  "
        f"REASON"
    )

    print("-" * 120)

    for result in interesting[:50]:

        print(
            f"{result['symbol']:<10}"
            f"{result['candidate_state']:<12}"
            f"{format_pct(result['move_1h']):>10}"
            f"{format_ratio(result['move_1h_ratio']):>12}"
            f"{format_ratio(result['volume_ratio']):>12}"
            f"{result['candidate_score']:>10.2f}  "
            f"{result['candidate_reason']}"
        )

    print()
    print("=" * 120)

    print(
        "Diagnostic only — candidate status does "
        "not trigger Sentinel alerts or trades."
    )

    print("=" * 120)


# ==========================================
# MAIN
# ==========================================

def main():

    results = generate_candidates()

    display_candidates(results)


if __name__ == "__main__":
    main()
from router.scoring import (compute_score, freshness_points,
                            speed_points, stability_points,
                            state_for_score)


def test_perfect_provider_scores_100():
    score, parts = compute_score(
        success_rate=1.0, avg_latency_s=0.5, target_latency_s=1.5,
        seconds_since_last_success=5.0, probe_interval_s=30.0,
        state_changes_last_hour=0)
    assert score == 100.0
    assert parts == {"success": 50.0, "speed": 30.0,
                     "freshness": 10.0, "stability": 10.0}


def test_no_calls_scores_zero_on_success():
    score, parts = compute_score(
        success_rate=None, avg_latency_s=None, target_latency_s=1.5,
        seconds_since_last_success=None, probe_interval_s=30.0,
        state_changes_last_hour=0)
    assert parts["success"] == 0.0
    assert parts["speed"] == 0.0
    assert parts["freshness"] == 0.0
    assert score == 10.0  # stability only


def test_half_success_rate_gives_half_success_points():
    _score, parts = compute_score(
        success_rate=0.5, avg_latency_s=1.5, target_latency_s=1.5,
        seconds_since_last_success=0.0, probe_interval_s=30.0,
        state_changes_last_hour=0)
    assert parts["success"] == 25.0


def test_speed_full_at_target_zero_at_four_times():
    assert speed_points(1.5, 1.5) == 30.0
    assert speed_points(6.0, 1.5) == 0.0
    assert speed_points(9.0, 1.5) == 0.0
    # halfway between target and 4x target gives half the points
    assert speed_points(3.75, 1.5) == 15.0
    assert speed_points(None, 1.5) == 0.0


def test_freshness_decays_after_one_interval():
    assert freshness_points(30.0, 30.0) == 10.0
    assert freshness_points(300.0, 30.0) == 0.0
    middle = freshness_points(165.0, 30.0)
    assert 0.0 < middle < 10.0
    assert freshness_points(None, 30.0) == 0.0


def test_stability_docked_per_state_change():
    assert stability_points(0) == 10.0
    assert stability_points(3) == 4.0
    assert stability_points(9) == 0.0


def test_state_thresholds():
    assert state_for_score(100.0, True) == "healthy"
    assert state_for_score(70.0, True) == "healthy"
    assert state_for_score(69.9, True) == "degraded"
    assert state_for_score(40.0, True) == "degraded"
    assert state_for_score(39.9, True) == "down"
    assert state_for_score(100.0, False) == "unknown"

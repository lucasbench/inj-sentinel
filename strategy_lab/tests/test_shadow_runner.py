import json
from unittest.mock import patch

from strategy_lab.shadow.run_observer import main


def test_runner_success(capsys):
    expected = {
        "starting_alert_id": 927,
        "ending_alert_id": 930,
        "alerts_in_batch": 3,
        "mode": "SHADOW_ONLY",
    }

    with patch(
        "strategy_lab.shadow.run_observer.collect_shadow_batch",
        return_value=expected,
    ) as collector:
        exit_code = main(["--batch-size", "3"])

    assert exit_code == 0
    collector.assert_called_once_with(batch_size=3)

    output = capsys.readouterr().out
    assert json.loads(output) == expected


def test_runner_failure():
    with patch(
        "strategy_lab.shadow.run_observer.collect_shadow_batch",
        side_effect=RuntimeError("Simulated failure"),
    ):
        assert main(["--batch-size", "3"]) == 1


def test_runner_invalid_batch_size():
    with patch(
        "strategy_lab.shadow.run_observer.collect_shadow_batch",
        side_effect=ValueError("Batch size must be between 1 and 100"),
    ):
        assert main(["--batch-size", "0"]) == 1

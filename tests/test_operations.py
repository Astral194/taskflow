import csv

import pytest

from scripts.load_test import THRESHOLDS, evaluate


def test_metrics_group_by_route_template(client):
    project = client.post("/api/v1/projects", json={"name": "Metrics"}).json()
    url = f"/api/v1/projects/{project['id']}"
    assert client.get(url).status_code == 200
    assert client.get("/api/v1/projects/2147483647").status_code == 404
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert 'route="/api/v1/projects/{project_id}",status="200"' in metrics.text
    assert 'route="/api/v1/projects/{project_id}",status="404"' in metrics.text
    assert f'route="{url}"' not in metrics.text
    assert "taskflow_http_request_duration_seconds_bucket" in metrics.text


@pytest.mark.parametrize("scenario", ["passing", "error-rate", "p95", "missing-label"])
def test_jmeter_gate(tmp_path, scenario):
    results = tmp_path / "result.jtl"
    with results.open("w", newline="", encoding="utf-8") as file:
        rows = csv.writer(file)
        rows.writerow(["label", "elapsed", "success"])
        for step in range(1, 4):
            for method, threshold in THRESHOLDS.items():
                target = step == 3 and method == "create-task"
                if target and scenario == "missing-label":
                    continue
                for index in range(100):
                    elapsed = threshold + (target and scenario == "p95" and index >= 94)
                    success = not (target and index < (2 if scenario == "error-rate" else 1))
                    rows.writerow([f"step{step}-{method}", elapsed, str(success).lower()])

    if scenario == "passing":
        evaluate(results)
    else:
        with pytest.raises(RuntimeError, match="Load thresholds failed"):
            evaluate(results)

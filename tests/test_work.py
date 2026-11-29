from datetime import timedelta

import pytest

from app.schemas import utc_today

ROOT = "/api/v1"


def make_project(client, name="Test project"):
    response = client.post(f"{ROOT}/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_task(client, project_id, **fields):
    response = client.post(
        f"{ROOT}/tasks", json={"title": "Test task", "project_id": project_id, **fields}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_projects(client):
    first = make_project(client)
    second = make_project(client, "Second")
    url = f"{ROOT}/projects/{first}"
    assert client.get(url).json()["name"] == "Test project"
    assert (
        client.get(f"{ROOT}/projects", params={"offset": 1, "limit": 1}).json()[0]["id"] == second
    )
    assert (
        client.patch(url, json={"name": " Updated ", "description": "Description"}).json()["name"]
        == "Updated"
    )
    assert client.patch(url, json={"description": None}).json()["description"] is None
    assert client.get(f"{url}/stats").json() == {
        "project_id": first,
        "total": 0,
        "todo": 0,
        "in_progress": 0,
        "done": 0,
        "overdue": 0,
        "completion_percent": 0,
    }
    task = make_task(client, first)
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get(f"{url}/stats").status_code == 404
    assert client.get(f"{ROOT}/tasks/{task['id']}").status_code == 404


def test_tasks_filters_deadlines_and_stats(client):
    first = make_project(client)
    second = make_project(client, "Other project")
    past = (utc_today() - timedelta(days=1)).isoformat()
    today = utc_today().isoformat()
    late = make_task(client, first, priority="high", status="in_progress", due_date=past)
    done = make_task(client, first, priority="high", status="done", due_date=past)
    due_today = make_task(client, first, due_date=today)
    without_due_date = make_task(client, first)
    other = make_task(client, second, priority="high", status="in_progress", due_date=past)
    url = f"{ROOT}/tasks/{late['id']}"
    assert client.get(url).json() == late
    assert late["overdue"] is True and other["overdue"] is True
    assert not any(item["overdue"] for item in (done, due_today, without_due_date))
    response = client.get(
        f"{ROOT}/tasks",
        params={"project_id": first, "status": "in_progress", "priority": "high", "overdue": True},
    )
    assert response.status_code == 200
    assert response.json() == [late]
    assert client.get(f"{ROOT}/tasks", params={"project_id": first, "overdue": False}).json() == [
        done,
        due_today,
        without_due_date,
    ]
    stats_url = f"{ROOT}/projects/{first}/stats"
    assert client.get(stats_url).json() == {
        "project_id": first,
        "total": 4,
        "todo": 2,
        "in_progress": 1,
        "done": 1,
        "overdue": 1,
        "completion_percent": 25,
    }
    updated = client.patch(url, json={"project_id": second, "due_date": None, "status": "done"})
    assert updated.status_code == 200
    assert updated.json() == {
        **late,
        "project_id": second,
        "status": "done",
        "due_date": None,
        "overdue": False,
    }
    assert client.get(stats_url).json()["total"] == 3
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.delete(url).status_code == 404


@pytest.mark.parametrize(
    ("method", "path", "body", "expected"),
    [
        ("POST", "/projects", {"name": "   "}, 422),
        ("POST", "/projects", {"name": "ok", "extra": True}, 422),
        ("POST", "/tasks", {"title": "ok", "project_id": 0}, 422),
        ("POST", "/tasks", {"title": "ok", "project_id": 100000}, 404),
        ("POST", "/tasks", {"title": "ok", "project_id": 1, "due_date": "invalid"}, 422),
        ("PATCH", "/projects/1", {"name": None}, 422),
        ("PATCH", "/tasks/1", {"status": None}, 422),
        ("GET", "/tasks?status=unknown", None, 422),
        ("GET", "/tasks?limit=101", None, 422),
        ("GET", "/tasks/2147483648", None, 422),
    ],
)
def test_validation(client, method, path, body, expected):
    assert client.request(method, ROOT + path, json=body).status_code == expected


def test_health_and_openapi(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    assert client.get("/docs").status_code == 200
    assert "/api/v1/projects/{project_id}/stats" in client.get("/openapi.json").json()["paths"]

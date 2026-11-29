import argparse
import json
from urllib.request import Request, urlopen
from uuid import uuid4


def request(base_url, method, path, expected, data=None):
    body = json.dumps(data).encode() if data is not None else None
    query = Request(
        f"{base_url.rstrip('/')}{path}",
        data=body,
        headers={"Content-Type": "application/json"} if body is not None else {},
        method=method,
    )
    with urlopen(query, timeout=10) as response:
        if response.status != expected:
            raise RuntimeError(f"{method} {path}: expected {expected}, got {response.status}")
        if expected != 204:
            return json.load(response)
    return None


def check(base_url):
    if request(base_url, "GET", "/health/ready", 200) != {"status": "ready"}:
        raise RuntimeError("Readiness response is invalid")
    spec = request(base_url, "GET", "/openapi.json", 200)
    if "/api/v1/tasks" not in spec["paths"]:
        raise RuntimeError("Tasks are missing in OpenAPI")
    project = request(base_url, "POST", "/api/v1/projects", 201, {"name": f"Smoke {uuid4()}"})
    project_id = project["id"]
    try:
        task = request(
            base_url,
            "POST",
            "/api/v1/tasks",
            201,
            {"project_id": project_id, "title": "Smoke task", "status": "done"},
        )
        saved = request(base_url, "GET", f"/api/v1/tasks/{task['id']}", 200)
        stats = request(base_url, "GET", f"/api/v1/projects/{project_id}/stats", 200)
        if saved != task or stats["done"] != 1 or stats["completion_percent"] != 100:
            raise RuntimeError("Read-back of the task or project statistics failed")
    finally:
        request(base_url, "DELETE", f"/api/v1/projects/{project_id}", 204)
    print("Smoke test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    check(parser.parse_args().base_url)

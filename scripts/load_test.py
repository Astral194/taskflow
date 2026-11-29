import argparse
import csv
import math
import shutil
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from scripts.smoke import request

PLAN = Path(__file__).resolve().parents[1] / "load" / "taskflow.jmx"
THRESHOLDS = {"list-tasks": 350, "project-stats": 350, "create-task": 500}
MAX_ERROR_FRACTION = 0.01


def percentile95(samples):
    values = sorted(samples)
    return values[math.ceil(0.95 * len(values)) - 1]


def evaluate(results):
    samples = defaultdict(list)
    with results.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            samples[row["label"]].append((int(row["elapsed"]), row["success"] == "true"))

    count = sum(map(len, samples.values()))
    if not count:
        raise RuntimeError("JMeter returned no samples")
    failures = sum(not ok for bucket in samples.values() for _, ok in bucket)
    print(f"Total: {count} requests, {failures / count:.2%} errors")
    failed = failures / count > MAX_ERROR_FRACTION
    for step in range(1, 4):
        for method, maximum in THRESHOLDS.items():
            label = f"step{step}-{method}"
            bucket = samples.get(label)
            if not bucket:
                print(f"{label}: no samples")
                failed = True
                continue
            p95 = percentile95([elapsed for elapsed, _ in bucket])
            errors = sum(not ok for _, ok in bucket) / len(bucket)
            print(f"{label}: n={len(bucket)}, errors={errors:.2%}, p95={p95} ms (limit {maximum})")
            failed |= p95 > maximum or errors > MAX_ERROR_FRACTION
    if failed:
        raise RuntimeError("Load thresholds failed. Inspect the HTML report and raw samples")


def run(args):
    url = urlsplit(args.base_url)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or args.stage_seconds < 10
    ):
        raise ValueError("Use an HTTP(S) base URL and at least 10 seconds per stage")

    jmeter = shutil.which(args.jmeter)
    if not jmeter:
        raise RuntimeError("Set --jmeter to the Apache JMeter executable")
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"
    output = (Path(args.output) / run_id).resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = request(args.base_url, "POST", "/api/v1/projects", 201, {"name": f"Load {run_id}"})
    project_id = project["id"]
    try:
        (output / "project-id.txt").write_text(f"{project_id}\n", encoding="utf-8")
        samples = output / "results.jtl"
        report = output / "html"
        print(f"Load artifacts: {output}", flush=True)
        options = [
            f"-Jtarget_host={url.hostname}",
            f"-Jtarget_port={url.port or (443 if url.scheme == 'https' else 80)}",
            f"-Jtarget_scheme={url.scheme}",
            f"-Jtarget_prefix={url.path.rstrip('/')}",
            f"-Jproject_id={project_id}",
            f"-Jstage_seconds={args.stage_seconds}",
            "-Jjmeter.save.saveservice.output_format=csv",
            "-Jjmeter.save.saveservice.print_field_names=true",
            "-Jjmeter.save.saveservice.successful=true",
            "-Jjmeter.reportgenerator.overall_granularity=5000",
        ]
        subprocess.run(
            [
                jmeter,
                "-n",
                "-t",
                str(PLAN),
                "-l",
                str(samples),
                "-j",
                str(output / "jmeter.log"),
                "-e",
                "-o",
                str(report),
                *options,
            ],
            check=True,
            timeout=3 * args.stage_seconds + 180,
        )
        if not (report / "index.html").is_file():
            raise RuntimeError("JMeter did not generate the HTML report")
        evaluate(samples)
    finally:
        request(args.base_url, "DELETE", f"/api/v1/projects/{project_id}", 204)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--jmeter", default="jmeter")
    parser.add_argument("--stage-seconds", type=int, default=35)
    parser.add_argument("--output", default="load-results")
    run(parser.parse_args())

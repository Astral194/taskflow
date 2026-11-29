import json
import sys
from pathlib import Path


def check(report_path: Path) -> int:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("SchemaVersion") != 2 or report.get("ArtifactType") != "container_image":
        raise ValueError("Expected a Trivy container image report")

    high = 0
    critical = 0
    secrets = 0
    for result in report.get("Results") or []:
        for finding in result.get("Vulnerabilities") or []:
            severity = finding["Severity"]
            high += severity == "HIGH"
            critical += severity == "CRITICAL"
            print(f"{severity} {finding['VulnerabilityID']} {finding['PkgName']}")
        secrets += len(result.get("Secrets") or [])

    print(f"Trivy: {high} HIGH, {critical} CRITICAL, {secrets} secrets")
    return int(critical > 0 or secrets > 0)


if __name__ == "__main__":
    sys.exit(check(Path(sys.argv[1])))

"""Run ``databricks bundle validate --strict`` without a workspace.

Validation asks the workspace who is logged in and creates the upload folder. A local stub
answers those calls and refuses everything else. This checks YAML, variables and resource
fields. It does not prove that a workspace would accept the resources.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class Stub(BaseHTTPRequestHandler):
    answers = {
        "/api/2.0/preview/scim/v2/Me": {"id": "1", "userName": "ci@example.com"},
        "/api/2.0/workspace/mkdirs": {},
        "/api/2.0/workspace/get-status": {"object_type": "DIRECTORY", "object_id": 1},
    }

    def do_GET(self) -> None:
        path = self.path.partition("?")[0]
        found = path in self.answers
        body = self.answers.get(path, {"error_code": "NOT_FOUND"})
        payload = json.dumps(body).encode()
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_POST = do_GET

    def log_message(self, *args: object) -> None:
        pass


def problems(bundle: dict, target: str) -> list[str]:
    """Settings that are valid, but that the code or the documentation contradicts."""
    resources = bundle["resources"]
    found = [
        f"schema {key} would be named {schema['name']}"
        for key, schema in resources.get("schemas", {}).items()
        if schema["name"] != key
    ]
    if target != "prod":
        schedules = [job["trigger"] for job in resources.get("jobs", {}).values()]
        schedules += [alert["schedule"] for alert in resources.get("alerts", {}).values()]
        found += ["a schedule is not paused" for s in schedules if s["pause_status"] != "PAUSED"]
    return found


def main() -> int:
    cli = os.environ.get("DATABRICKS_CLI", "databricks")
    server = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = os.environ | {
        "DATABRICKS_HOST": f"http://127.0.0.1:{server.server_port}",
        "DATABRICKS_TOKEN": "stub",
    }
    codes = []
    for folder, targets in ((".", ("dev", "prod")), ("serving", ("dev", "free", "prod"))):
        for target in targets:
            command = [cli, "bundle", "validate", "--strict", "--target", target]
            command += ["--var", "warehouse_id=0000000000000000"]
            if target == "free":
                command += ["--var", "search_endpoint=existing"]
            done = subprocess.run(  # noqa: S603
                [*command, "--output", "json"],
                cwd=folder,
                env=env,
                check=False,
                stdout=subprocess.PIPE,
                text=True,
            )
            wrong = [] if done.returncode else problems(json.loads(done.stdout), target)
            print(
                f"{folder} {target}: {'; '.join(wrong) or ('failed' if done.returncode else 'ok')}"
            )
            codes.append(done.returncode or bool(wrong))
    server.shutdown()
    return max(codes)


if __name__ == "__main__":
    sys.exit(main())

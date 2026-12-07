"""Run against a fresh TaskNest deployment using only the Python standard library."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

TOKENS = {"A": "tasknest-library-demo", "B": "tasknest-institute-demo"}


class CheckFailed(Exception):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("evidence/acceptance.md"))
    args = parser.parse_args()
    log = [
        "# TaskNest acceptance results", "",
        f"Endpoint: {args.url}", f"Run time (UTC): {datetime.now(timezone.utc).isoformat()}",
        "", "Bearer tokens are identified by tenant in the transcript.", "",
    ]

    def call(tenant, method, path, expected, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": f"Bearer {TOKENS[tenant]}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(args.url.rstrip("/") + path, data=data, headers=headers, method=method)
        log.extend([f"#### {tenant} · {method} {path}", "", f"Expected HTTP {expected}."])
        if body is not None:
            log.extend(["", "Request body", "", "```json", json.dumps(body, indent=2), "```"])
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            status = response.code
            raw_body = response.read().decode("utf-8", errors="replace")
        log.extend(["", f"Actual HTTP {status}.", "", "```text", raw_body, "```", ""])
        print(f"{tenant} {method} {path} | expected {expected} | actual {status}")
        require(status == expected, f"{tenant} {method} {path}: expected {expected}, got {status}")
        return json.loads(raw_body)

    def create(tenant, title):
        record = call(tenant, "POST", "/requests", 201, {"title": title})
        require(record["title"] == title and record["status"] == "active",
                f"{tenant}: created record has the wrong title or status")
        return record

    def close(tenant, record):
        changed = call(tenant, "PATCH", f'/requests/{record["id"]}/status', 200, {"status": "closed"})
        require(changed == {**record, "status": "closed"}, f"{tenant}: unexpected closed record")

    def listed(tenant):
        return call(tenant, "GET", "/requests", 200)

    def section(title, expectation):
        print(f"\n{title}")
        log.extend([f"## {title}", "", expectation, ""])

    def passed(detail):
        print(f"PASS · {detail}")
        log.extend([f"**Actual result: PASS.** {detail}", ""])

    outcome = 1
    try:
        section("Normal use", "Each tenant completes the workflow and lists only its own record.")
        for tenant in TOKENS:
            require(listed(tenant) == [], "This check needs a fresh test database.")
        records = {
            "A": create("A", "Repair reading room lamp"),
            "B": create("B", "Replace lab office chair"),
        }
        for tenant, record in records.items():
            require(listed(tenant) == [record], f"{tenant}: list contains unexpected records")
            require(call(tenant, "GET", f'/requests/{record["id"]}', 200) == record,
                    f"{tenant}: retrieved record differs")
            close(tenant, record)
        passed("Both tenants created, listed, retrieved and closed their own requests.")

        section("Tenant isolation", "A receives 404 for B's record. B can still retrieve its original record.")
        private = create("B", "Inspect sample storage cabinet")
        path = f'/requests/{private["id"]}'
        before = call("B", "GET", path, 200)
        require(before == private, "B's original record differs from the creation response")
        call("A", "GET", path, 404)
        call("A", "PATCH", f"{path}/status", 404, {"status": "closed"})
        require(call("B", "GET", path, 200) == before, "B's record changed")
        passed("Both A requests returned 404 and B's complete record stayed intact.")
        close("B", private)

        section("Plan limit", "A reaches three active requests and cannot add a fourth. B reaches four.")
        for tenant in TOKENS:
            require(all(record["status"] == "closed" for record in listed(tenant)),
                    f"{tenant}: expected zero active requests")
        for tenant in TOKENS:
            for number in range(1, 4):
                create(tenant, f"Quota demonstration {number}")
        before_a = listed("A")
        require(sum(record["status"] == "active" for record in before_a) == 3,
                "A should have exactly three active requests before rejection")
        error = call("A", "POST", "/requests", 403, {"title": "Fourth request"})
        require("3 active requests" in error.get("detail", ""), "Quota error lacks the active limit")
        require(listed("A") == before_a, "A's list changed after the rejected create")
        create("B", "Fourth request")
        require(sum(record["status"] == "active" for record in listed("B")) == 4,
                "B should have exactly four active requests")
        passed("A remained at three active requests and B reached four.")
        outcome = 0
    except (CheckFailed, URLError, OSError, ValueError, TypeError, KeyError) as error:
        print(f"FAIL · {error}")
        log.extend([f"**Actual result: FAIL.** {error}", ""])
    finally:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text("\n".join(log), encoding="utf-8")
        print(f"Evidence saved to {args.output}")
    return outcome


if __name__ == "__main__":
    raise SystemExit(main())

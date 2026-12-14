import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

TOKEN = "tasknest-institute-demo"
DB = "/data/tasknest.db"
RTO = 120
RPO = 900


def docker(*args, data=None, capture=False):
    return subprocess.run(
        ["docker", *args], input=data, check=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="tasknest:local")
    parser.add_argument("--port", type=int, default=8017)
    args = parser.parse_args()
    run = "tasknest-recovery-" + uuid4().hex[:8]
    destination = Path("recovery-runs") / run
    destination.mkdir(parents=True)
    backup = destination / "tasknest.db"
    original, clean = run + "-original", run + "-clean"
    endpoint = f"http://127.0.0.1:{args.port}/requests"
    names = []
    volumes = []
    report = [
        "# TaskNest | Practical Works 7–8", "",
        "Anna Generalova, N4253c", "",
        "Repository: https://github.com/annyelloww/tasknest", "",
        "TaskNest stores tenants and requests in SQLite at `/data/tasknest.db`.",
        "The experiment uses the Research Institute’s Pro plan (10 active requests).",
        "The backup is a host file outside both Docker volumes.", "",
    ]

    def api(method="GET", path="", body=None, expected=200):
        headers = {"Authorization": f"Bearer {TOKEN}"}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = Request(endpoint + path, data=payload, headers=headers, method=method)
        with urlopen(request, timeout=3) as response:
            require(response.status == expected, f"Unexpected HTTP {response.status}")
            return json.load(response)

    def start(name, volume):
        docker("run", "-d", "--name", name, "-p", f"127.0.0.1:{args.port}:8000",
               "-v", f"{volume}:/data", args.image)
        names.append(name)
        deadline = time.monotonic() + 30
        while True:
            try:
                return api()
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)

    def create(title):
        return api("POST", body={"title": title, "description": "Synthetic recovery test"},
                   expected=201)

    def evidence(label, result):
        print(f"{label}: {json.dumps(result, ensure_ascii=False)}")
        report.extend([f"### {label}", "", "```json",
                       json.dumps(result, indent=2, ensure_ascii=False), "```", ""])

    try:
        for volume in (original, clean):
            docker("volume", "create", volume)
            volumes.append(volume)
        require(start(run, original) == [], "Expected an empty starting database")
        five = [create(f"Original request {number}") for number in range(1, 6)]
        snapshot_data = api()
        require(snapshot_data == five, "Pre-backup list differs from created data")
        report.extend(["## Practical Work 7 · Backup", ""])
        evidence("GET /requests before backup (HTTP 200)", snapshot_data)

        docker("stop", run)
        snapshot_tick = time.monotonic()
        snapshot_time = timestamp()
        docker("cp", f"{run}:{DB}", str(backup))
        require(backup.stat().st_size > 0, "Backup is empty")
        report.extend([f"Snapshot (UTC): {snapshot_time}",
                       f"Backup file: `{backup.name}` ({backup.stat().st_size} bytes)", ""])
        require(start(run + "-resumed", original) == five, "Original data changed")
        extra = [create(f"Post-backup request {number}") for number in range(1, 3)]
        seven = api()
        require(seven == five + extra, "Expected exactly seven records")
        evidence("GET /requests before failure (HTTP 200)", seven)

        report.extend(["## Practical Work 8 · Recovery", ""])
        failure_tick = time.monotonic()
        failure_time = timestamp()
        docker("stop", run + "-resumed")
        empty = start(run + "-empty", clean)
        require(empty == [], "Previous data is still visible")
        evidence("GET /requests on the empty volume (HTTP 200)", empty)
        docker("stop", run + "-empty")

        restore = (
            "import os,sys,pathlib,sqlite3; "
            "p=pathlib.Path('/data/tasknest.db'); p.write_bytes(sys.stdin.buffer.read()); "
            "c=sqlite3.connect(p); ok=c.execute('PRAGMA integrity_check').fetchone()[0]; "
            "c.close(); assert ok == 'ok', ok; os.chown(p,10001,-1)"
        )
        docker("run", "--rm", "-i", "--user", "0:0", "-v", f"{clean}:/data",
               "--entrypoint", "python", args.image, "-c", restore, data=backup.read_bytes())

        restored = start(run + "-restored", clean)
        require(restored == snapshot_data, "Restored contents differ from the snapshot")
        evidence("GET /requests after restore (HTTP 200)", restored)
        new = create("New request after recovery")
        read_back = api(path=f"/{new['id']}")
        require(read_back == new, "New record did not round-trip")
        recovered_tick = time.monotonic()
        recovered_time = timestamp()
        evidence("POST after recovery (HTTP 201)", new)
        evidence("GET new request by ID (HTTP 200)", read_back)

        recovery = recovered_tick - failure_tick
        window = failure_tick - snapshot_tick
        lost = len(seven) - len(restored)
        report.extend([
            "## Measurements and conclusion", "",
            f"- Failure started (UTC): {failure_time}",
            f"- Read and write verified (UTC): {recovered_time}",
            f"- Recovery time: **{recovery:.2f} s**. RTO: {RTO} s. **{'Met' if recovery <= RTO else 'Missed'}**.",
            f"- Potential data loss window: **{window:.2f} s**. RPO: {RPO} s. **{'Met' if window <= RPO else 'Missed'}**.",
            f"- Records actually lost: **{lost}** ({', '.join(record['title'] for record in extra)}).",
            "",
            "The backup contained exactly the five original requests. The two later requests were written only to the original volume, so they were absent immediately after the restore. A new request was then saved and retrieved through the API. More frequent successful snapshots reduce the maximum time between the last recoverable copy and a failure.",
        ])
        print(f"PASS: recovery {recovery:.2f} s, data loss window {window:.2f} s, lost records {lost}")
    except Exception as error:
        report.extend(["## Experiment incomplete", "", str(error)])
        raise
    finally:
        (destination / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
        print(f"Report: {destination / 'REPORT.md'}")
        for name in reversed(names):
            subprocess.run(["docker", "rm", "-f", name], check=False)
        for volume in reversed(volumes):
            subprocess.run(["docker", "volume", "rm", volume], check=False)


if __name__ == "__main__":
    main()


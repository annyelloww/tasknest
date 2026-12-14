# TaskNest: Backup and Recovery

I used TaskNest, the SaaS application I built for Practical Works 5–6, to test SQLite backup and recovery in Docker. TaskNest stores its tenants and requests in `/data/tasknest.db`. The experiment uses synthetic requests under the Research Institute’s Pro plan, which allows up to ten active requests.

## Run the experiment

From the repository root on Ubuntu with Docker and Python 3 installed:

```bash
docker build -t tasknest:local .
python3 backup_recovery.py
```

The script uses port 8017 on localhost by default. To use another port, pass `--port 8018`.

## How the experiment works

1. The script starts TaskNest with a fresh Docker volume and creates five distinct requests through the API. It saves the complete API response for comparison after recovery.
2. It stops the container to freeze the SQLite database, records the snapshot time, and uses `docker cp` to save a copy of the database on the host. The copy is stored separately from the working volume.
3. It restarts TaskNest with the original volume, creates two more requests, and verifies that the API returns all seven.
4. It records the failure start time, stops the application, and starts TaskNest on a clean volume. The API returns an empty list.
5. It stops the application, copies the snapshot into the clean volume, and checks the restored database with SQLite. After restarting TaskNest, it compares all five restored requests with the original API response. It then creates a new request and reads it back through the API.
6. It saves the backup and a report with API responses and timing measurements under `recovery-runs/<run-id>/`. The script removes the temporary Docker containers and volumes after the run.

## Results

| Measure | Observed | Target | Result |
| --- | ---: | ---: | --- |
| Recovery time | 4.24 seconds | RTO of 2 minutes | Met |
| Potential data loss window | 1.37 seconds | RPO of 15 minutes | Met |

I measured recovery time from the start of the simulated failure until the restored API successfully completed both a read and a write. The potential data loss window is the interval between the restored snapshot and the simulated failure.

Exactly five original requests were recovered because the snapshot was taken before the last two requests were created. Those two requests were absent after recovery. More frequent successful snapshots shorten the potential data loss window by reducing the time since the latest recoverable copy.

#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""ci_wait_github.py OWNER/REPO WORKFLOW_FILE DAY REQUIRED_JOB_REGEX TEST_STEP_REGEX > DAY.csv
One row per required job, first attempt only.
Needs Python 3.11+ and the GitHub CLI (gh) with read access to Actions."""
import csv, json, re, subprocess, sys
from datetime import datetime

repo, workflow, day, required_re, test_re = sys.argv[1:6]

def gh(path, **params):
    cmd = ["gh", "api", "--paginate", "--slurp", "-X", "GET", path]
    for key, value in params.items():
        cmd += ["-f", f"{key}={value}"]
    return json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)

def ts(value):
    return datetime.fromisoformat(value)

def secs(start, end):
    return round((ts(end) - ts(start)).total_seconds())

def path_queue(job, jobs, run_created):
    """Queue wait along the chain of jobs that led to `job`. GitHub creates a job
    when the jobs it needs have completed, so its creation time names its predecessor."""
    total = 0
    while job:
        total += secs(job["created_at"], job["started_at"])
        ready = ts(job["created_at"])
        before = [j for j in jobs if j["completed_at"] and 0 <= (ready - ts(j["completed_at"])).total_seconds() <= 2]
        job = max(before, key=lambda j: ts(j["completed_at"]), default=None) \
            if (ready - ts(run_created)).total_seconds() > 2 else None
    return total

runs = [r for page in gh(f"repos/{repo}/actions/workflows/{workflow}/runs",
                         event="pull_request", status="completed", created=day, per_page=100)
        for r in page["workflow_runs"]]
if len(runs) >= 1000:
    sys.exit("1,000 runs or more: the API truncates here. Export shorter time windows.")

out = csv.writer(sys.stdout)
out.writerow(["run_id", "actor", "branch", "hour_utc", "job", "pool", "conclusion",
              "queue_s", "setup_s", "test_s", "last", "run_passed", "time_to_result_s", "path_queue_s"])
for run in runs:
    all_jobs = [j for page in gh(f"repos/{repo}/actions/runs/{run['id']}/attempts/1/jobs", per_page=100)
                for j in page["jobs"]]
    jobs = [j for j in all_jobs if re.search(required_re, j["name"])]
    passed = bool(jobs) and all(j["conclusion"] == "success" for j in jobs)
    last = max((j for j in jobs if j["completed_at"]),
               key=lambda j: ts(j["completed_at"]), default=None)
    for job in jobs:
        started = job["started_at"]
        tests = [s for s in job.get("steps") or []
                 if re.search(test_re, s["name"]) and s["started_at"] and s["completed_at"]]
        out.writerow([
            run["id"], run["actor"]["login"], run["head_branch"], ts(run["created_at"]).hour,
            job["name"], " ".join(job["labels"]), job["conclusion"],
            secs(job["created_at"], started) if started else "",
            secs(started, tests[0]["started_at"]) if tests else "",
            sum(secs(s["started_at"], s["completed_at"]) for s in tests) if tests else "",
            job is last, passed,
            secs(run["created_at"], last["completed_at"]) if passed else "",
            path_queue(job, all_jobs, run["created_at"]) if passed and job is last else "",
        ])

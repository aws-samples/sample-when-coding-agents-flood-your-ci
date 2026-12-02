#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""ci_wait_gitlab.py DAY REQUIRED_JOB_REGEX > DAY.csv
Run from a checkout of the project. One row per required job, first attempt only.
Needs Python 3.11+ and the GitLab CLI (glab) with read access to the API."""
import csv, functools, json, re, subprocess, sys
from datetime import date, datetime, timedelta

day, required_re = sys.argv[1:3]
next_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()

def glab(path, paginate=True, **params):
    cmd = ["glab", "api", "--method", "GET", path] + (["--paginate"] if paginate else [])
    for key, value in params.items():
        cmd += ["-f", f"{key}={value}"]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout

def items(text):
    """glab prints one JSON array per page. Return the items of all pages."""
    result, pos, decoder = [], 0, json.JSONDecoder()
    while (pos := re.compile(r"\s*").match(text, pos).end()) < len(text):
        page, pos = decoder.raw_decode(text, pos)
        result += page
    return result

def ts(value):
    return datetime.fromisoformat(value)

@functools.cache
def source_branch(ref):
    mr = re.match(r"refs/merge-requests/(\d+)/", ref)
    if not mr:
        return ref
    return json.loads(glab(f"projects/:id/merge_requests/{mr[1]}", paginate=False))["source_branch"]

def path_queue(job, jobs, pipeline_created):
    """Queue wait along the chain of jobs that led to `job`. A job became ready
    (pending) when its predecessor finished: started_at minus queued_duration."""
    total, start = 0.0, ts(pipeline_created).timestamp()
    while job:
        total += job["queued_duration"] or 0
        ready = ts(job["started_at"]).timestamp() - (job["queued_duration"] or 0)
        before = [j for j in jobs if j["finished_at"] and 0 <= ready - ts(j["finished_at"]).timestamp() <= 2]
        job = max(before, key=lambda j: ts(j["finished_at"]), default=None) if ready - start > 2 else None
    return round(total)

def test_section(job_id):
    log = glab(f"projects/:id/jobs/{job_id}/trace", paginate=False)
    start = re.search(r"section_start:(\d+):tests", log)
    end = re.search(r"section_end:(\d+):tests", log)
    return (int(start[1]), int(end[1])) if start and end else None

out = csv.writer(sys.stdout)
out.writerow(["run_id", "actor", "branch", "hour_utc", "job", "pool", "conclusion",
              "queue_s", "setup_s", "test_s", "last", "run_passed", "time_to_result_s", "path_queue_s"])
for pipeline in items(glab("projects/:id/pipelines", source="merge_request_event",
                           created_after=f"{day}T00:00:00Z",
                           created_before=f"{next_day}T00:00:00Z", per_page=100)):
    first = {}
    attempts = items(glab(f"projects/:id/pipelines/{pipeline['id']}/jobs",
                          include_retried="true", per_page=100))
    for job in sorted(attempts, key=lambda j: j["id"]):
        first.setdefault(job["name"], job)
    jobs = [j for j in first.values()
            if re.search(required_re, j["name"]) and not j["allow_failure"]]
    passed = bool(jobs) and all(j["status"] == "success" for j in jobs)
    last = max((j for j in jobs if j["finished_at"]),
               key=lambda j: ts(j["finished_at"]), default=None)
    for job in jobs:
        section = test_section(job["id"]) if job["started_at"] else None
        out.writerow([
            pipeline["id"], job["user"]["username"], source_branch(pipeline["ref"]),
            ts(pipeline["created_at"]).hour, job["name"], " ".join(job["tag_list"]), job["status"],
            round(job["queued_duration"]) if job["queued_duration"] is not None else "",
            round(section[0] - ts(job["started_at"]).timestamp()) if section else "",
            section[1] - section[0] if section else "",
            job is last, passed,
            round((ts(last["finished_at"]) - ts(pipeline["created_at"])).total_seconds())
            if passed else "",
            path_queue(job, list(first.values()), pipeline["created_at"]) if passed and job is last else "",
        ])

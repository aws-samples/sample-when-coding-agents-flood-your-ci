# Part 1: Measure the wait, put developers first

Companion code for *When coding agents flood your CI: Measure the wait, put developers first*. The post explains what to measure and how to read the results; this folder has the code to do it.

| File | What it does |
|---|---|
| `ci_wait_github.py` | Exports one day of GitHub Actions pull request runs to CSV |
| `ci_wait_gitlab.py` | Exports one day of GitLab CI/CD merge request pipelines to CSV |
| `routing/github-actions.yml` | Routes runs to an interactive or a background runner pool on GitHub Actions |
| `routing/gitlab-ci.yml` | The same routing for GitLab CI/CD |

## Export a week of timings

You need Python 3.11 or later and an authenticated CLI: [`gh`](https://cli.github.com/) for GitHub, [`glab`](https://gitlab.com/gitlab-org/cli) for GitLab. Run each script once per day of the week.

```bash
# GitHub Actions: repository, workflow file, day, required jobs, test steps
python3 ci_wait_github.py my-org/my-repo ci.yml 2026-11-17 \
  '^(lint|integration)( \(.*\))?$' '^(Run tests|Integration tests)$' > github-2026-11-17.csv

# GitLab CI/CD, from a checkout of your project: day, required jobs
cd path/to/your-project
python3 path/to/ci_wait_gitlab.py 2026-11-17 '.' > gitlab-2026-11-17.csv
```

- **Required jobs:** a regular expression for the jobs that must pass before a merge. Matrix jobs carry their parameters in the name, such as `integration (18)`, so allow a suffix. Leave out gate jobs that only wait for others. On GitLab, `.` selects every job that isn't allowed to fail.
- **Test steps (GitHub only):** a regular expression for the step names where setup ends and tests begin.
- **Test section (GitLab only):** GitLab doesn't report where setup ends. Wrap your test command in collapsible section markers named `tests`, and start the sample week after that change:

```yaml
script:
  - npm ci
  - echo -e "\e[0Ksection_start:$(date +%s):tests\r\e[0KRun tests"
  - npm test
  - echo -e "\e[0Ksection_end:$(date +%s):tests\r\e[0K"
```

## Columns

Both scripts write one row per required job, with the same columns.

| Column | Meaning |
|---|---|
| `run_id`, `actor`, `branch`, `hour_utc` | The run or pipeline, who triggered it, its source branch, and the hour it was created |
| `job`, `pool`, `conclusion` | The job, the runner labels or tags it ran on, and its outcome |
| `queue_s`, `setup_s`, `test_s` | The job's queue wait, setup, and test time in seconds |
| `last`, `run_passed` | Whether this job finished last, and whether every required job passed |
| `time_to_result_s` | Seconds from creation of the run to the last required success |
| `path_queue_s` | Sum of the queue waits along the chain of jobs that led to the last job, including jobs outside the required pattern. Filled only on that job's row |

## Limitations

- **First attempt only.** A rerun hours later doesn't inflate the result.
- **GitHub:** the script stops if a day has 1,000 runs or more, because the API truncates there. Export shorter windows.
- **GitLab:** the script downloads one job log per job and stops on an API error, such as HTTP 429. Rerun that day a minute later.
- **GitLab child pipelines aren't followed.** If your required tests run in a child pipeline, `time_to_result_s` ends with the last job of the parent pipeline, and `run_passed` can be true even when the child pipeline failed.
- **`path_queue_s` is inferred from timestamps.** Each predecessor is the job that finished within 2 seconds before the next one became ready. If CI is slow to start the next job, the chain stops early and the value comes out low.

## Route interactive and background work

Divide your runners into two pools, `ci-interactive` and `ci-background`, using runner labels on GitHub or runner tags on GitLab. Then adapt the routing file for your platform: replace `example-agent[bot]` (GitHub) or the access-token bot pattern (GitLab) with your agent's account, and `agent/` with your branch convention.

- **GitHub:** adding any label starts a new run, because GitHub can't filter the `labeled` trigger by label name. Don't add a job-level `if` to skip unrelated labels. GitHub treats a skipped job as successful for required checks.
- **GitLab:** adding a label doesn't start a pipeline. After you add `ci:interactive`, start a new merge request pipeline and cancel the one still queued. The job names change to `test-interactive` and `test-background`, so update anything that refers to `test`.

## License

This sample is licensed under the MIT-0 license. See [LICENSE](../LICENSE).

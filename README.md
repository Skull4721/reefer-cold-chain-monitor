# Reefer Cold-Chain Monitor

A serverless AWS pipeline that watches refrigerated trailers in real time and alerts dispatch **before** a load is lost, not after it gets rejected at the dock.

![Dashboard](docs/dashboard-demo.png)

## The problem

When a reefer unit fails or a door is left open, the box warms up. If it stays out of its allowed temperature band too long, the receiver can reject the whole load. Many fleets only find out from a download at delivery. This system:

- ingests temperature, door and GPS readings from every trailer, every minute
- ignores short, harmless spikes (defrost cycles, quick door opens)
- sends **one** alert when a trailer stays out of range past a grace period, and a recovery notice when it's back
- gives dispatch a live dashboard of the whole fleet

## Architecture

```mermaid
flowchart LR
    SIM["Trailer simulator<br/>(Python)"] -->|JSON readings| SQS[(SQS queue)]
    SQS -->|batches of 100| ING["Ingest Lambda<br/>validate · store · evaluate rules"]
    SQS -. after 5 failures .-> DLQ[(Dead-letter queue)]
    ING --> R[(DynamoDB<br/>readings, 30-day TTL)]
    ING <-->|optimistic locking| S[(DynamoDB<br/>trailer state)]
    ING -->|breach / recovery| SNS{{SNS alerts}}
    SNS --> EMAIL[Email]
    SNS -->|CRITICAL only| SMS[SMS]
    UI["React dashboard<br/>S3 + CloudFront"] --> APIGW[API Gateway] --> API[API Lambda] --> R & S
    CW["CloudWatch alarms<br/>DLQ, backlog, errors"] --> OPS{{SNS ops}}
```

| Layer | Tech |
|---|---|
| Simulator | Python: 20+ trailers, drift, door opens, random reefer failures |
| Ingest | SQS → Lambda (Python 3.12, arm64), partial-batch failure reporting, DLQ |
| Storage | DynamoDB: `readings` (pk `trailer_id`, sk `ts`, TTL) and `trailer-state` (pk `trailer_id`, `version` for locking) |
| Alerts | SNS → email + SMS (SMS filtered to CRITICAL with a subscription filter policy) |
| API | API Gateway HTTP API → Lambda, CORS locked to the dashboard origin, throttled |
| Dashboard | React + Vite, dependency-free SVG chart, served from private S3 via CloudFront OAC |
| Infra | Terraform (remote S3 state with native locking), GitHub OIDC deploy role |
| CI/CD | GitHub Actions: lint, tests with coverage gate, `terraform validate`, plan on PR, apply + deploy on `main`, smoke test |
| Observability | Structured JSON logs, CloudWatch alarms on DLQ depth, queue age, Lambda errors and failed alert delivery |

## Design decisions (interview talking points)

- **Grace periods instead of instant alerts.** A single warm reading is noise. An alert fires only after `TEMP_GRACE_MINUTES` (default 10) out of range, fires once per incident, and clears with a recovery notice. This prevents alert fatigue, the number-one reason people stop trusting monitoring.
- **Out-of-order and duplicate safe.** SQS doesn't guarantee order and delivers at least once. Readings are keyed on `(trailer_id, ts)` so redelivery is idempotent, readings are sorted per trailer before evaluation, and readings older than the saved state are stored but never move the state machine backwards.
- **Optimistic locking.** Two Lambda invocations can process the same trailer at once. State writes use a DynamoDB condition on `version`, and on conflict the handler reloads and retries (tested).
- **Partial batch failures.** One malformed message doesn't make 99 good ones retry. Bad messages are reported individually and end up in the DLQ for inspection, with an alarm.
- **Alert delivery is monitored.** If SNS rejects an alert, the code logs `ALERT_PUBLISH_FAILED`, and a CloudWatch metric filter turns that into an ops alarm.
- **Zero third-party Lambda dependencies.** Only the standard library plus boto3 (which ships with the runtime), so there's no layer to build and nothing to patch.
- **Least-privilege IAM.** The API function can only read; only the ingest function can write or publish.
- **No AWS keys in GitHub.** CI assumes a role through OIDC that is scoped to this repo's `main` branch, its pull requests and its `production` environment.

## Repo layout

```
src/coldchain/        Lambda code (models, rules, storage, handlers)
simulator/            Fleet telemetry simulator
scripts/local_demo.py Whole pipeline in-process, no AWS needed
tests/                pytest suite (rules, handler, API, simulator)
dashboard/            React + Vite dashboard (runs on demo data with no backend)
infra/bootstrap/      One-time: state bucket + GitHub OIDC role
infra/terraform/      The stack
.github/workflows/    CI/CD
```

## Run it locally (no AWS account)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest --cov                     # full test suite
python scripts/local_demo.py     # simulate 20 trailers for 3 hours, print alerts

cd dashboard && npm install && npm run dev   # http://localhost:5173 on demo data
```

## Deploy to AWS

1. **Bootstrap (once).** With admin credentials:
   ```bash
   cd infra/bootstrap
   terraform init
   terraform apply -var="github_repo=YOUR_GITHUB_USER/reefer-cold-chain-monitor"
   ```
   Note the `state_bucket` and `github_deploy_role_arn` outputs.
2. **Configure the backend.** Copy `infra/terraform/backend.hcl.example` to `backend.hcl` and fill in the bucket. Copy `terraform.tfvars.example` to `terraform.tfvars` and set your email.
3. **Apply.**
   ```bash
   make tf-init && make tf-apply
   ```
   Confirm the SNS subscription email AWS sends you.
4. **Stream data.** `make simulate` sends readings for 20 trailers every 5 seconds and forces a reefer failure on `TRL-1002`. You should get a breach email about 10 simulated minutes in.
5. **Turn on CI/CD.** In the GitHub repo settings, add:
   - Variables: `AWS_DEPLOY_ROLE_ARN`, `TF_STATE_BUCKET`, optionally `AWS_REGION`
   - Secret: `ALERT_EMAIL`
   - An environment named `production` (add yourself as a required reviewer for a manual approval gate)

   Without these, CI still runs lint, tests and `terraform validate`; the plan and deploy jobs are skipped.
6. **Clean up** when you're done: `make tf-destroy`. Everything is pay-per-request, but set an AWS Budget alert on any personal account anyway.

> Before your first push, run `terraform fmt -recursive infra` once so the CI format check passes with your Terraform version.

## Measuring numbers for your resume

Don't guess numbers. After running the simulator against AWS for an hour:

- **Throughput:** SQS `NumberOfMessagesSent` per minute, or the `readings` count in the `batch_processed` log lines (CloudWatch Logs Insights: `filter event="batch_processed" | stats sum(readings) by bin(1m)`).
- **Alert latency:** subtract the breaching reading's `ts` from the SNS publish time in the `alert_published` log line.
- **Lambda duration:** the `duration_ms` field on `invocation_complete`.

## Possible next steps

- Hysteresis on recovery (require 0.5°F inside the band) to stop flapping at the edge
- AWS IoT Core with per-device certificates in place of direct SQS access
- Cognito login on the dashboard
- Per-load custom setpoints instead of three fixed profiles

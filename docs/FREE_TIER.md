# Free-tier observability

This project runs fully offline by default. Hosted observability is opt-in
and only ever configured by the operator with their own account.

## Offline (default, no account)

```python
from driftgate.observability import EventReporter

reporter = EventReporter()                 # in-memory only, no network
reporter.emit("gate_decision", model="churn", promoted=True)
```

Set `DRIFTGATE_EVENT_LOG=/path/events.jsonl` to also append redacted JSONL
events to a local file. Secret-looking fields (`*_key`, `*_token`, `dsn`,
...) are redacted before storage or forwarding.

## Optional hosted tiers

Limits below were recorded in a free-tier audit on 2026-12-21 and are
**unverified until re-checked on the provider's own pricing page** — free
tiers change often. Do not build a deadline around them.

| Service | Free offer recorded 2026-12-21 | Catch |
|---|---|---|
| Sentry (Developer) | ~5K errors/mo, 1 user | Retention and quota burn; own DSN required |
| Langfuse (Hobby) | ~50K units/mo, 30-day access, 2 users | Units = traces + observations + scores |
| Grafana Cloud (Free) | ~10K metric series, 50 GB logs/traces/mo, 14-day retention | Short retention |

To forward events, pass your own `transport` callable to `EventReporter`.
This package deliberately does not read hosted-service credentials or send
anything on its own, so a cloned repo can never phone home with someone
else's keys. Transport failures are counted (`forward_failures`), never
raised into a drift-check run.

## Rules

- Legal free tiers only, on your own account; no shared/leaked keys.
- Trial or non-commercial tiers are not production hosting.
- Re-verify quotas on the official page before relying on a number.

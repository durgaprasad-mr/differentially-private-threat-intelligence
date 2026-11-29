# REST service and audit ledger

Install `python -m pip install '.[service]'`. Open two terminals in the repository root and activate the same Python environment in both.

### Configure the synthetic feed

In the first terminal, generate separate tokens for the analyst and auditor. Keep this terminal open for the requests below. The configuration grants each identity access to the bundled `demo` dataset and stores only the token hashes.

```bash
export ANALYST_TOKEN=$(python -c 'from secrets import token_urlsafe; print(token_urlsafe(32))')
export AUDITOR_TOKEN=$(python -c 'from secrets import token_urlsafe; print(token_urlsafe(32))')
python - <<'PY'
from hashlib import sha256
from pathlib import Path
import json
import os

config = {
    "database": "dpti-roles-demo.sqlite3",
    "datasets": {
        "demo": {
            "path": "examples/synthetic-threats.csv",
            "budget": {"epsilon": 2.0, "delta": 0.0},
        }
    },
    "identities": {
        role: {
            "role": role,
            "datasets": ["demo"],
            "token_sha256": sha256(os.environ[variable].encode()).hexdigest(),
        }
        for role, variable in [("analyst", "ANALYST_TOKEN"), ("auditor", "AUDITOR_TOKEN")]
    },
}
with Path("dpti-roles.local.json").open("x", encoding="utf-8") as output:
    json.dump(config, output, indent=2)
PY
```

In the second terminal, start the service and leave it running.

```bash
dpti-serve dpti-roles.local.json
```

### Release a count and inspect its audit record

Back in the first terminal, submit a count as the analyst. Generate a new UUID for each new release. To retry this release, reuse the same payload and analyst token to retrieve the stored result without another charge.

```bash
BASE=http://127.0.0.1:8000/v1/datasets/demo
REQUEST_ID=$(python -c 'from uuid import uuid4; print(uuid4())')
PAYLOAD=$(printf '{"request_id":"%s","query":"count","epsilon":0.4}' "$REQUEST_ID")
curl -fsS "$BASE/query" -H "Authorization: Bearer $ANALYST_TOKEN" \
  -H 'Content-Type: application/json' --data "$PAYLOAD"

curl -fsS "$BASE/audit" -H "Authorization: Bearer $AUDITOR_TOKEN"
```

The first response contains the noisy count. In the auditor's response, find the entry in `releases` with the same `request_id`. It records `principal` and `role` as `analyst`, `query` as `count`, and `epsilon` as `0.4`.

### Check the role boundaries

Run these in the same terminal. Each command prints the HTTP status. Expect `403` for both the analyst reading the audit log and the auditor requesting a release.

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/audit" \
  -H "Authorization: Bearer $ANALYST_TOKEN"
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/query" \
  -H "Authorization: Bearer $AUDITOR_TOKEN" \
  -H 'Content-Type: application/json' --data "$PAYLOAD"
```

| Operation | Access |
| --- | --- |
| `GET /healthz` | Public process liveness |
| `POST /v1/datasets/{name}/query` | Dataset-scoped analyst or admin |
| `GET /v1/datasets/{name}/audit?after=0&limit=50` | Dataset-scoped auditor or admin |

The query accepts `count`, `sum`, `mean`, or `histogram` plus epsilon and optional delta. Field, maximum, histogram range, and bin count are public fixed dataset settings. Set `role_budgets` on a dataset to apply additional caps to a role across its authorized identities. Its global cap applies across roles.

The ledger stores charges and noisy results in one transaction before replying. Exhausted queries return HTTP 429. Reusing a UUID with different parameters returns HTTP 409. The audit endpoint reports cumulative spend and paginates release records with UTC timestamps, principal, role, request ID, query, epsilon, and delta. Raw rows are excluded from the ledger and audit payload. The audit report supports operator review and evidence export.

Use a dedicated ledger on local durable storage. Preserve it across restart and back it up consistently with SQLite's write-ahead log. The service rejects policy changes for a dataset already registered in the ledger. Assign one stable privacy identity to overlapping data and account for releases made elsewhere. Protect tokens, raw files, and the ledger with operating-system permissions. Put the service behind a TLS reverse proxy before remote access. The default server binds to loopback. Formal compliance depends on the wider deployment and governance process.

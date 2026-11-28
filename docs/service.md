# REST service and audit ledger

Install `python -m pip install '.[service]'`. Start from the repository root and generate a configuration for the bundled synthetic feed. This example creates credentials for a single operator with both release and audit access. Keep the printed token in your local shell.

```bash
python - <<'PY'
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
import json

token = token_urlsafe(32)
config = {
    "database": "dpti-demo.sqlite3",
    "datasets": {
        "demo": {
            "path": "examples/synthetic-threats.csv",
            "budget": {"epsilon": 2.0, "delta": 0.0},
        }
    },
    "identities": {
        "operator": {
            "role": "admin",
            "datasets": ["demo"],
            "token_sha256": sha256(token.encode()).hexdigest(),
        }
    },
}
path = Path("dpti-service.local.json")
with path.open("x", encoding="utf-8") as output:
    json.dump(config, output, indent=2)
print(token)
PY

dpti-serve dpti-service.local.json
```

From another shell, set `DPTI_TOKEN` to the printed token. Include an independently generated UUID for each new release, and reuse it when retrying that release. The same principal, dataset, UUID, and query parameters return the stored noisy result without a new charge.

```bash
REQUEST_ID=$(python -c "from uuid import uuid4; print(uuid4())")
curl -fsS http://127.0.0.1:8000/v1/datasets/demo/query \
  -H "Authorization: Bearer $DPTI_TOKEN" -H 'Content-Type: application/json' \
  --data "{\"request_id\":\"$REQUEST_ID\",\"query\":\"count\",\"epsilon\":0.4}"

curl -fsS http://127.0.0.1:8000/v1/datasets/demo/audit \
  -H "Authorization: Bearer $DPTI_TOKEN"
```

| Operation | Access |
| --- | --- |
| `GET /healthz` | Public process liveness |
| `POST /v1/datasets/{name}/query` | Dataset-scoped analyst or admin |
| `GET /v1/datasets/{name}/audit?after=0&limit=50` | Dataset-scoped auditor or admin |

The query accepts `count`, `sum`, `mean`, or `histogram` plus epsilon and optional delta. Field, maximum, histogram range, and bin count are public fixed dataset settings. Set `role_budgets` on a dataset to apply additional caps to a role across its authorized identities. Its global cap applies across roles.

The ledger stores charges and noisy results in one transaction before replying. Exhausted queries return HTTP 429. Reusing a UUID with different parameters returns HTTP 409. The audit endpoint reports cumulative spend and paginates release records with UTC timestamps, principal, role, request ID, query, epsilon, and delta. Raw rows are excluded from the ledger and audit payload. The audit report supports operator review and evidence export.

Use a dedicated ledger on local durable storage. Preserve it across restart and back it up consistently with SQLite's write-ahead log. The service rejects policy changes for a dataset already registered in the ledger. Assign one stable privacy identity to overlapping data and account for releases made elsewhere. Protect tokens, raw files, and the ledger with operating-system permissions. Put the service behind a TLS reverse proxy before remote access. The default server binds to loopback. Formal compliance depends on the wider deployment and governance process.

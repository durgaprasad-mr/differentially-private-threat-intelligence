"""REST service for authenticated releases against operator-configured datasets."""

import argparse
import json
import os
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from fractions import Fraction
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from opendp.mod import OpenDPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from .analytics import CountQuery, HistogramQuery, MeanQuery, SumQuery
from .analytics.bins import numeric_value
from .data import ThreatIntelligenceFeed

Role = Literal["analyst", "auditor", "admin"]
Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")]


class BudgetPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epsilon: Annotated[FiniteFloat, Field(gt=0)]
    delta: Annotated[FiniteFloat, Field(ge=0, lt=1)] = 0.0


class DatasetPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Path
    budget: BudgetPolicy
    role_budgets: dict[Role, BudgetPolicy] = Field(default_factory=dict)
    column: Name = "severity"
    maximum: Annotated[FiniteFloat, Field(gt=0)] = 10
    histogram_range: tuple[FiniteFloat, FiniteFloat] = (0, 10)
    bins: Annotated[int, Field(ge=1, le=1000)] = 5

    @model_validator(mode="after")
    def validate_range(self) -> "DatasetPolicy":
        if not self.histogram_range[0] < self.histogram_range[1]:
            raise ValueError("histogram_range must be increasing")
        return self


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role
    token_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    datasets: frozenset[Name]


class ServiceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    database: Path
    datasets: dict[Name, DatasetPolicy]
    identities: dict[Name, Identity]

    @model_validator(mode="after")
    def validate_credentials(self) -> "ServiceConfig":
        hashes = {identity.token_sha256 for identity in self.identities.values()}
        if not self.datasets or not hashes or len(hashes) != len(self.identities):
            raise ValueError("configure datasets and identities with distinct token hashes")
        if any(
            not identity.datasets <= self.datasets.keys() for identity in self.identities.values()
        ):
            raise ValueError("identity refers to an unconfigured dataset")
        return self


class ReleaseRequest(BudgetPolicy):
    query: Literal["count", "sum", "mean", "histogram"]
    request_id: UUID


_SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    name TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, policy TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS budgets (
    dataset TEXT NOT NULL, scope TEXT NOT NULL, epsilon TEXT NOT NULL, delta TEXT NOT NULL,
    PRIMARY KEY(dataset, scope)
);
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    dataset TEXT NOT NULL, principal TEXT NOT NULL, role TEXT NOT NULL,
    request_id TEXT NOT NULL, query TEXT NOT NULL, parameters TEXT NOT NULL,
    epsilon REAL NOT NULL, delta REAL NOT NULL, result TEXT NOT NULL,
    UNIQUE(dataset, principal, request_id)
);
CREATE INDEX IF NOT EXISTS releases_by_dataset ON releases(dataset, id);
"""


class ReleaseLedger:
    """Persist releases, audit metadata and exact budget charges in SQLite."""

    def __init__(self, path: Path, datasets: dict[str, DatasetPolicy]) -> None:
        self.path = path
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(descriptor)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            with db:
                db.execute("BEGIN IMMEDIATE")
                for name, policy in datasets.items():
                    registered = db.execute(
                        "SELECT policy FROM datasets WHERE name = ?", (name,)
                    ).fetchone()
                    policy_json = json.dumps(policy.model_dump(mode="json"), sort_keys=True)
                    if registered is None:
                        db.execute(
                            "INSERT INTO datasets(name, path, policy) VALUES (?, ?, ?)",
                            (name, str(policy.path), policy_json),
                        )
                    elif registered["policy"] != policy_json:
                        raise ValueError(f"configured policy for dataset {name} changed")

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def spent(db: sqlite3.Connection, dataset: str, scope: str) -> tuple[Fraction, Fraction]:
        row = db.execute(
            "SELECT epsilon, delta FROM budgets WHERE dataset = ? AND scope = ?",
            (dataset, scope),
        ).fetchone()
        return tuple(map(Fraction, row)) if row else (Fraction(0), Fraction(0))

    def release(
        self,
        name: str,
        policy: DatasetPolicy,
        principal: str,
        role: Role,
        request: ReleaseRequest,
    ) -> dict:
        request_id = str(request.request_id)
        parameters = request.model_dump_json()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT parameters, result FROM releases "
                "WHERE dataset = ? AND principal = ? AND request_id = ?",
                (name, principal, request_id),
            ).fetchone()
            if prior:
                if prior["parameters"] != parameters:
                    raise HTTPException(409, "request_id was already used with other parameters")
                return json.loads(prior["result"])

            expenses = (Fraction(str(request.epsilon)), Fraction(str(request.delta)))
            caps = {"dataset": policy.budget}
            if role in policy.role_budgets:
                caps[role] = policy.role_budgets[role]
            totals = {}
            for scope, budget in caps.items():
                old_epsilon, old_delta = self.spent(db, name, scope)
                epsilon, delta = old_epsilon + expenses[0], old_delta + expenses[1]
                if epsilon > Fraction(str(budget.epsilon)) or delta > Fraction(str(budget.delta)):
                    raise HTTPException(429, "privacy budget exhausted")
                totals[scope] = (str(epsilon), str(delta))

            result = {
                "dataset": name,
                "request_id": request_id,
                "query": request.query,
                "epsilon": request.epsilon,
                "delta": request.delta,
                "result": _compute(policy, request),
            }
            encoded = json.dumps(result, allow_nan=False)
            db.execute(
                "INSERT INTO releases("
                "dataset, principal, role, request_id, query, parameters, epsilon, delta, result"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name,
                    principal,
                    role,
                    request_id,
                    request.query,
                    parameters,
                    request.epsilon,
                    request.delta,
                    encoded,
                ),
            )
            db.executemany(
                "INSERT INTO budgets VALUES (?, ?, ?, ?) ON CONFLICT(dataset, scope) DO UPDATE "
                "SET epsilon=excluded.epsilon, delta=excluded.delta",
                [(name, scope, *cost) for scope, cost in totals.items()],
            )
            return result

    def audit(self, name: str, after: int, limit: int) -> dict:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            epsilon, delta = self.spent(db, name, "dataset")
            rows = db.execute(
                "SELECT id, created_at, principal, role, request_id, query, epsilon, delta "
                "FROM releases WHERE dataset = ? AND id > ? ORDER BY id LIMIT ?",
                (name, after, limit),
            )
            return {
                "spent": {"epsilon": float(epsilon), "delta": float(delta)},
                "releases": [dict(row) for row in rows],
            }


def _compute(policy: DatasetPolicy, request: ReleaseRequest) -> float | dict:
    feed = ThreatIntelligenceFeed(policy.path)
    cost = (request.epsilon, request.delta or None)
    if request.query == "count":
        return CountQuery(*cost).execute(feed.indicators)
    data = [numeric_value(row.get(policy.column)) for row in feed]
    if request.query == "histogram":
        result = HistogramQuery(*cost, policy.bins, policy.histogram_range).execute(data)
        return {key: array.tolist() for key, array in result.items()}
    query_type = SumQuery if request.query == "sum" else MeanQuery
    return query_type(*cost, policy.maximum).execute(data)


def create_app(config: ServiceConfig) -> FastAPI:
    """Create a service using a trusted configuration and a persistent ledger."""
    config = config.model_copy(deep=True)
    config.database = config.database.resolve()
    for policy in config.datasets.values():
        policy.path = policy.path.resolve()
        if policy.path == config.database:
            raise ValueError("dataset path and ledger path must be different")
    ledger = ReleaseLedger(config.database, config.datasets)
    app = FastAPI(title="DPTI Threat Intelligence API", version="1")

    def authenticate(authorization: str = Header(default="")) -> tuple[str, Identity]:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and 32 <= len(token) <= 512:
            token_digest = sha256(token.encode()).hexdigest()
            for principal, identity in config.identities.items():
                if compare_digest(identity.token_sha256, token_digest):
                    return principal, identity
        raise HTTPException(401, "bearer token required", headers={"WWW-Authenticate": "Bearer"})

    def authorized_dataset(name: str, identity: Identity, roles: set[str]) -> DatasetPolicy:
        if identity.role not in roles:
            raise HTTPException(403, "insufficient role")
        if name not in identity.datasets:
            raise HTTPException(404, "dataset not configured")
        return config.datasets[name]

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/v1/datasets/{name}/query")
    def release(
        name: str, request: ReleaseRequest, user: tuple[str, Identity] = Depends(authenticate)
    ) -> dict:
        principal, identity = user
        policy = authorized_dataset(name, identity, {"analyst", "admin"})
        try:
            return ledger.release(name, policy, principal, identity.role, request)
        except (OSError, ValueError, OverflowError, OpenDPException, sqlite3.Error):
            raise HTTPException(503, "aggregate unavailable") from None

    @app.get("/v1/datasets/{name}/audit")
    def audit(
        name: str,
        after: int = Query(default=0, ge=0, le=2**63 - 1),
        limit: int = Query(default=50, ge=1, le=500),
        user: tuple[str, Identity] = Depends(authenticate),
    ) -> dict:
        policy = authorized_dataset(name, user[1], {"auditor", "admin"})
        try:
            return {
                "dataset": name,
                "budget": policy.budget.model_dump(),
                **ledger.audit(name, after, limit),
            }
        except sqlite3.Error:
            raise HTTPException(503, "audit unavailable") from None

    return app


def main(argv: Sequence[str] | None = None) -> int:
    """Run the REST API with an operator-provided JSON configuration."""
    import uvicorn

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    try:
        config = ServiceConfig.model_validate_json(args.config.read_text(encoding="utf-8"))
        root = args.config.resolve().parent
        config.database = root / config.database
        for policy in config.datasets.values():
            policy.path = root / policy.path
        app = create_app(config)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))
    uvicorn.run(app, host=args.host, port=args.port)
    return 0

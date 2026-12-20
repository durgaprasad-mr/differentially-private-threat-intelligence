# Persistent CLI privacy budget

The `dpti` command creates an in-memory accountant for each invocation. This proposal adds an opt-in SQLite ledger so separate invocations can share one row-level privacy budget. The existing [REST service ledger](service.md) provides a model for atomic charging and replay. The proposed CLI would use a separate local ledger with its own schema version. Operators should use one authority for all releases from overlapping data, or centrally allocate budget shares whose sum stays within the shared caps before releasing anything.

## Dataset registration

An operator would register a stable, opaque dataset ID, a source location, and cumulative epsilon and delta caps in trusted local configuration. Each release would select the registered ID and a caller-generated UUID. A ledger-backed invocation would resolve its input through the registration and reject an additional arbitrary feed path. The configuration and ledger would be writable only by the trusted operator.

The accounting scope represents the row population. A relocated file or overlapping snapshot keeps the same scope. The operator records each immutable input revision with an opaque label, distinct from the budget identity, and resolves it to a file using local configuration. A retry uses the original revision label. File names, inferred schemas, and content do not define a new budget. Separate identities are appropriate only where the operator can justify independent row populations. The ledger rejects a conflicting policy for a registered ID. For an existing dataset, record prior release costs at registration or allocate caps only from its remaining budget.

Ledger-backed mode requires an explicitly initialized ledger. Missing files, an unexpected schema, or incompatible policies fail closed. Back up the ledger using SQLite's consistent backup mechanism and retain a recovery record of committed releases. Resume publication after a restore only once the operator verifies that the restored state includes every charge committed before the failure. Keep the database, journal files, and registry on local durable storage with restricted permissions.

## Privacy accounting

The [existing privacy model](privacy-theory.md) uses add/remove adjacency for one row. The ledger preserves each query's mechanism and sensitivity. A count changes by at most one. A fixed-bin histogram changes at most one coordinate by one. Sums retain OpenDP's sensitivity bound for the public clipping interval. A mean splits its requested parameters between a bounded sum and a count, with the ledger charging the total once.

Choose the query type, bounds, bins, epsilon, and delta independently of the data. The ledger adds the validated epsilon and delta of each new release to its dataset totals using exact arithmetic. Following the existing accountant, convert the validated mechanism parameters to rational values from their canonical decimal strings, with delta set to zero when omitted. Store the normalized values used by the mechanism so a retry can compare requests consistently. Refuse any release that would exceed either cap. Aggregate only the modeled noisy output and public request metadata for publication. Keep parser diagnostics, timing, ledger state, and raw rows inside the trusted boundary.

For example, two independent noisy counts of the same synthetic feed costing (0.4, 0) and (0.3, 0) would spend (0.7, 0) of a cap of (1.0, 0). A third request costing (0.4, 0) would be denied. Retrying either original request ID would return the same committed noisy result and leave spend at (0.7, 0).

## Commit before publishing

1. Validate the request and select the registered immutable revision. Canonicalize the query and public parameters together with the revision label. The ledger stores this description, the exact costs, and the serialized noisy result. Paths and raw rows stay outside the ledger.
2. Start a SQLite `BEGIN IMMEDIATE` transaction. Look up the request ID within the dataset's accounting scope. For an identical request, return the stored result. For conflicting parameters or a different revision, reject the request.
3. For a new request, check both budget caps, then compute and serialize the noisy result with the writer transaction open. Use the same mechanism used by the ordinary CLI. Record the result and update the budget in that transaction. Commit before writing any result to stdout.
4. On any failure before commit, roll back and emit no result. If stdout fails or the process exits after commit, keep the charge. Retrying the same request reads the committed result without re-running the mechanism. A new request ID asks for a fresh release and consumes budget again.

SQLite permits one writer at a time, so two CLI processes cannot both spend the same remaining budget. The first implementation can hold the writer lock through computation, as the service does. This keeps admission, sampling, and accounting atomic at the cost of throughput. Use a bounded busy timeout. On timeout, fail without publishing and let the caller retry with the same request ID. Multi-host coordination is outside this CLI proposal.

## Synthetic verification plan

| Scenario | Expected behavior |
| --- | --- |
| Run the count example in separate subprocesses against one ledger | Charges survive exit, exact decimal totals admit a request at the cap, and the next request emits no result. |
| Race two new requests with enough remaining epsilon or delta for only one | Exactly one release is committed and published, and the ledger matches the winning cost. |
| Race or retry the same request ID | Both successful callers receive identical serialized output, with one computation and one charge. A conflicting revision or query is rejected. |
| Interrupt the process after sampling, during commit, and after commit but before stdout | A retry either performs the first committed release or replays it. No uncharged result is published. |
| Trigger parsing, mechanism, serialization, or ledger errors | No aggregate reaches stdout. Failures before a successful commit leave no charge or result. |
| Move a synthetic feed or register an overlapping revision | Requests still spend against the same scope. A retry for an older revision returns the original result. |
| Inspect the ledger using synthetic rows containing distinctive markers | The ledger contains only accounting metadata and noisy outputs. No raw markers, absolute feed paths, or exact aggregate intermediates are present. |
| Invoke the existing CLI without ledger options | Output format and behavior remain compatible. |

The existing `examples/synthetic-threats.csv` fixture is sufficient for separate-process and retry checks. Use a deterministic test double only to count mechanism invocations or inject faults. Keep the real OpenDP mechanism in end-to-end smoke tests and compare replayed bytes against the original response.

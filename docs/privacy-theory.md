# Privacy model

Two input datasets are adjacent if they differ by the addition or removal of one row. A mechanism provides (ε, δ)-differential privacy when, for every adjacent pair A and B and every set of possible outputs S, the probability of an output in S on A is at most exp(ε) times the corresponding probability on B plus δ.

A row may contain information about several people or systems, and several rows may describe the same entity or organization. The guarantee is row-level. Protecting an entity across multiple rows requires a separate contribution bound and privacy analysis.

## Mechanisms and public parameters

- **Laplace** is used when delta is omitted. With delta supplied, the library uses **Gaussian** noise calibrated through zero-concentrated differential privacy and checked against the requested (ε, δ) using OpenDP.
- **Counts** change by at most one between adjacent inputs. For a **histogram**, each row contributes to at most one public bin. Both negative noisy counts and counts larger than the feed can arise. Histogram counts are floored at zero as post-processing.
- **Sums** clip each contribution to the public interval and use OpenDP's sensitivity bound for floating-point summation. **Means** split both budget parameters across a noisy sum and a noisy count, so the true denominator stays private.
- **Quantiles** count clipped values into a public grid, release that histogram once (sensitivity one), and read the quantile off the noisy CDF as post-processing. Noising a quantile directly would need sensitivity equal to the full public width and is far less accurate at the same epsilon. **Selection** via `ExponentialMechanism.select` relies on a fixed public option set and an upper bound on the maximum change in each score.

Choose epsilon, delta, bounds, and bin edges independently of the private data. Treat missing and non-finite numeric inputs as zero or define another public, row-by-row preprocessing rule. An empty valid input is eligible for the same measurements as a nonempty input.

## Composition and release boundaries

Sequential releases on overlapping rows add their epsilon and delta costs. The in-memory budget enforces this bound for a single `DPAnalytics` instance. Basic, parallel, and advanced composition utilities can also be used to calculate bounds. Parallel composition assumes a record can affect at most one independently assigned partition. The advanced helper uses the standard bound with an extra public delta and falls back to basic composition when it is tighter.

Keep raw data, parser failures, timing, and other diagnostics inside the trusted environment. Share the aggregate output and its public configuration. Track all outputs for a dataset across processes, CLI runs, and copies. The local budget does not persist across runs, impose access controls, or protect the raw feed.

## Window and model releases

The public event grid and the public category-by-severity grid each use add/remove sensitivity one in both L1 and L2 distance. One record can change one coordinate by at most one. Bounded count accumulation, non-negative clipping, and model predictions preserve the release bound. With fixed, disjoint time windows and one eligible contribution per row, live releases use parallel composition across windows. Timing, Dask internals, exact partial counts, and audit access belong inside the appropriate trusted boundary.

# Contributing

## Find a contribution

- [Good first issues][first] cover small changes such as synthetic examples, documentation, and focused tests.
- [Help wanted][help] covers privacy design, streaming and distributed systems, and experiments. A design note or a baseline measurement can be a useful first pull request.

Comment on an issue when you want to take it on. Use the [issue chooser][new] to report a bug or propose a research or feature change. Keep examples synthetic and describe the result someone else can reproduce.

[first]: https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22
[help]: https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22
[new]: https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues/new/choose

## Local setup

From the repository root, use Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,scale,service,research]'
python -m pytest --cov=dpti
python -m black --check src tests examples
python -m isort --check-only src tests examples
python -m flake8 src tests examples --max-line-length=100 --extend-ignore=E203
```

You can run `pre-commit install` to check changes before each commit.

## Pull requests

1. Fork the repository and create a branch for one change.
2. Include a focused regression test for a bug fix or examples for a new API.
3. For privacy changes, state the adjacency model, public parameters, sensitivity bound, and composition cost.
4. Run the local checks and open a pull request linking the relevant issue.

Contributions are made under the repository's [MIT License](LICENSE).

# Contributing

Check [good first issues](https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) for scoped tasks. Comment on an issue if you plan to take it on. For a new idea, open an issue describing the use case and the change you propose. Use synthetic examples in issues, tests, and pull requests.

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

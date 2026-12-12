# Contributing

## Run and check

Run a change against the databases and workloads it touches, and check its numbers and plots:

```sh
./bench
```

A run only measures what has no results yet, so delete the results files of what you changed first. A workload with 100M rows can take hours: while working on something else, take it out of `WORKLOADS` in `bench.py` for that run.

Results and plots from a full run on the reference machine go in a pull request of their own, apart from any code change.

## Commits

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org), and so do pull request titles:

```
<type>(<scope>): <description>
```

The scope is optional.

| Type | For |
|---|---|
| `feat` | A new feature |
| `fix` | A bug fix |
| `perf` | A speedup |
| `refactor` | A change that neither adds a feature nor fixes a bug |
| `docs` | Documentation only |
| `test` | Tests only |
| `build` | The build or dependencies |
| `ci` | The CI workflows |
| `chore` | Anything else, such as new results |
| `revert` | Undoing an earlier commit |

CI checks every commit message, and each pull request's title. To check them before each commit too, run:

```sh
git config core.hooksPath .githooks
```

A commit message needs only its subject line: the explanation goes in the pull request's description. Don't add `Co-Authored-By` trailers for AI tools.

## Pull requests

Open pull requests against `master`, and keep each one to a single change. The description explains it: what changes and why, how, what it may break, and how it was verified.

Pull requests are squash-merged once CI passes. The branch becomes one commit on `master`, with the pull request's title as its subject and its description as its body, so the history has one commit per change, with its explanation.

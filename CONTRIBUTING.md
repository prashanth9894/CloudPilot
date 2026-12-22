# Contributing

Read [AGENTS.md](AGENTS.md) and [project status](docs/PROJECT_STATUS.md). Choose a bounded change with a requirement ID and a reproducible acceptance case. Check Git status before editing. Branch from the intended base and keep unrelated work separate.

- Describe the problem, affected boundaries, data changes, security implications and rollback path.
- Keep public HTTP handlers thin. Use typed services, explicit dependencies and scoped transactions. Check authorization on every protected read and mutation. Include tests for denied actions.
- Use the established UI tokens and accessible primitives. Identify samples. Confirm risky actions and supply useful loading, error and empty states.
- Commit migration code and lock changes with the feature. Never edit an applied migration. Never add secrets, generated environments or cloud state to Git.
- Run the [test matrix](docs/development/testing.md). Include reproducible results, screenshots for UI changes and any gaps in the review. Update the handbook, progress tracker and changelog.
- Deployment is a distinct approval step. CI checks do not publish artifacts or provision infrastructure.

## Getting started

Follow the [Windows setup](docs/development/windows.md) and [test strategy](docs/development/testing.md). Start with a reproducible documentation or test improvement; discuss larger changes in an issue before implementation. Use a topic branch and open a pull request with evidence. Report security issues using [SECURITY.md](SECURITY.md). Follow [community standards](CODE_OF_CONDUCT.md). Licensing remains pending maintainer review; do not assume redistribution rights or submit third-party code without permission.

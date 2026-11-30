---
phase: implementation
title: Implementation Guide
description: Technical implementation notes, patterns, and code guidelines
---

# Implementation Guide

## Development Setup
**How do we get started?**

- Prerequisites and dependencies
- Environment setup steps
- Configuration needed
- **pre-commit:** Install and enable hooks for local development: `pip install pre-commit` (or equivalent), then `pre-commit install`. Run `pre-commit run --all-files` to check the whole repo. The same checks run in CI/CD on every push and pull request.

## Code Structure
**How is the code organized?**

- Directory structure
- Module organization
- Naming conventions

## Implementation Notes
**Key technical details to remember:**

### Core Features
- Feature 1: Implementation approach
- Feature 2: Implementation approach
- Feature 3: Implementation approach

### Patterns & Best Practices
- Design patterns being used
- Code style guidelines
- Common utilities/helpers

## Quality Gates & CI/CD
**What runs before code is merged?**

- **pre-commit:** Used for development and run in CI/CD. All pre-commit hooks must pass on every push and pull request; configure locally with `pre-commit install`.
- **Python tests:** `python -m unittest discover -s tests -v` after installing `api/requirements.txt`; runs on push and pull_request.
- **Web lint:** In `web/`, `corepack enable`, `yarn install --immutable`, then `yarn format-check` (Prettier) and `yarn lint-check` (ESLint); runs on push and pull_request.
- **Docker images:** Built in CI/CD for all branches and for `main`. The image is built from `docker/Dockerfile` (build context: repo root) to verify the image builds successfully. Image build runs on push and pull_request.
- **Merge requirements:** All checks (pre-commit, Python tests, web lint and Docker build) must pass before merging to `main`. Configure branch protection so that required status checks pass and (optionally) PRs are up to date with the base branch.

## Integration Points
**How do pieces connect?**

- API integration details
- Database connections
- Third-party service setup

## Error Handling
**How do we handle failures?**

- Error handling strategy
- Logging approach
- Retry/fallback mechanisms

## Performance Considerations
**How do we keep it fast?**

- Optimization strategies
- Caching approach
- Query optimization
- Resource management

## Security Notes
**What security measures are in place?**

- Authentication/authorization
- Input validation
- Data encryption
- Secrets management

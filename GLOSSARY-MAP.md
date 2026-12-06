# Glossary Map

## Contexts

- [Build harness](./docs/glossary/build.md): the simulator, evaluation and comparison machinery the team builds and runs.
- [Agent domain](./docs/glossary/agent-domain.md): the inventory and marketplace vocabulary the agent reasons in and writes into its **Record**s.

## Relationships

- **Build harness → Agent domain**: the harness emits an **Observation stream** expressed in the agent's vocabulary, and validates the agent's **Record** claims against it.
- **Agent domain → Build harness**: the agent's decisions and **Record**s are scored by the harness as one **Arm** of a **Run**.
- Shared term: **Campaign** — the harness generates it and the agent reasons about it. Its dates are assumptions in both contexts.

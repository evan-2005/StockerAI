# Domain documentation

Start with the [glossary map](../../GLOSSARY-MAP.md). It describes how the two contexts interact.

- For simulator, evaluation, and comparison work, read the [build harness glossary](../glossary/build.md).
- For inventory, marketplace, and agent record terminology, read the [agent domain glossary](../glossary/agent-domain.md).

Read both glossaries when a change crosses the boundary. Use the relevant glossary's terms in issues, proposals, code, and tests. When the team settles a new term, record it in the glossary for the context that owns it.

Keep project-wide architecture decision records in `docs/adr/`. Create the directory with the first decision. Before proposing a change, read any relevant records there and in the affected module's own `docs/adr/`, if present. If a proposal revisits a recorded decision, cite the decision and explain why.

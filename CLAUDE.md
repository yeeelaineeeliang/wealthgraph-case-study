Continue the Wealth Graph implementation from its current state. Create the
project-level wealthgraph-auditor subagent using the definition I provide below.

After each part is ready for review, invoke the auditor before calling it
complete. Give it the original assessment PDF, the part number, the exact
commit or working-tree snapshot, and paths to the relevant code, raw evidence,
and outputs. Ask it to inspect those artifacts before reading your summary.

For REVISE, fix the material findings and rerun the affected checks. For BLOCKED,
record what evidence or input is missing and continue independent work. If time
runs out, carry unresolved findings into the write-up. Keep the verdict and
its evidence in DECISIONS.md. Recheck Part 1's operating-company share after
Part 3 is finalized if it depends on that classifier.

## Correct foundational mistakes at the source

When you discover a material error, identify the underlying assumption,
design decision, or data model that caused it. If the design is sound and
the defect is local, fix it locally. If the foundation is wrong, rebuild
the affected components, including the full pipeline if necessary.

Preserve raw evidence, hand labels, and independently verified components.
Regenerate outputs that depended on the flawed logic, rerun the relevant
checks, and record what changed and why in DECISIONS.md.

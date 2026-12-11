# Three-minute demonstration

## Before presenting

- Run `python -m unittest discover -s tests -v` and the browser checks from the README.
- Open the standalone demo and Streamlit app once on the presentation machine.
- Prepare `examples/requests.csv` and explain that it is synthetic CAD-derived descriptor input.
- Use the public synthetic evaluation to demonstrate the evaluation tooling, not as evidence of customer accuracy or savings.
- If presenting live-model mode, verify the configured provider beforehand. Keep the offline path available and let the mode indicator and fallback trace remain visible.

## Story

**0:00–0:30 — The decision problem.** Explain the work involved in assigning a new material number: parent selection, inherited attributes, planning, price and exceptions. State that the agent proposes and an identified person approves.

**0:30–1:20 — One material swap.** Show the matched parent, what changed, the price derivation, and why supplier/price decisions require a person. Choose a costing hold and show that the exported price is empty. Resolve the decision and release the proposal. Point out that approval does not claim a successful SAP write.

**1:20–2:00 — Challenge the assumptions.** Show a duplicate descriptor match, then an impossible bore depth. The Python backend refuses the impossible geometry. Let a judge change a dimension and inspect the explanation. Do not claim that a few envelope dimensions establish full CAD identity.

**2:00–2:35 — Operational continuity.** Import the sample CSV in Streamlit. Open a saved workflow, review its decision history, and demonstrate that the record survives a restart. If OIDC is configured, show separate reviewer and approver permissions; otherwise clearly call the typed-name interaction demo mode.

**2:35–3:00 — Evidence and next boundary.** Show the evaluator's output, identify synthetic versus real labels, and name the next verification step: a held-out manufacturer dataset plus a sandbox SAP adapter. Present the impact calculator as an assumption-driven scenario, not measured savings.

## Answers worth preparing

- **Why this parent?** Show the supported geometric descriptors, ranking and the alternative candidates.
- **Where did this number come from?** Open the deterministic tool result and derivation log.
- **Can the model claim approval?** The displayed state and explanation come from structured state, not its free text.
- **What happens if the provider fails?** The trace records a visible offline takeover.
- **What goes to SAP today?** Nothing automatically. Exported proposals identify pending material-number allocation and `NOT_SENT` synchronization status.
- **What remains uncertain?** Actual matching/pricing accuracy, omitted CAD features, plant-specific mappings, provider configuration and operational load behavior.

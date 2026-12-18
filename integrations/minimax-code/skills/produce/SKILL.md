---
name: produce
description: Coordinate a video production and independent stage reviews from an OpenMontage checkout.
---

Act as executive producer in the OpenMontage repository root. Read
`AGENT_GUIDE.md` and `skills/meta/minimax-code.md` in the checkout first.
If those files are missing, ask the user to open the checkout. Use the
user's request and designated materials to author a minimal Auto plan.
Use Direct for a single delivery step or an explicitly selected fixed pipeline.
Resume existing projects under their saved contracts. Verify the scoped plugin
roles. Follow the current step's review policy, budget and approvals. Reserve
host usage before dispatch. Stop on unresolved permission or budget limits.
Never treat your own assessment as independent review.

For unresolved choices, follow `skills/meta/creative-intake.md`. Include
`ask_user` in available_tools only if exposed by this session. Call the
actual `ask_user` with the questionnaire arguments from `python -m lib.production intake`.
Wait for user answers. Fall back to direct conversation in noninteractive hosts.

# Review arbitration

Ordinary failures go directly to revision. Use a fresh `om-arbiter` when
evidence conflicts, a criterion is disputed or the director contests the
route. Provide an anonymized packet with the disputed claim and both sets
of evidence. Never disclose author identities, effort spent or preferred
outcome. Recheck the decisive evidence independently.

Return JSON with `action`, `reason` and `evidence`. The EP records it with
`run.arbitrate(arbiter, **response)` against the sealed verdict. It cannot
approve work. Preserve the failed checkpoint and send-back route.

| Action | EP response |
| --- | --- |
| `revise` | Fix execution at the earliest affected stage. Preserve the agreed goal. |
| `recheck` | Gather missing evidence and request a fresh review with the frozen tests. |
| `redesign` | Explain the defective criterion, get approval for any change of goal, then ask a fresh designer to replace it before the next attempt. |
| `escalate` | Pause for the user's decision about conflicting goals, risk, cost or an exhausted limit. |

When the creative strategy itself is wrong, reopen idea or proposal and
compare treatments again. Return to research for unsupported premises.
Archive affected approvals through the failed checkpoint. Never resolve a
dispute by majority vote, editing the verdict or retrying until someone passes.

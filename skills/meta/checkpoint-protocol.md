# Auto checkpoint protocol

## When to Use

Use this protocol when starting, saving or resuming any step of an Auto project.
Follow [adaptive production](adaptive-production.md). Keep the approved plan and stage identity intact. Only the coordinator writes checkpoints.

## Protocol

1. Inspect `python -m lib.production status ID`. Use `start ID` before work. Read the returned inputs, outputs, gate, review policy, available tools and limits. Resolve a pause with the user before retrying.
2. Save declared outputs under their exact names. Preserve a decision log for important approvals, cost and provider decisions. Use `approval_policy` for explicit preauthorization. A heartbeat can record partial progress without claiming success.
3. For local work check the actual result and omit an independent verdict. For scheduled review follow [the review protocol](multi-agent-orchestration.md) and preserve the returned review unchanged. A technical failure or a revision is never a passing checkpoint.
4. Submit `python -m lib.production save ID FILE`. The document contains `stage`, `status`, `artifacts` and any required review. At a human gate use `awaiting_human`, present the work, and wait. Only after real approval submit the identical artifacts as `completed` with `human_approved: true`.
5. For a reference analysis use [reference intake](../../docs/reference.md). For an authored film preserve the actual frame and playback receipts. Verify every declared export. Publication requires separate user authorization.
6. On resume recover the active checkpoint and any review records. Never replace a frozen plan or fabricate missing acceptance. Keep prior versions in `history/` and observe the revision budget.

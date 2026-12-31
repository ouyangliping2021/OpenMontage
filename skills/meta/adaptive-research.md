# Research only the gap

Write the specific decision that needs evidence. Start with [materials](materials.md).
Skip a separate research step when the task already has the evidence it needs.

| Policy | Action |
| --- | --- |
| none | No research step. Use approved inputs directly. |
| local_only | Resolve from supplied material. Flag gaps and keep the network off. |
| gap_fill | Check local material first. Search only the remaining consequential questions if authorized. |
| deep_research | Require a research step, separate sources and independent checks for high-risk claims. |

Web access requires both network and search permission, a listed tool
and remaining budget. For `web_search` and `web_fetch`, record host-native
calls with the usage ledger. The project guard accounts for registered
calls. Stop when the decision is supported. No minimum number of searches
or pages.

Return `evidence_notes` with a nonempty `findings` list. Each item has a short
`claim`, `source` (inventory SHA-256 or approved original HTTP(S) URL) and
`locator` (exact excerpt locator, timecode or web section). Include uncertainty
and conflicting evidence. Do not paste entire documents. For a full review,
give the reviewer read-only access to originals and require `source_checks`
against the submitted claims. A locator proves provenance only. The reviewer
must still determine whether the source supports the claim.

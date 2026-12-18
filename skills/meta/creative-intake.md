# Adaptive creative intake

The coordinator resolves consequential unknowns before planning, in any mode.
First read the user's request and prior answers. Inspect designated material with
[materials](materials.md). Use [reference analysis](video-reference-analyst.md)
for inspiration. A reference does not establish permission to reuse it.

## Choose only consequential questions

Infer reversible details and disclose them under `assumptions`. Never infer
rights, paid usage, permission to upload or willingness to publish. Skip intake
questions for a precise trim or format conversion. For a vague topic, ask about
intent and audience first. Add a question on method, sources, rights or budget
only if it changes the work. A precise existing answer always wins.

## Dispatch the real native tool

1. Prepare a small YAML or JSON file like [this example](../../examples/production/intake.yaml).
   Record the exact request. Put stated facts in `known`, explicit replies in
   `answers`, only consequential gaps in `ask`, and ONLY currently callable tool
   names in `available_tools`. Use `precise_edit: true` for fully specified edits.
   With no `ask` the default gaps are intent and audience. Use `ask: []` when none
   remain. The host understands the conversation and chooses these fields.
2. Run `python -m lib.production intake BRIEF.yaml`. When action is `ask`, invoke
   the reported native tool ONCE with its `arguments` unchanged. MiniMax Code
   uses `ask_user` in questionnaire mode. Claude Code uses `AskUserQuestion`.
   Codex can expose `request_user_input` or `request_user_input_async`.
   The CLI prepares arguments only. Printing them cannot show a questionnaire.
   If tool is null, ask the returned questions in chat. Translate choices for
   another language. Users may type alternatives.
3. Wait for actual replies. A queued request, timeout, skip or suggested default
   does not grant consent. Write actual choices into `answers` keyed by field ID.
   Use the option ID or exact label. Preserve free text for intent and audience.
   For a custom constraint, translate it to an equal or stricter supported policy
   and preserve its original wording in plan constraints. Ask if unclear.
   Repeat until `ready`. Do not ask answered questions again.
4. Carry the returned brief into the plan. For Auto and Direct use
   `python -m lib.production init ID --plan PLAN.yaml --intake BRIEF.yaml`.
   This checks unresolved questions, intent, audience, sources, method and budget.
   Preserve constraints for fixed pipelines in the EP brief and handoffs.
   A cost ceiling or authorization to send data requires a separate explicit
   decision. Keep paid and external operations disabled until then.

Pass only the brief and scoped decisions to production roles. Never attach
conversation history or ask for intake from a blind reviewer.

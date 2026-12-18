"""Build a native questionnaire from gaps identified by the coordinator.

The host owns the user interaction. A proposed choice is never an answer.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from lib.production_plan import Contract, Plan, Text

# Stable option IDs survive localization. Free text is preserved for the brief.
QUESTIONS = {
    "intent": ("目标", "Goal", "希望观众看完后有什么收获？", "What should the audience take away?", {
        "explain": ("理解一个概念", "Understand a concept"),
        "learn": ("学会具体操作", "Learn a procedure"),
        "promote": ("了解产品并考虑使用", "Consider a product"),
        "reflect": ("对一个观点产生思考", "Reflect on an idea")}),
    "audience": ("观众", "Audience", "主要给谁看？", "Who will watch this?", {
        "public": ("普通观众", "General audience"), "students": ("学生", "Students"),
        "customers": ("产品用户", "Product users"), "experts": ("业内人士", "Industry professionals")}),
    "method": ("制作方式", "Method", "希望画面如何制作？", "How should we create the visuals?", {
        "auto": ("在已授权范围内自动选", "Choose within approved limits"),
        "provided_assets": ("只剪辑已有素材", "Edit supplied media only"),
        "code_with_assets": ("代码动画结合已有素材", "Animate supplied media with code"),
        "code_only": ("纯代码绘制动画", "Draw the animation entirely in code")}),
    "sources": ("来源", "Sources", "需要哪些资料来源？", "Which sources should we use?", {
        "local_only": ("仅用本地资料，不联网", "Local files only, offline"),
        "gap_fill": ("先用本地资料，缺口另行确认", "Use local files and ask about gaps"),
        "none": ("无需调研", "No research")}),
    "budget": ("费用", "Budget", "本次的费用限制是什么？", "What spending limit applies?", {
        "free": ("只用免费工具", "Free tools only"),
        "confirm": ("付费前先征得同意", "Ask before spending")}),
    "rights": ("素材用途", "Media use", "对用途不明的素材如何处理？", "How should unclear media be handled?", {
        "reference": ("仅作参考，不进入成片", "Reference only, never include in the export"),
        "exclude": ("排除使用", "Exclude from the project"),
        "review": ("在 Backlot 逐项确认", "Review individually in Backlot")}),
}

class Intake(Contract):
    request: Text
    language: Literal["zh", "en"] | None = None
    available_tools: list[str] = Field(default_factory=list)
    known: dict[str, Text] = Field(default_factory=dict)
    answers: dict[str, Text] = Field(default_factory=dict)
    assumptions: list[Text] = Field(default_factory=list)
    # Explicit list of consequential gaps. An empty list means no open decisions.
    ask: list[str] | None = None
    precise_edit: bool = False

    def prepare(self):
        lang = self.language or ("zh" if re.search(r"[一-鿿]", self.request) else "en")
        idx = int(lang == "en")
        pending = self.ask
        if pending is None:
            pending = [] if self.precise_edit else ["intent", "audience"]
        if (set(pending) | self.answers.keys() | self.known.keys()) - QUESTIONS.keys():
            raise ValueError("Unknown intake field")
        fields = {}
        for key, value in {**self.known, **self.answers}.items():
            choices = QUESTIONS[key][4]
            code = next((k for k, labels in choices.items() if value in labels), value)
            if key in {"intent", "audience"}:
                fields[key] = choices[code][idx] if code in choices else value
            elif code not in choices:
                raise ValueError(f"Map the user's custom {key} answer to a supported policy before freezing")
            else:
                fields[key] = code
        missing = [key for key in dict.fromkeys(pending) if key not in fields]
        brief = {"request": self.request, **fields, "assumptions": self.assumptions}
        if not missing:
            return {"action": "ready", "brief": brief}
        steps = []
        for key in missing[:4]:
            row = QUESTIONS[key]
            steps.append({"id": key, "header": row[idx], "question": row[2+idx], "selectionMode": "single",
                          "options": [{"id": code, "label": labels[idx]} for code, labels in row[4].items()]})
        title = ("确认视频需求", "Video brief")[idx]
        payload = {"action": "ask", "brief": brief, "pending": missing}
        if "ask_user" in self.available_tools:
            return {**payload, "tool": "ask_user", "arguments": {
                "mode": "questionnaire", "async": False, "title": title, "steps": steps}}
        if "AskUserQuestion" in self.available_tools:
            return {**payload, "tool": "AskUserQuestion", "arguments": {"questions": [
                {"question": s["question"], "header": s["header"], "multiSelect": False,
                 "options": [{"label": o["label"], "description": o["label"]} for o in s["options"]]}
                for s in steps]}}
        if "request_user_input_async" in self.available_tools:
            return {**payload, "tool": "request_user_input_async", "arguments": {"questions": [
                {"title": s["question"], "options": [o["label"] for o in s["options"]]} for s in steps]}}
        if "request_user_input" in self.available_tools:
            return {**payload, "tool": "request_user_input", "arguments": {"questions": [
                {"id": s["id"], "header": s["header"], "question": s["question"],
                 "options": [{"label": o["label"], "description": o["label"]} for o in s["options"][:3]]}
                for s in steps[:3]]}}
        return {**payload, "tool": None, "questions": [s["question"] for s in steps]}

    def apply(self, data: dict) -> Plan:
        state = self.prepare()
        if state["action"] != "ready":
            raise ValueError("Wait for the outstanding intake answers")
        brief = state["brief"]
        data = dict(data)
        for key in ("request", "intent", "audience", "method", "sources"):
            field = "research" if key == "sources" else key
            if key not in brief or key == "method" and brief[key] == "auto":
                continue
            if field in data and data[field] != brief[key]:
                raise ValueError(f"Plan conflicts with the user's {key}")
            data[field] = brief[key]
        data["assumptions"] = list(dict.fromkeys([*data.get("assumptions", []), *self.assumptions]))
        if "rights" in brief:
            if "unresolved_media" in data and data["unresolved_media"] != brief["rights"]:
                raise ValueError("Plan conflicts with the user's media usage decision")
            data["unresolved_media"] = brief["rights"]
        plan = Plan.model_validate(data)
        if brief.get("budget") and plan.limits.max_cost_usd:
            raise ValueError("No approved paid budget in this brief")
        if brief.get("sources") == "gap_fill" and plan.permissions.allow_web_search:
            raise ValueError("Ask before searching for gaps")
        return plan

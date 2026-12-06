"""LangChain research assistant. Answers must come from the approved tools.

If ``OPENAI_API_KEY`` is missing, ``answer`` returns a clear error and does
not call a model. The Records retrieved section is built from tool JSON,
including DOI and OpenAlex URLs when the tools returned them.
"""
from __future__ import annotations

import json
import os

from graph.tools import ToolBudget

from app.links import sources_markdown, strip_ungrounded_urls
from app.tools import langchain_tools

MISSING_KEY_MESSAGE = (
    "The research assistant needs an OpenAI API key. Set OPENAI_API_KEY in .env "
    "(see .env.example) and restart the app. Search, trends, and the graph pages "
    "still work without it."
)

SYSTEM_PROMPT = """You are the ResearchGraph research assistant. You answer only from the approved tools.

Rules:
- Call a tool before you state a paper, author, year, count, DOI, or citation. At most 5 tool calls.
- Use only facts that appear in tool JSON. Do not add papers, people, or links from general knowledge.
- If a tool returns no rows, or ok is false, say what is missing. Do not fill the gap.
- When a paper object has doi or openalex_id, include that URL.
- If a tool result has notice "MOCK DATA", start your reply with MOCK DATA. Those rows are the sample corpus, not the live database.
- A cosine score is a similarity value, not a confidence percentage.
- Do not write AQL and do not claim you changed the database.
"""

REFUSAL = (
    "No database records were retrieved for that question, so I cannot answer it from ResearchGraph. "
    "Ask about a title, a paper id such as W100, or an author id such as A1."
)


def llm_configured() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def parse_tool_output(output):
    if isinstance(output, dict):
        return output
    if isinstance(output, str):
        try:
            return json.loads(output)
        except json.JSONDecodeError:
            return {"ok": False, "tool": None, "error": output}
    if isinstance(output, list):
        text = []
        for block in output:
            if isinstance(block, str):
                text.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text.append(block.get("text") or "")
        return parse_tool_output("\n".join(text))
    content = getattr(output, "content", None)
    if content is not None:
        return parse_tool_output(content)
    return {"ok": False, "tool": None, "error": str(output)}


def evidence_from_messages(messages) -> list[dict]:
    rows = []
    for message in messages:
        if getattr(message, "type", None) != "tool":
            continue
        parsed = parse_tool_output(getattr(message, "content", ""))
        if isinstance(parsed, dict):
            rows.append(parsed)
    return rows


def final_text(messages) -> str:
    for message in reversed(list(messages)):
        if getattr(message, "type", None) != "ai":
            continue
        if getattr(message, "tool_calls", None):
            continue
        content = getattr(message, "content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, str):
                    parts.append(block)
                elif isinstance(block, dict) and block.get("type") == "text":
                    parts.append(block.get("text") or "")
            return "\n".join(part for part in parts if part)
    return ""


def guard_answer(model_text: str, evidence: list[dict]) -> str:
    """Refuse a reply that did not come back with tool results."""
    called = [row for row in evidence if row.get("tool")]
    if not called:
        return REFUSAL
    if not any(row.get("ok") for row in called):
        lines = [f"- {row.get('tool')}: {row.get('error')}" for row in called]
        return "The database tools failed, so there is no grounded answer.\n" + "\n".join(lines)
    return (model_text or "").strip() or "Retrieved records are listed below."


def compose_answer(model_text: str, evidence: list[dict]) -> str:
    text = strip_ungrounded_urls(guard_answer(model_text, evidence), evidence)
    if any(row.get("notice") == "MOCK DATA" for row in evidence) and "MOCK DATA" not in text:
        text = "MOCK DATA\n\n" + text
    sources = sources_markdown(evidence)
    if sources:
        text = text.rstrip() + "\n\n### Records retrieved\n" + sources
    return text


def _run_agent(question: str, history: list[dict], tools: list) -> tuple[str, list[dict]]:
    from langchain.agents import create_agent
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_openai import ChatOpenAI

    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    agent = create_agent(
        model=ChatOpenAI(model=model_name, temperature=0),
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
    )
    messages = []
    for turn in history[-6:]:
        content = turn.get("content") or ""
        if turn.get("role") == "assistant":
            messages.append(AIMessage(content=content))
        elif turn.get("role") == "user":
            messages.append(HumanMessage(content=content))
    messages.append(HumanMessage(content=question))
    result = agent.invoke({"messages": messages}, config={"recursion_limit": 15})
    returned = result.get("messages", [])
    return final_text(returned), evidence_from_messages(returned)


def answer(question: str, history: list[dict] | None = None) -> dict:
    """One chat turn. ``ok`` is false when the model cannot be called."""
    if not llm_configured():
        return {"ok": False, "error": MISSING_KEY_MESSAGE, "answer": None, "evidence": [], "sources": ""}
    try:
        model_text, evidence = _run_agent(question, history or [], langchain_tools(ToolBudget()))
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "answer": None,
            "evidence": [],
            "sources": "",
        }
    body = compose_answer(model_text, evidence)
    return {
        "ok": True,
        "error": None,
        "answer": body,
        "evidence": evidence,
        "sources": sources_markdown(evidence),
    }

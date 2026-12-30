"""Codex thread state projection and human-interaction domain model."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any
from time import time
from uuid import uuid4

from .message_limits import FAILURE_MESSAGE_LIMIT, MAXIMUM
from .async_questions import AsyncQuestion, DismissedQuestions, parse_replies
from .collaboration import Collaboration
from .goal_usage import GoalUsage
from .plan_proposals import PlanProposals, checklist_issue

TRANSCRIPT_PAGE_SIZE = 30
TRANSCRIPT_MAX_PAGE_SIZE = 50
TRANSCRIPT_PAGE_BYTES = 256 * 1024
CHAT_ITEM_TYPES = frozenset({"userMessage", "agentMessage"})
TRANSCRIPT_ITEM_TYPES = CHAT_ITEM_TYPES | {"plan"}
ACTIVITY_ITEM_TYPES = frozenset({"commandExecution", "fileChange", "mcpToolCall"})
SAVED_PAGE_SIZE = 40
# Codex 0.180 waits about 60 s after the last subscriber leaves. Allow
# three more normal five-second scans before resuming monitoring.
PLAN_RELEASE_SECONDS = 75
SAVED_SOURCES = ["cli", "vscode", "exec", "appServer", "unknown"]
MAX_TEXT = 30000
MAX_THREAD_BYTES = 2 * 1024 * 1024
MAX_THREAD_ITEMS = 1000
MAX_TURN_ITEMS = 250
APPROVAL_CONTEXT_BYTES = 256 * 1024
APPROVAL_CWD_LIMIT = 4096
APPROVAL_RECENT_ITEMS = 4
APPROVALS = {"item/commandExecution/requestApproval", "item/fileChange/requestApproval"}
MCP_ELICITATION = "mcpServer/elicitation/request"
QUESTION = "item/tool/requestUserInput"
PERMISSION = "item/permissions/requestApproval"


class Conflict(Exception):
    pass


class StaleScope(Conflict):
    """The captured target connection or account no longer matches."""

    code = "STALE_SCOPE"


class UncertainOperation(ConnectionError):
    pass


def trim(value: Any, maximum: int = MAX_TEXT) -> str:
    return str(value or "")[:maximum]


def context_remaining(usage: dict | None) -> int | None:
    """Codex CLI 0.173.0's user-controllable context estimate, not cumulative tokens."""
    if not usage:
        return None
    window = usage.get("modelContextWindow")
    last = (usage.get("last") or {}).get("totalTokens")
    if type(window) is not int or type(last) is not int or window <= 0 or last < 0:
        return None
    baseline = 12000  # protocol.rs, rust-v0.173.0; recheck when upgrading the target CLI.
    if window <= baseline:
        return 0
    capacity = window - baseline
    remaining = max(0, capacity - max(0, last - baseline))
    return math.floor(100 * remaining / capacity + 0.5)


def item_field(item: dict, field: str) -> str | None:
    typ = item.get("type")
    if typ == "fileChange" and field in ("text", "output"):
        changes = item.get("changes")
        if not isinstance(changes, list) or not all(isinstance(change, dict) for change in changes):
            return None
        key = "path" if field == "text" else "diff"
        return "\n".join(str(change.get(key) or "") for change in changes)
    if field == "text":
        if typ == "userMessage":
            return "\n".join(
                str(c.get("text") or "") if c.get("type") == "text" else f"[{c.get('type', '附件')}]"
                for c in item.get("content", [])
            )
        if typ in ("agentMessage", "plan"):
            return str(item.get("text") or "")
        if typ == "commandExecution":
            return str(item.get("command") or "")
        if typ == "mcpToolCall":
            return f"{trim(item.get('server'), 100)}/{trim(item.get('tool'), 100)}"
    if field == "output":
        if typ == "commandExecution":
            return str(item.get("aggregatedOutput") or "")
    return None


def json_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def transcript_item(item: dict) -> dict:
    """Render native proposals as replies without changing the cached item or proposal identity."""
    return item | {"type": "agentMessage"} if item["type"] == "plan" else item


def budget_item(item: dict, limit: int) -> dict:
    """Bound a projected item without dropping its ID or advancing past it.

    Reserve space for turn metadata, JSON separators and optional API fields.
    The complete content remains available by the existing scoped item endpoint.
    """
    return _fit_item(item, (TRANSCRIPT_PAGE_BYTES - 48 * 1024) // max(1, limit))


def _fit_item(item: dict, budget: int) -> dict:
    if json_bytes(item) <= budget:
        return item
    result = dict(item)
    fields = [key for key in ("text", "output") if isinstance(item.get(key), str) and item[key]]
    for key in fields:
        result[key] = ""
    available = max(0, budget - json_bytes(result) - 128)
    # Fair share when both the command/description and its output are present.
    for index, key in enumerate(sorted(fields, key=lambda k: json_bytes(item[k]))):
        share = available // (len(fields) - index)
        full = item[key]
        low, high = 0, len(full)
        while low < high:
            middle = (low + high + 1) // 2
            if json_bytes(full[:middle]) - 2 <= share:
                low = middle
            else:
                high = middle - 1
        result[key] = full[:low]
        if low < len(full):
            result["truncated" + key.title()] = True
            result["truncated"] = True
        available -= json_bytes(result[key]) - 2
    if json_bytes(result) > budget:
        raise Conflict("会话项目元数据超出读取预算。")
    return result


def item_timing(*sources: dict) -> dict:
    """Only project producer timestamps, in milliseconds; never infer from turn time."""
    result = {}
    for source in sources:
        for key in ("startedAtMs", "completedAtMs"):
            value = source.get(key)
            if type(value) is int and 0 <= value <= 8_640_000_000_000_000:
                result[key] = value
    return result


def message_time(item: dict, envelope: dict | None = None) -> float | None:
    """User send time or agent receive time, never command/turn activity time."""
    typ = item.get("type")
    if typ not in CHAT_ITEM_TYPES:
        return None
    timing = item_timing(item, envelope or {})
    preferred = ("startedAtMs", "completedAtMs") if typ == "userMessage" else ("completedAtMs", "startedAtMs")
    return next((timing[key] / 1000 for key in preferred if key in timing), None)


def merge_item_timing(old: dict, new: dict) -> dict:
    # Historical detail and live deltas often omit timing. Preserve recorded facts.
    merged = new | item_timing(new, old)
    if old.get("clientId") and not merged.get("clientId"):
        merged["clientId"] = old["clientId"]
    return merged


def display_item(item: dict, envelope: dict | None = None) -> dict | None:
    typ = item.get("type")
    ident = item.get("id")
    if not ident:
        return None
    text = item_field(item, "text")
    if text is None:
        return None
    if typ == "userMessage" and (replies := parse_replies(text)):
        text = "\n\n".join(f"> {r['question']}\n\n{r['answer']}" for r in replies)
    output = item_field(item, "output")
    text_limit = 6000 if typ == "commandExecution" else MAX_TEXT
    base = {"id": ident, "type": typ, "status": item.get("status"), "text": text[:text_limit]} | item_timing(
        item, envelope or {}
    )
    if typ == "userMessage":
        # Preserve literal "[image]" text and stable echo matching. Only native
        # image parts get a zero-based line marker, never their URL or bytes.
        lines = []
        line = 0
        for part in item.get("content", []):
            if part.get("type") == "image":
                lines.append(line)
                if len(lines) == MAXIMUM.image_count:
                    break
            if part.get("type") == "text":
                line += str(part.get("text") or "").count("\n")
            line += 1
        if lines:
            base["imageLines"] = lines
    if typ == "userMessage" and isinstance(item.get("clientId"), str):
        base["clientId"] = item["clientId"]
    if typ == "agentMessage":
        base["contentVersion"] = hashlib.blake2s((ident + "\0" + text).encode(), digest_size=12).hexdigest()
    if len(text) > text_limit:
        base["truncatedText"] = True
    if output is not None:
        base["output"] = output[:MAX_TEXT]
    if (output is not None and len(output) > MAX_TEXT) or (
        typ == "commandExecution" and item.get("outputDeferred") is True
    ):
        base["truncatedOutput"] = True
    if base.get("truncatedText") or base.get("truncatedOutput"):
        base["truncated"] = True
    if typ == "commandExecution":
        base.update(exitCode=item.get("exitCode"), durationMs=item.get("durationMs"))
        labels = {"read": "name", "search": "query", "listFiles": "path"}
        raw_actions = item.get("commandActions")
        actions = [
            {"type": action["type"], "text": trim(action.get(labels[action["type"]]), 100)}
            for action in (raw_actions[:6] if isinstance(raw_actions, list) else [])
            if isinstance(action, dict) and isinstance(action.get("type"), str) and action["type"] in labels
        ]
        if actions:
            base["activityActions"] = actions
    return base


_FAILURE_SECRET = re.compile(
    r"(?i)authorization|bearer|cookie|password|secret|token|api[ _-]?key|sk-|[A-Za-z0-9_=-]{32,}|@|密码|密钥|令牌"
)
_FAILURE_URL = re.compile(r"""(?i)https?://[^\s<>"'()\[\]{}，。！？；（）]+""")
_PUBLIC_HELP = re.compile(
    r"(?i)https://(?:(?:www\.|help\.|platform\.|developers\.)?openai\.com|chatgpt\.com)"
    r"(?:/[a-z0-9._~-]*)*"
)


def _failure_link(match: re.Match) -> str:
    raw = match.group()
    url = raw.rstrip(".,;:!?。，；：！？")
    public = re.split(r"[?#]", url, maxsplit=1)[0]
    if not _PUBLIC_HELP.fullmatch(public) or _FAILURE_SECRET.search(public):
        public = "（地址已隐藏）"
    return public + raw[len(url) :]


def failure_message(turn: dict) -> str | None:
    """Retain native guidance, excluding transport diagnostics and credentials."""
    if turn.get("status") != "failed":
        return None
    fallback = "本轮执行失败。"
    error = turn.get("error")
    message = error.get("message") if isinstance(error, dict) else None
    if not isinstance(message, str):
        return fallback
    lines = []
    # Do not expose the remainder of a response body or a block of HTTP headers.
    for line in message[: FAILURE_MESSAGE_LIMIT * 2].splitlines():
        text, *body = re.split(r"(?i)<[!/?a-z]|\{|\[\s*[\"{]|\burl:\s*", line, maxsplit=1)
        if re.match(
            r"(?i)^\s*(?:[a-z0-9-]+-[a-z0-9-]+|authorization|cookie|headers?|password|secret|token|api[ _]?key|location|referer|host)\s*:",
            text,
        ):
            break
        plain = _FAILURE_URL.sub("", text)
        if not _FAILURE_SECRET.search(plain) and not re.search(r"[/\\]", plain):
            lines.append(_FAILURE_URL.sub(_failure_link, text).strip())
        if body:
            break
    result = "\n".join(lines).strip().rstrip(" :,")
    if len(result) > FAILURE_MESSAGE_LIMIT or (len(message) > FAILURE_MESSAGE_LIMIT * 2 and result):
        return result[: FAILURE_MESSAGE_LIMIT - 1] + "…"
    return result or fallback


def usage_limit_failure(turn: dict) -> bool:
    error = turn.get("error")
    return (
        turn.get("status") == "failed"
        and isinstance(error, dict)
        and error.get("codexErrorInfo") == "usageLimitExceeded"
    )


def has_activity(turn: dict) -> bool:
    return bool(
        turn.get("truncatedItems") or any(i.get("type") in ACTIVITY_ITEM_TYPES for i in turn.get("items", []))
    )


def approval_item(item: dict) -> dict | None:
    """Project a native item for approval, independently of the chat preview budget."""
    typ = item.get("type")
    evidence = {}
    if typ == "commandExecution":
        context = {"command": item.get("command"), "cwd": item.get("cwd")}
        if not all(isinstance(value, str) and value for value in context.values()):
            return None
    elif typ == "fileChange":
        changes = item.get("changes")
        if not isinstance(changes, list) or not changes:
            return None
        paths, diffs = [], []
        for change in changes:
            if not isinstance(change, dict):
                return None
            path, diff, kind = change.get("path"), change.get("diff"), change.get("kind")
            if (
                not isinstance(path, str)
                or not path
                or not isinstance(diff, str)
                or not isinstance(kind, dict)
                or not isinstance(kind.get("type"), str)
            ):
                return None
            action = {"add": "新增", "delete": "删除", "update": "修改"}.get(kind.get("type"))
            if not action:
                return None
            move = kind.get("move_path")
            if move is not None and (not isinstance(move, str) or not move or kind.get("type") != "update"):
                return None
            label = f"{action} {path}" + (f" → {move}" if move else "")
            paths.append(label)
            diffs.append(f"{label}\n{diff}")
        context = {"fileChanges": "\n".join(paths), "diff": "\n\n".join(diffs)}
        # Joining display strings loses boundaries between paths and changes.
        # Keep a digest of the actual ordered changes for dispatch verification,
        # including when only an oversize notice can be shown.
        evidence["sourceDigest"] = hashlib.sha256(
            json.dumps(changes, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    else:
        return None
    if json_bytes(context) > APPROVAL_CONTEXT_BYTES:
        return {"type": typ, "oversize": True, **evidence}
    return {"type": typ, **context, **evidence}


def mcp_tool_approval(p: dict) -> dict | None:
    """Codex tool consent uses a marked empty form, not arbitrary MCP elicitation."""
    meta, schema = p.get("_meta"), p.get("requestedSchema")
    if (
        p.get("mode") != "form"
        or not isinstance(meta, dict)
        or meta.get("codex_approval_kind") != "mcp_tool_call"
        or meta.get("codex_requires_user_input")
        or not isinstance(schema, dict)
        or schema.get("type") != "object"
        or schema.get("properties") != {}
        or schema.get("required") not in (None, [])
        or schema.keys() - {"type", "properties", "required", "$schema"}
    ):
        return None
    server, tool, message = p.get("serverName"), meta.get("tool_name"), p.get("message")
    if any(
        not isinstance(v, str) or not v.strip() or len(v) > 256 or not v.isprintable() for v in (server, tool)
    ):
        return None
    if not isinstance(message, str) or not message.strip():
        return None
    reason = message
    # Respect the native display projection when provided. Do not expose
    # underlying values omitted by the approval template.
    display = meta.get("tool_params_display")
    if display:
        if not isinstance(display, list):
            return None
        lines = []
        for parameter in display:
            if not isinstance(parameter, dict) or "value" not in parameter:
                return None
            label = parameter.get("display_name") or parameter.get("name")
            if not isinstance(label, str) or not label.strip():
                return None
            lines.append(label + ": " + json.dumps(parameter["value"], ensure_ascii=False))
        reason += "\n" + "\n".join(lines)
    elif meta.get("tool_params") is not None:
        reason += "\n" + json.dumps(meta["tool_params"], ensure_ascii=False, indent=2)
    if len(reason) > 16000:
        return None
    persist = meta.get("persist", [])
    if isinstance(persist, str):
        persist = [persist]
    if not isinstance(persist, list) or any(mode not in ("session", "always") for mode in persist):
        return None
    options = ["accept"]
    if "session" in persist:
        options.append("acceptForSession")
    if "always" in persist:
        options.append("acceptAlways")
    options.append("cancel")
    return dict(
        title=f"MCP 工具审批 · {server}.{tool}",
        reason=reason,
        options=options,
        approvalKind="mcpTool",
        environmentId=p.get("environmentId"),
    )


@dataclass
class Pending:
    key: str
    request_id: str | int
    method: str
    params: dict
    submitted: bool = False
    operation_id: str | None = None
    item_context: dict | None = None
    context_retry_at: float = 0
    # Child → verified ancestors → displayed root. Never supplied by a Web client.
    approval_path: tuple[str, ...] = ()

    def belongs_to(self, root: str) -> bool:
        source = self.params.get("threadId")
        if not self.approval_path:
            return source == root
        return (
            self.method in APPROVALS | {PERMISSION}
            and self.approval_path[0] == source
            and self.approval_path[-1] == root
        )

    def public(self) -> dict:
        p = self.params
        data = {
            "key": self.key,
            "method": self.method,
            "submitted": self.submitted,
            "title": "需要人工交互",
            "reason": trim(p.get("reason"), 4000),
            "options": [],
        }
        if self.method in APPROVALS:
            is_command = self.method == "item/commandExecution/requestApproval"
            kind = p.get("kind", "command")
            if is_command:
                data["approvalKind"] = (
                    kind if kind in ("command", "writeStdin", "humanCommand") else "unknown"
                )
            network = p.get("networkApprovalContext")
            data["title"] = (
                "文件修改审批"
                if not is_command
                else "向终端输入审批"
                if kind == "writeStdin"
                else "人工确认审批"
                if kind == "humanCommand"
                else "网络访问审批"
                if network is not None
                else "命令执行审批"
            )
            data["reason"] = p.get("reason") or ""
            data["command"] = p.get("command") or ""
            data["cwd"] = p.get("cwd") or ""
            data["networkContext"] = network
            data["permissions"] = p.get("additionalPermissions")
            data["grantRoot"] = p.get("grantRoot")
            data["environmentId"] = p.get("environmentId")
            choices = p.get("availableDecisions")
            if choices is None:
                choices = ["accept", "acceptForSession", "decline", "cancel"]
                if kind != "command" or network is not None:
                    choices.remove("acceptForSession")
            safe = {"accept", "acceptForSession", "decline", "cancel"}
            if kind == "humanCommand":
                safe.discard("acceptForSession")
            data["options"] = (
                [c for c in choices if isinstance(c, str) and c in safe] if isinstance(choices, list) else []
            )
            context = self.item_context or {}
            issue = None
            # Native approval commands are exact; historical commands may be redacted.
            # Only supplement cwd when a regular request supplies the exact matching command.
            # Never replace the command, or use a parent item for subcommand/stdin callbacks.
            if is_command:
                if kind not in ("command", "writeStdin", "humanCommand"):
                    issue = "unsupported"
                if (
                    kind == "command"
                    and p.get("approvalId") is None
                    and network is None
                    and context.get("type") == "commandExecution"
                    and not context.get("oversize")
                    and isinstance(p.get("command"), str)
                    and p["command"] == context.get("command")
                    and p.get("cwd") is None
                ):
                    data["cwd"] = context.get("cwd") or ""
                if network is not None:
                    # Native managed-network prompts identify the host and protocol;
                    # command and cwd are optional, not an alternative network target.
                    if (
                        kind != "command"
                        or not isinstance(network, dict)
                        or not isinstance(network.get("host"), str)
                        or not network["host"].strip()
                        or network.get("protocol") not in ("http", "https", "socks5Tcp", "socks5Udp")
                    ):
                        issue = "missing"
                    data["options"] = [c for c in data["options"] if c != "acceptForSession"]
                elif not data["command"] or not data["cwd"]:
                    issue = issue or ("oversize" if context.get("oversize") else "missing")
            elif context.get("type") != "fileChange" or context.get("oversize"):
                issue = "oversize" if context.get("oversize") else "missing"
            else:
                data["fileChanges"] = context["fileChanges"]
                data["diff"] = context["diff"]
            # The approval display must contain the entire supplied context; unlike
            # transcript previews, approval text is never silently shortened.
            for key in ("command", "cwd", "reason", "grantRoot", "environmentId"):
                value = data.get(key)
                if (value is not None and not isinstance(value, str)) or (
                    p.get(key) is not None and not isinstance(p[key], str)
                ):
                    data[key] = ""
                    issue = "missing"
            if (
                len(data["cwd"]) > APPROVAL_CWD_LIMIT
                or len(data.get("grantRoot") or "") > APPROVAL_CWD_LIMIT
                or json_bytes(data) > APPROVAL_CONTEXT_BYTES
            ):
                issue = "oversize"
                for key, limit in (
                    ("command", 6000),
                    ("reason", 4000),
                    ("cwd", 1000),
                    ("grantRoot", 1000),
                    ("environmentId", 1000),
                    ("fileChanges", 6000),
                    ("diff", 6000),
                ):
                    if key in data:
                        data[key] = trim(data[key], limit)
                for key in ("networkContext", "permissions"):
                    if json_bytes(data[key]) > 8192:
                        data[key] = None
            if issue:
                data["contextIncomplete"] = True
                data["contextIssue"] = issue
                data["options"] = [c for c in data["options"] if c in {"decline", "cancel"}]
        elif self.method == MCP_ELICITATION:
            approval = mcp_tool_approval(p)
            if approval:
                data.update(approval)
            else:
                data.update(
                    title="MCP 交互", contextIssue="unsupported", reason="请在原 Codex 客户端核对并处理。"
                )
        elif self.method == QUESTION:
            data["title"] = "Codex 提问"
            data["questions"] = p.get("questions", [])
            data["blocking"] = p.get("isBlocking", True)
        elif self.method == PERMISSION:
            data.update(
                title="权限申请",
                permissions=p.get("permissions", {}),
                options=["accept", "decline"],
                cwd=trim(p.get("cwd"), 1000),
            )
        else:
            data.update(title="请在原终端处理此请求", reason="当前版本不支持此类交互。不会自动批准或拒绝。")
        if self.approval_path:
            data["approvalSource"] = "subAgent"
            data["title"] = "子代理 · " + data["title"]
        return data

    def response(self, choice: str | None, answers: dict[str, list[str]] | None) -> dict:
        if self.submitted:
            raise Conflict("请求已提交，等待 Codex 确认。")
        if self.method in APPROVALS:
            if choice not in self.public()["options"]:
                raise Conflict("该审批选项不可用。")
            return {"decision": choice}
        if self.method == MCP_ELICITATION:
            if answers is not None or choice not in self.public()["options"]:
                raise Conflict("该 MCP 审批选项不可用。")
            if choice == "cancel":
                return {
                    "action": "cancel",
                    "content": None,
                    "_meta": {"codex_approval_cancellation_reason": "user"},
                }
            result = {"action": "accept", "content": None}
            if choice != "accept":
                result["_meta"] = {
                    "persist": {"acceptForSession": "session", "acceptAlways": "always"}[choice]
                }
            return result
        if self.method == PERMISSION:
            if choice not in ("accept", "decline"):
                raise Conflict("请选择允许本次或拒绝。")
            requested = self.params.get("permissions", {})
            allowed = {k: requested[k] for k in ("fileSystem", "network") if k in requested}
            return {"permissions": allowed if choice == "accept" else {}, "scope": "turn"}
        if self.method == QUESTION:
            questions = self.params.get("questions", [])
            if not isinstance(answers, dict) or set(answers) != {q["id"] for q in questions}:
                raise Conflict("请回答所有问题。")
            result = {}
            for q in questions:
                values = answers[q["id"]]
                if (
                    len(values) != 1
                    or not isinstance(values[0], str)
                    or not values[0].strip()
                    or len(values[0]) > 8000
                ):
                    raise Conflict("每个问题需要一个有效答案。")
                opts = [o["label"] for o in q.get("options") or []]
                if opts and not q.get("isOther") and values[0] not in opts:
                    raise Conflict("答案不在选项中。")
                result[q["id"]] = {"answers": values}
            return {"answers": result}
        raise Conflict("此请求只能在原终端处理。")


@dataclass(frozen=True, slots=True)
class ThreadFacts:
    """A point-in-time view of native status and any current local observations."""

    status: str | None
    flags: tuple[str, ...]
    can_accept_direct_input: bool
    attached: bool
    active_turn: str | None
    pending: bool
    async_pending: bool
    pending_uncertain: bool

    @classmethod
    def observe(cls, metadata: dict, state: ThreadState | None = None) -> ThreadFacts:
        status = metadata.get("status") or {}
        releasing = bool(state and state.plan_release_until)
        return cls(
            status=status.get("type"),
            flags=tuple(status.get("activeFlags") or ()),
            can_accept_direct_input=not releasing and metadata.get("canAcceptDirectInput") is True,
            attached=bool(state and state.attached and state.stale_until is None and not releasing),
            active_turn=state.active_turn if state is not None else None,
            pending=bool(state is not None and (state.pending or state.waiting_children)),
            async_pending=bool(state is not None and state.async_pending),
            pending_uncertain=bool(state and (state.pending_uncertain or state.stale_until is not None)),
        )

    @property
    def pending_or_uncertain(self) -> bool:
        return self.pending or self.pending_uncertain

    @property
    def blocking_attention(self) -> bool:
        return self.pending_or_uncertain or bool(self.flags)

    @property
    def message_blocked(self) -> bool:
        # Only steer a known running turn. Approval and question responses
        # still require their own request-specific operations.
        if self.status == "active" and self.active_turn:
            return self.pending_uncertain or not self.steer_flags_known
        return self.blocking_attention

    @property
    def steer_flags_known(self) -> bool:
        return all(flag in ("waitingOnApproval", "waitingOnUserInput") for flag in self.flags)

    @property
    def local_activity(self) -> bool:
        return self.pending_or_uncertain or self.async_pending or bool(self.active_turn)

    @property
    def native_ready(self) -> bool:
        return self.status in {"idle", "active"} and not self.flags

    @property
    def input_turn_known(self) -> bool:
        return self.status == "idle" or (self.status == "active" and bool(self.active_turn))

    @property
    def direct_input_ready(self) -> bool:
        return (
            self.attached
            and self.can_accept_direct_input
            and not self.pending_or_uncertain
            and not self.flags
            and self.input_turn_known
        )


@dataclass
class _HistoryUsage:
    """Compact JSON size of the display cache. Keep only counters, never another copy of the text."""

    costs: dict[str, tuple[int, int]] = field(default_factory=dict)
    size: int = 2  # {}
    count: int = 0

    def update(self, turn: dict, growth: int | None = None) -> None:
        key = turn["id"]
        previous, count = self.costs.get(key, (0, 0))
        # Each entry includes the key and colon. Only adjacent entries need a comma.
        size = (
            previous + growth if previous and growth is not None else json_bytes(key) + 1 + json_bytes(turn)
        )
        items = len(turn["items"])
        self.size += size - previous + int(not previous and bool(self.costs))
        self.count += items - count
        self.costs[key] = size, items

    def remove(self, key: str) -> None:
        size, count = self.costs.pop(key)
        self.size -= size + int(bool(self.costs))
        self.count -= count

    @property
    def over(self) -> bool:
        return self.size > MAX_THREAD_BYTES or self.count > MAX_THREAD_ITEMS


@dataclass
class ThreadState:
    id: str
    metadata: dict
    attached: bool = False
    attach_retry: float = 0
    # Only a fresh loaded-thread scan may end the wait when this deadline passes.
    plan_release_until: float = field(default=0.0, kw_only=True)
    pending_uncertain: bool = False
    stale_until: float | None = None
    event_seq: int = 0
    settings: dict = field(default_factory=dict)
    collaboration: Collaboration = field(default_factory=Collaboration, init=False)
    directory_revision: int = field(default=0, init=False, repr=False)
    goal_seq: int = field(default=0, init=False)
    goal_usage: GoalUsage | None = field(default=None, init=False)
    turn_start_seq: int = field(default=0, init=False)
    token_usage: dict | None = None
    rerouted_model: str | None = None
    attach_note: str = ""
    quota_failure_turn: str | None = None
    active_turn: str | None = None
    retry_progress: str | None = None
    task_plan: dict | None = None
    last_plan: dict | None = field(default=None, init=False, repr=False)
    plan_confirmed_at: int | None = field(default=None, init=False)
    last_plan_confirmed_at: int | None = field(default=None, init=False)
    plan_updates: int = field(default=0, init=False)
    plan_report_id: str | None = field(default=None, init=False)
    plan_report_turn: str | None = field(default=None, init=False)
    plan_issue: str | None = field(default=None, init=False)
    proposals: PlanProposals = field(init=False, repr=False, compare=False)
    turns: dict[str, dict] = field(default_factory=dict)
    _usage: _HistoryUsage = field(default_factory=_HistoryUsage, init=False, repr=False, compare=False)
    pending: dict[str, Pending] = field(default_factory=dict)
    waiting_children: set[str] = field(default_factory=set)
    async_pending: dict[str, AsyncQuestion] = field(default_factory=dict)
    answered_questions: dict[str, None] = field(default_factory=dict)
    dismissed_questions: DismissedQuestions | None = field(default=None, init=False, repr=False)

    approval_items: dict[tuple[str, str, str], dict] = field(default_factory=dict)
    buffer: list[tuple[dict, int]] | None = None
    last_input_at: float | None = None
    initial_created_at: float | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.proposals = PlanProposals(self.id, MAX_TEXT)
        if self.task_plan:
            self.proposals.steps_changed(self.task_plan, self.last_plan)
        if self.turns:
            self.prune()

    def update_metadata(self, meta: dict) -> None:
        # A return to the same path must not revive a selection made before a move.
        if self.metadata.get("cwd") != meta.get("cwd"):
            self.directory_revision += 1
        self.metadata = meta
        for key in ("model", "modelProvider"):
            if meta.get(key) is not None:
                self.settings[key] = meta[key]
        if "reasoningEffort" in meta:
            self.settings["effort"] = meta["reasoningEffort"]
        # A scan can discover an external model change before settings are
        # reported. The old revision must not revive if the model changes back.
        if self.collaboration.revision and not self.collaboration.matches(self.settings):
            self.collaboration.invalidate(keep_mode=True)

    def facts(self) -> ThreadFacts:
        return ThreadFacts.observe(self.metadata, self)

    @property
    def idle_plan_release(self) -> bool:
        if not self.plan_release_until:
            return False
        facts = self.facts()
        return facts.status == "idle" and not facts.flags and not facts.local_activity

    def summary(self) -> dict:
        m = self.metadata
        facts = self.facts()
        status = facts.status if m.get("status") else "notLoaded"
        active_started_at = (
            self.turns.get(self.active_turn, {}).get("startedAt") if self.active_turn else None
        )
        if (
            status != "active"
            or type(active_started_at) not in (int, float)
            or not math.isfinite(active_started_at)
            or active_started_at <= 0
        ):
            active_started_at = None

        last_message = None
        last_message_at = None
        last_agent_version = None
        activity_at = m.get("updatedAt") or 0
        for turn in reversed(self.turns.values()):
            activity_at = max(activity_at, turn.get("completedAt") or 0, turn.get("startedAt") or 0)
            for item in reversed(turn["items"]):
                if item["type"] not in CHAT_ITEM_TYPES or not item.get("text"):
                    continue
                if last_message is None:
                    last_message_at = message_time(item)
                    last_message = {
                        "role": "user" if item["type"] == "userMessage" else "agent",
                        "preview": " ".join(item["text"].split())[:160],
                    }
                if last_agent_version is None and item["type"] == "agentMessage":
                    # Stable across proxy restarts; browsers persist only a digest, not messages.
                    last_agent_version = (
                        item.get("contentVersion")
                        or hashlib.blake2s(
                            (item["id"] + "\0" + item["text"]).encode(), digest_size=12
                        ).hexdigest()
                    )
                if last_message is not None and last_agent_version is not None:
                    break
            if last_message is not None and last_agent_version is not None:
                break
        return {
            "id": self.id,
            "title": trim(m.get("name") or m.get("preview") or "新会话", 120),
            "cwd": m["cwd"] if isinstance(m.get("cwd"), str) and len(m["cwd"]) <= 4096 else "",
            "source": m.get("source") if isinstance(m.get("source"), str) else "custom",
            "model": self.settings.get("model", m.get("model")),
            "reasoningEffort": self.settings.get("effort", m.get("reasoningEffort")),
            "collaborationMode": self.collaboration.mode if facts.attached else None,
            "modeRevision": self.collaboration.verified_revision(self),
            "goalRevision": self.goal_seq if facts.attached else 0,
            "modelProvider": self.settings.get("modelProvider", m.get("modelProvider")),
            "serviceTier": self.settings.get("serviceTier"),
            "permissionProfile": (self.settings.get("activePermissionProfile") or {}).get("id"),
            "gitBranch": (m.get("gitInfo") or {}).get("branch"),
            "actualModel": self.rerouted_model if self.active_turn else None,
            "tokenUsage": self.token_usage,
            "contextRemainingPercent": context_remaining(self.token_usage),
            "updatedAt": activity_at,
            "initialCreatedAt": self.initial_created_at
            if not self.turns and not self.last_input_at
            else None,
            "lastInputAt": self.last_input_at,
            "recencyAt": m.get("recencyAt"),
            "lastMessage": last_message,
            "lastMessageAt": last_message_at,
            "lastAgentVersion": last_agent_version,
            "proposalRevision": self.proposals.revision if facts.attached else None,
            "proposalPending": facts.attached and self.proposals.pending,
            "planRevision": self.proposals.plan_revision if facts.attached else None,
            "planReportId": self.plan_report_id if facts.attached else None,
            "status": status,
            "flags": list(facts.flags),
            "pendingCount": len(self.pending) + len(self.async_pending),
            "pendingKeys": sorted(
                key for key, request in (self.pending | self.async_pending).items() if not request.submitted
            ),
            "blockingAttention": facts.blocking_attention,
            "needsAttention": facts.blocking_attention or facts.async_pending,
            "pendingUncertain": facts.pending_uncertain
            or bool((facts.flags or self.waiting_children) and not self.pending),
            "attached": facts.attached,
            "planReleasePending": bool(self.plan_release_until),
            "attachNote": (
                "正在等待 Codex 卸载会话。请确认其他终端已退出同一会话，卸载后点「恢复会话」。"
                f"约 {PLAN_RELEASE_SECONDS} 秒后若仍未卸载，RC 会恢复监控。"
                if self.plan_release_until
                else self.attach_note
            ),
            "activeTurnId": facts.active_turn,
            "activeTurnStartedAt": active_started_at,
            "canSend": facts.can_accept_direct_input,
        }

    def remember_approval_item(self, turn_id: str, item: dict, *, source: str | None = None) -> None:
        if (
            not isinstance(turn_id, str)
            or not turn_id
            or not isinstance(item.get("id"), str)
            or not item["id"]
        ):
            return
        context = approval_item(item)
        if context is None and item.get("type") == "fileChange":
            # A broken revision supersedes the previous diff. A historical
            # read cannot establish whether it includes this revision.
            context = {"invalid": True}
        key = (source or self.id, turn_id, item["id"])
        self.approval_items.pop(key, None)
        if context is not None:
            self.approval_items[key] = context
            while len(self.approval_items) > APPROVAL_RECENT_ITEMS:
                self.approval_items.pop(next(iter(self.approval_items)))
        for request in self.pending.values():
            p = request.params
            if (p.get("threadId", self.id), p.get("turnId"), p.get("itemId")) == key:
                if request.item_context != context:
                    request.operation_id = None
                request.item_context = context

    def public_pending(self) -> list[dict]:
        unavailable = not self.facts().direct_input_ready
        # Newer prompts come first, but keep the native question order within each prompt.
        groups: dict[str, list[AsyncQuestion]] = {}
        for card in self.async_pending.values():
            groups.setdefault(card.item_id, []).append(card)
        return [p.public() for p in self.pending.values()] + [
            card.public(unavailable) for group in reversed(groups.values()) for card in group
        ]

    def reconcile_file_changes(self, buffered, barrier, turns):
        """Keep the latest live patch when the attachment page omits it.

        A response sequence orders messages, not the snapshot read itself.
        When two sources disagree, neither revision is safe to approve.
        """
        latest = {}
        for msg, seq in buffered:
            if seq > barrier:
                break
            p = msg.get("params") or {}
            if msg["method"] == "item/fileChange/patchUpdated":
                item = {"type": "fileChange", "id": p.get("itemId"), "changes": p.get("changes")}
            elif msg["method"] in ("item/started", "item/completed"):
                item = p.get("item")
                if not isinstance(item, dict) or item.get("type") != "fileChange":
                    continue
            else:
                continue
            if isinstance(p.get("turnId"), str) and isinstance(item.get("id"), str):
                latest[p["turnId"], item["id"]] = item
        if not latest:
            return
        for turn in turns:
            for item in turn.get("items", []):
                key = turn["id"], item.get("id")
                if (
                    isinstance(key[1], str)
                    and key in latest
                    and approval_item(item) != approval_item(latest[key])
                ):
                    latest[key] = {**latest[key], "changes": None}
        for (turn_id, _), item in latest.items():
            self.remember_approval_item(turn_id, item)

    def _async_group(self, item_id: str) -> list[AsyncQuestion]:
        return [card for card in self.async_pending.values() if card.item_id == item_id]

    def restore_dismissals(self, dismissed: DismissedQuestions | None) -> None:
        self.dismissed_questions = dismissed
        if dismissed:
            for key, card in list(self.async_pending.items()):
                if not card.submitted and dismissed.contains(card):
                    self.async_pending.pop(key)

    def remember_async_item(self, item: dict, *, discover: bool = True) -> str | None:
        """Apply explicit RC dismissals separately from native answers on live and replayed items."""
        if item.get("type") == "userMessage":
            replies = parse_replies(item_field(item, "text") or "")
            if not replies:
                return None
            for reply in replies:
                self.answered_questions[reply["questionItemId"]] = None
            while len(self.answered_questions) > 2048:
                self.answered_questions.pop(next(iter(self.answered_questions)))
            for key, request in list(self.async_pending.items()):
                if request.question["id"] in self.answered_questions:
                    self.async_pending.pop(key)
            return None
        if not discover:
            return None
        cards = AsyncQuestion.cards_from_item(self.id, item)
        if not cards:
            return None
        item_id = cards[0].item_id
        previous = self._async_group(item_id)
        active = {
            card.key
            for card in cards
            if card.question["id"] not in self.answered_questions
            and not (self.dismissed_questions and self.dismissed_questions.contains(card))
        }
        for card in previous:
            if card.key not in active:
                self.async_pending.pop(card.key)
        for card in cards:
            if card.key not in active:
                continue
            old = self.async_pending.get(card.key)
            if old is not None and old.question == card.question:
                continue
            card.submitted = bool(old and old.submitted)
            self.async_pending[card.key] = card
        # Preserve the existing 16-item history limit without splitting a batch.
        if len({card.item_id for card in self.async_pending.values()}) > 16:
            oldest = next(iter(self.async_pending.values())).item_id
            for card in self._async_group(oldest):
                self.async_pending.pop(card.key)
        return item_id

    def quota_retry_turn(self) -> str | None:
        facts = self.facts()
        if (
            facts.status == "systemError"
            and facts.attached
            and facts.can_accept_direct_input
            and not facts.active_turn
            and not facts.blocking_attention
            and self.quota_failure_turn == next(reversed(self.turns), None)
        ):
            return self.quota_failure_turn
        return None

    def _advance_plan(self, turn_id: str | None) -> None:
        if self.plan_report_turn != turn_id:
            self.plan_report_id = self.plan_report_turn = self.plan_issue = None
        if self.task_plan and self.task_plan["turnId"] != turn_id:
            self.last_plan = self.task_plan
            self.task_plan = None
            self.last_plan_confirmed_at, self.plan_confirmed_at = self.plan_confirmed_at, None
            self.proposals.steps_changed(None, self.last_plan)

    def observe_steps(self, params: dict, *, expected_turn: str | None) -> None:
        """Keep the last confirmed checklist until a non-empty replacement arrives."""
        if not expected_turn or params.get("turnId") != expected_turn or params.get("threadId") != self.id:
            return
        # The content revision can stay unchanged on a repeat, or change for
        # an unrelated proposal. Only scoped native reports advance this ID.
        steps = params.get("plan")
        self.plan_report_turn = expected_turn
        self.plan_report_id = uuid4().hex
        self.plan_issue = checklist_issue(steps)
        if self.plan_issue:
            return
        self.task_plan = {
            "turnId": expected_turn,
            "steps": [{"step": row["step"], "status": row["status"]} for row in steps],
        }
        self.plan_confirmed_at = int(time() * 1000)
        self.plan_updates += 1
        self.proposals.steps_changed(self.task_plan, self.last_plan)

    def absorb_turn(self, turn: dict, *, discover_async: bool = True, history: bool = False) -> None:
        ident = turn.get("id")
        if not ident:
            return
        if not history and (turn.get("status") == "inProgress" or self.active_turn == ident):
            self.proposals.observe_turn(turn)
        elif not history and not self.turns and not self.active_turn:
            self.proposals.hydrate([turn])
        existing = self.turns.setdefault(ident, {"id": ident, "status": "inProgress", "items": []})
        if ident == next(reversed(self.turns)) and "status" in turn:
            self.quota_failure_turn = ident if usage_limit_failure(turn) else None
        for k in ("status", "startedAt", "completedAt", "durationMs"):
            if k in turn:
                existing[k] = turn[k]
        if turn.get("truncatedItems") is True:
            existing["truncatedItems"] = True
        if turn.get("status") == "failed":
            existing["failureMessage"] = failure_message(turn)
        elif "status" in turn:
            existing.pop("failureMessage", None)
        if turn.get("status") == "inProgress":
            if not history:
                self._advance_plan(ident)
            if self.active_turn != ident:
                self.retry_progress = None
            self.active_turn = ident
        for item in existing["items"]:
            self.observe_input(existing, item)
        for item in turn.get("items", []):
            self.remember_approval_item(ident, item)
            item_id = self.remember_async_item(item, discover=discover_async)
            if item_id is not None and ident == next(reversed(self.turns)):
                # The snapshot orders previously known and newly discovered prompts together.
                for card in self._async_group(item_id):
                    self.async_pending[card.key] = self.async_pending.pop(card.key)
            shown = display_item(item)
            if shown:
                self.put_item(ident, shown, prune=False)
        if turn.get("status") == "inProgress":
            self.active_turn = ident
        elif self.active_turn == ident:
            self.active_turn = None
            self.retry_progress = None
        if turn.get("status") in {"completed", "failed", "interrupted"}:
            for item in existing["items"]:
                if item.get("type") in ("agentMessage", "plan") and item.get("status") in (
                    None,
                    "inProgress",
                ):
                    item["status"] = turn["status"]
        self.prune(existing)

    def observe_input(self, turn: dict, item: dict) -> None:
        """Track user input independently of message preview, activity, and cache eviction."""
        if item.get("type") != "userMessage":
            return
        timestamp = item.get("startedAtMs")
        if timestamp is None:
            timestamp = item.get("completedAtMs")
        # Historical turn snapshots may omit per-item times. Turn start is a
        # conservative fallback; never use the constantly changing updatedAt.
        at = timestamp / 1000 if timestamp is not None else turn.get("startedAt")
        if type(at) in (int, float) and math.isfinite(at) and at >= 0:
            self.last_input_at = max(self.last_input_at or 0, at)

    def put_item(self, turn_id: str, item: dict, *, prune: bool = True) -> None:
        turn = self.turns.setdefault(turn_id, {"id": turn_id, "status": "inProgress", "items": []})
        items = turn["items"]
        for i, old in enumerate(items):
            if old["id"] == item["id"]:
                items[i] = merge_item_timing(old, item)
                self.observe_input(turn, items[i])
                if prune:
                    self.prune(turn, json_bytes(items[i]) - json_bytes(old))
                return
        items.append(item)
        self.observe_input(turn, item)
        growth = json_bytes(item) + int(len(items) > 1) if prune else None
        if len(items) > MAX_TURN_ITEMS:
            self._drop_old_item(turn, self._protected_items(turn_id))
            growth = None
        if prune:
            self.prune(turn, growth)

    def _protected_items(self, turn_id: str) -> set[str]:
        return {
            p.params["itemId"]
            for p in self.pending.values()
            if not p.approval_path
            and p.params.get("turnId") == turn_id
            and isinstance(p.params.get("itemId"), str)
        }

    @staticmethod
    def _drop_old_item(turn: dict, protected: set[str]) -> dict | None:
        for i, item in enumerate(turn["items"][:-1]):
            if item["id"] not in protected:
                turn["truncatedItems"] = True
                return turn["items"].pop(i)
        return None

    def prune(self, changed: dict | None = None, growth: int | None = None) -> None:
        if changed is None:
            self._usage = _HistoryUsage()
            for turn in self.turns.values():
                self._usage.update(turn)
        else:
            self._usage.update(changed, growth)
        if not self._usage.over or not self.turns:
            return
        protected = {self.active_turn, next(reversed(self.turns))}
        protected.update(
            p.params["turnId"]
            for p in self.pending.values()
            if not p.approval_path and isinstance(p.params.get("turnId"), str)
        )
        for key in list(self.turns):
            if key not in protected:
                del self.turns[key]
                self._usage.remove(key)
                if not self._usage.over:
                    return
        # Leave the newest item of each protected turn, and exact pending item anchors.
        for key, turn in self.turns.items():
            waiting = self._protected_items(key)
            while self._usage.over:
                flagged = turn.get("truncatedItems")
                old = self._drop_old_item(turn, waiting)
                if old is None:
                    break
                # A non-final array entry includes its comma.
                self._usage.update(turn, -json_bytes(old) - 1 if flagged else None)
            if not self._usage.over:
                return
        # Even protected items can have huge outputs. Shorten only the display copy;
        # the decision and its separately validated context must stay intact.
        for turn in self.turns.values():
            for i, item in enumerate(turn["items"]):
                excess = self._usage.size - MAX_THREAD_BYTES
                if excess <= 0:
                    return
                size = json_bytes(item)
                minimum = json_bytes({**item, "text": "", "output": ""}) + 128
                if size > minimum:
                    preview = _fit_item(item, max(minimum, size - excess))
                    turn["items"][i] = preview
                    self._usage.update(turn, json_bytes(preview) - size)

    def hydrate(self, page: dict) -> None:
        previous = self.turns.copy()
        self.turns.clear()
        self._usage = _HistoryUsage()
        self.quota_failure_turn = None
        self.active_turn = None
        self.retry_progress = None
        # Only reconstruct prompts from the two newest turns after a restart.
        # Older history still supplies native answer receipts; live unanswered
        # prompts remain available across turns without reviving stale surveys.
        data = page.get("data", [])
        # Attachment pages are newest first. Only that turn may retain the
        # current checklist, independent of the older turns hydrated below.
        self._advance_plan(data[0].get("id") if data else None)
        self.proposals.hydrate(data)
        for index, turn in enumerate(reversed(data)):
            self.absorb_turn(turn, discover_async=index >= len(data) - 2, history=True)
            current = self.turns.get(turn.get("id"))
            old = previous.get(turn.get("id"), {})
            if current is not None and old:
                if old.get("actualModel"):
                    current["actualModel"] = old["actualModel"]
                old_items = {i["id"]: i for i in old.get("items", [])}
                current["items"] = [
                    merge_item_timing(old_items.get(i["id"], {}), i) for i in current["items"]
                ]
                self.prune(current)
        self.rerouted_model = self.turns.get(self.active_turn, {}).get("actualModel")

    def resolve(self, request_id, *, path: tuple[str, ...] = ()) -> Pending | None:
        if type(request_id) in (str, int):
            for key, request in self.pending.items():
                if request.request_id == request_id and request.approval_path == path:
                    return self.pending.pop(key)
        return None

    def record_request(self, msg: dict, *, path: tuple[str, ...] = ()) -> None:
        method, p = msg["method"], msg.get("params") or {}
        if type(msg.get("id")) not in (str, int):
            return
        old = next(
            (r for r in self.pending.values() if r.request_id == msg["id"] and r.approval_path == path),
            None,
        )
        if old is not None and old.method == method and old.params == p:
            return
        # Keep the public key but invalidate context reads and claims for a changed request.
        turn, item = p.get("turnId"), p.get("itemId")
        request = Pending(
            old.key if old else str(uuid4()),
            msg["id"],
            method,
            p,
            submitted=bool(old and old.submitted),
            approval_path=path,
        )
        if path and not request.belongs_to(self.id):
            return
        if isinstance(turn, str) and isinstance(item, str):
            request.item_context = self.approval_items.get((path[0] if path else self.id, turn, item))
        self.pending[request.key] = request

    def apply(self, msg: dict) -> None:
        method, p = msg["method"], msg.get("params") or {}
        if "id" in msg:
            self.record_request(msg)
            return
        if self.active_turn and p.get("turnId") == self.active_turn:
            if method == "error":
                # Only the native retry flag drives this indication. Never expose raw transport errors.
                if p.get("willRetry") is True:
                    error = p.get("error")
                    message = error.get("message") if isinstance(error, dict) else None
                    match = (
                        re.search(r"(?i)\breconnecting[. …]*([0-9]{1,5}/[0-9]{1,5})\b", message[:256])
                        if isinstance(message, str)
                        else None
                    )
                    self.retry_progress = match[1] if match else ""
                elif p.get("willRetry") is False:
                    self.retry_progress = None
                return
            if self.retry_progress is not None and (
                method
                in (
                    "item/agentMessage/delta",
                    "item/plan/delta",
                    "item/reasoning/textDelta",
                    "item/reasoning/summaryTextDelta",
                    "item/reasoning/summaryPartAdded",
                )
                or (
                    method in ("item/started", "item/completed")
                    and (p.get("item") or {}).get("type") in ("agentMessage", "reasoning", "plan")
                )
            ):
                self.retry_progress = None
        if method == "serverRequest/resolved":
            self.resolve(p.get("requestId"))
        elif method == "item/fileChange/patchUpdated":
            self.remember_approval_item(
                p.get("turnId"),
                {"id": p.get("itemId"), "type": "fileChange", "changes": p.get("changes")},
            )
        elif method == "thread/status/changed":
            self.metadata["status"] = p.get("status") or {"type": "notLoaded"}
            if self.metadata["status"].get("type") != "active":
                self.retry_progress = None
        elif method in ("thread/goal/cleared", "thread/goal/updated"):
            if p.get("threadId") == self.id:
                self.goal_seq += 1
                self.collaboration.activity()
                goal = None if method == "thread/goal/cleared" else p.get("goal")
                self.goal_usage = GoalUsage.read(self.id, goal)
                self.proposals.observe_goal(goal)
        elif method == "turn/plan/updated":
            self.observe_steps(p, expected_turn=self.active_turn)
        elif method in ("turn/started", "turn/completed"):
            if p.get("threadId", self.id) != self.id:
                return
            turn = p.get("turn", {})
            self.absorb_turn(turn)
            if method == "turn/started":
                self.turn_start_seq += 1
                self.collaboration.activity()
                self.rerouted_model = None
                self.metadata["status"] = {"type": "active", "activeFlags": []}
        elif method in ("item/started", "item/completed"):
            raw = p.get("item", {})
            if raw.get("type") == "plan" and p.get("threadId") != self.id:
                return
            if p.get("turnId"):
                self.remember_approval_item(p["turnId"], raw)
            if method == "item/completed" or raw.get("type") == "userMessage":
                self.remember_async_item(raw)
            item = display_item(raw, p)
            if item and p.get("turnId"):
                old = next(
                    (i for i in self.turns.get(p["turnId"], {}).get("items", []) if i["id"] == item["id"]), {}
                )
                if item["type"] in ("agentMessage", "plan"):
                    item["status"] = "completed" if method == "item/completed" else "inProgress"
                if item["type"] == "plan" and self.active_turn == p["turnId"]:
                    if method == "item/completed":
                        self.proposals.complete(p["turnId"], raw, repeated=old.get("status") == "completed")
                    elif old.get("status") != "completed":
                        self.proposals.start(p["turnId"], item["id"])
                # A late start must not replace a completed reply with an empty initial item.
                if method == "item/started" and (
                    old.get("completedAtMs") is not None
                    or old.get("status") == "completed"
                    or len(old.get("text") or "") > len(item.get("text") or "")
                ):
                    item = merge_item_timing(item, old)
                self.put_item(p["turnId"], item)
        elif method in ("item/agentMessage/delta", "item/plan/delta", "item/commandExecution/outputDelta"):
            ident, turn_id = p.get("itemId"), p.get("turnId")
            if not ident or not turn_id:
                return
            if method == "item/plan/delta" and p.get("threadId") != self.id:
                return
            typ = {
                "item/agentMessage/delta": "agentMessage",
                "item/plan/delta": "plan",
                "item/commandExecution/outputDelta": "commandExecution",
            }[method]
            field_name = "output" if typ == "commandExecution" else "text"
            turn = self.turns.setdefault(turn_id, {"id": turn_id, "status": "inProgress", "items": []})
            item = next(
                (x for x in turn["items"] if x["id"] == ident),
                {"id": ident, "type": typ, "text": "", "status": "inProgress"},
            ).copy()
            if (
                item.get("completedAtMs") is not None
                or item.get("status") == "completed"
                or (
                    typ in ("agentMessage", "plan")
                    and turn.get("status") in {"completed", "failed", "interrupted"}
                )
            ):
                return
            if typ == "plan" and self.active_turn == turn_id:
                self.proposals.start(turn_id, ident)
            if typ in ("agentMessage", "plan"):
                item["status"] = "inProgress"
            # Appending beyond an omitted section would misrepresent the prefix as contiguous.
            truncated = "truncated" + field_name.title()
            if not item.get(truncated):
                combined = str(item.get(field_name, "")) + str(p.get("delta") or "")
                item[field_name] = trim(combined)
                if len(combined) > MAX_TEXT:
                    item[truncated] = True
                    item["truncated"] = True
            if typ == "agentMessage":
                item["contentVersion"] = hashlib.blake2s(
                    (str(item.get("contentVersion") or ident) + "\0" + str(p.get("delta") or "")).encode(),
                    digest_size=12,
                ).hexdigest()
            self.put_item(turn_id, item)
        elif method == "thread/settings/updated":
            if p.get("threadId", self.id) != self.id:
                return
            settings = p.get("threadSettings")
            if not isinstance(settings, dict):
                settings = {}
            if p.get("threadId") == self.id:
                self.collaboration.observe(settings)
            self.settings.update(
                {
                    k: settings[k]
                    for k in ("model", "modelProvider", "effort", "serviceTier", "activePermissionProfile")
                    if k in settings
                }
            )
        elif method == "thread/tokenUsage/updated":
            usage = p.get("tokenUsage") or {}
            self.token_usage = {k: usage[k] for k in ("last", "total", "modelContextWindow") if k in usage}
            self.token_usage["observedAt"] = time()
        elif method == "model/rerouted":
            turn = self.turns.get(p.get("turnId"))
            model = p.get("toModel")
            if turn is not None and isinstance(model, str) and model:
                turn["actualModel"] = model
                self.prune(turn)
            if p.get("turnId") == self.active_turn:
                self.rerouted_model = model
        elif method == "thread/name/updated":
            self.metadata["name"] = p.get("threadName") or p.get("name")

"""FastAPI application factories and staff endpoints."""

import json
import os
import secrets
from collections import deque
from collections.abc import AsyncIterator, Callable, Generator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import iterate_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command, StateSnapshot
from psycopg import Error as PostgresError
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, StrictStr, field_validator, model_validator

from copilot import config
from copilot.agent import (
    GUARD_REPLY, INTERNAL_REFERENCE, TOOL_NAMES, ConversationGuards, _refund_requests_used,
    build_agent,
)
from copilot.checkpoints import MaskedCheckpointSerializer
from copilot.customer_agent import (
    _CustomerDesk, _CustomerHandover, _SERVICE_REPLY, _public_tickets, _ticket_info,
    build_customer_agent, chat_once, check_login, load_customers,
)
from copilot.knowledge import HelpSearch
from copilot.customer_state import ChatBusy, HostedCustomerState, MessageLimit
from copilot.logs import LogTarget, PostgresAuditLog, log_event, summarize_logs
from copilot.postgres import PostgresRecords
from copilot.safety import check_input, mask_pii
from copilot.store import PostgresStore, Store
from copilot.tickets import PostgresTicketDesk, TicketDesk, detect_handover


class ThreadRequest(BaseModel):
    thread_id: StrictStr

    @field_validator("thread_id")
    @classmethod
    def require_thread_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Thread ID is required")
        return value


class ChatRequest(ThreadRequest):
    message: StrictStr
    continue_pending: bool = False


class ApprovalRequest(ThreadRequest):
    decision: Literal["approve", "reject"]
    reason: StrictStr
    ticket_id: StrictStr | None = None

    @model_validator(mode="after")
    def require_rejection_reason(self) -> "ApprovalRequest":
        if self.decision == "reject" and not self.reason.strip():
            raise ValueError("A rejection requires a reason")
        return self


ChatEvent = tuple[str, dict[str, Any]]


@dataclass
class RefundReview:
    ticket_id: str
    thread_id: str
    graph_id: str
    call_id: str
    refund: dict[str, Any]
    status: str = "Pending review"
    refund_id: str | None = None


def _review_call_ids(snapshot: StateSnapshot) -> list[str]:
    answered: set[str] = set()
    for message in reversed(snapshot.values["messages"]):
        if isinstance(message, ToolMessage):
            answered.add(message.tool_call_id)
        if isinstance(message, AIMessage):
            return [
                call["id"] for call in message.tool_calls
                if call["name"] == "issue_refund" and call["id"] not in answered
            ]
    return []


def _continued_history(
    snapshot: StateSnapshot, ticket_ids: dict[str, str],
) -> list[BaseMessage]:
    """Copy context without executing the unfinished work on the refund checkpoint."""
    messages = list(snapshot.values["messages"])
    pending_ids = set(_review_call_ids(snapshot))
    answered: set[str] = set()
    for message in reversed(messages):
        if isinstance(message, ToolMessage):
            answered.add(message.tool_call_id)
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call["id"] in answered:
                    continue
                text = (
                    "This refund request is awaiting staff review. No refund has been issued."
                    if call["id"] in pending_ids else
                    "This tool did not run for the previous customer message."
                )
                if call["id"] in ticket_ids:
                    text = f'Ticket {ticket_ids[call["id"]]} was created. {text}'
                messages.append(ToolMessage(
                    content=text, name=call["name"], tool_call_id=call["id"], status="error",
                ))
            break
    return messages


def _chat_events(
    agent: Any, graph_id: str, thread_id: str, guards: ConversationGuards,
    payload: dict[str, Any] | Command[Any],
    result: Callable[[StateSnapshot], dict[str, Any]],
    tool_result: Callable[[ToolMessage], None] | None = None,
) -> Generator[ChatEvent, None, None]:
    thread_config = {"configurable": {"thread_id": graph_id, "qb_thread_id": thread_id}}
    seen_calls: set[str] = set()
    for update in agent.stream(payload, config=thread_config, context=guards, stream_mode="updates"):
        for node in update.values():
            if not isinstance(node, dict):
                continue
            for message in node.get("messages") or []:
                if tool_result is not None and isinstance(message, ToolMessage):
                    tool_result(message)
                if not isinstance(message, AIMessage):
                    continue
                for call in message.tool_calls:
                    name, call_id = call["name"], call.get("id")
                    if name in TOOL_NAMES and call_id not in seen_calls:
                        if call_id is not None:
                            seen_calls.add(call_id)
                        yield "tool", {"tool": name}
    # Only read the reply after all agent middleware has finished.
    snapshot = agent.get_state(thread_config)
    yield "final", result(snapshot)


def _chat_result(
    snapshot: StateSnapshot, store: Store, thread_id: str, action_index: int = 0,
) -> dict[str, Any]:
    if snapshot.interrupts:
        action = snapshot.interrupts[0].value["action_requests"][action_index]
        if action["name"] != "issue_refund":
            raise RuntimeError("Unexpected chat interruption")
        args = action["args"]
        refund = {key: args[key] for key in ("order_id", "sku", "reason")}
        check = store.check_refund(**refund)
        return {
            "thread_id": thread_id,
            "status": "pending_approval",
            "refund": {**{key: mask_pii(value) for key, value in refund.items()},
                       "amount": check["amount"]},
        }
    last = snapshot.values["messages"][-1]
    if not isinstance(last, AIMessage) or last.tool_calls:
        raise RuntimeError("Chat ended without a final reply")
    text = str(last.text)
    reply = GUARD_REPLY if INTERNAL_REFERENCE.lower() in text.lower() else mask_pii(text)
    return {"thread_id": thread_id, "status": "reply", "reply": reply}


def create_staff_app(
    model: BaseChatModel,
    store: Store,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
) -> FastAPI:
    """Build an isolated application using the supplied model and store."""
    app = FastAPI(title="QuickBasket Support Copilot")
    if checkpointer is None:
        checkpointer = InMemorySaver()
    app.state.store = store
    app.state.checkpointer = checkpointer
    app.state.log_path = Path(log_path)
    app.state.agent = build_agent(
        model, store, checkpointer=checkpointer, log_path=app.state.log_path
    )
    active_threads: set[str] = set()
    thread_guard = Lock()
    staged_approvals: dict[str, tuple[str, list[dict[str, str]]]] = {}
    reviews: dict[tuple[str, str, int], RefundReview] = {}
    chat_graphs: dict[str, str] = {}
    chat_guards: dict[str, ConversationGuards] = {}
    review_replies: dict[str, list[AIMessage]] = {}

    def present(
        snapshot: StateSnapshot, thread_id: str, graph_id: str, index: int = 0,
        *, customer_confirmation: bool = False,
    ) -> dict[str, Any]:
        result = _chat_result(snapshot, store, thread_id, index)
        if result["status"] == "pending_approval":
            pending = snapshot.interrupts[0]
            key = (graph_id, pending.id, index)
            with thread_guard:
                created = key not in reviews
                if created:
                    call_ids = _review_call_ids(snapshot)
                    if len(call_ids) != len(pending.value["action_requests"]):
                        raise RuntimeError("Unable to identify the refund under review")
                    refund = result["refund"]
                    ticket = store.create_ticket(
                        f'Refund request for {refund["sku"]} ({refund["reason"]}).',
                        "refund", "normal", refund["order_id"],
                    )
                    if not ticket["ok"]:
                        raise RuntimeError("Unable to open the refund ticket")
                    reviews[key] = RefundReview(
                        ticket["ticket_id"], thread_id, graph_id, call_ids[index], refund,
                    )
                ticket_id = reviews[key].ticket_id
            if customer_confirmation:
                reply = f"Refund request ticket {ticket_id} was created. Our team will review it."
                if created:
                    log_event(app.state.log_path, "message_out", thread_id=thread_id, text=reply)
                return {
                    "thread_id": thread_id, "status": "pending_approval",
                    "ticket_id": ticket_id, "reply": reply,
                }
        return result

    def release(thread_id: str) -> None:
        with thread_guard:
            active_threads.discard(thread_id)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        # FastAPI's default details include submitted input.
        return JSONResponse(status_code=422, content={"detail": "Invalid request body."})

    def respond(
        thread_id: str, request: Request,
        prepare: Callable[[ConversationGuards], Generator[ChatEvent, None, None]],
    ) -> dict[str, Any] | StreamingResponse:
        with thread_guard:
            if thread_id in active_threads:
                raise HTTPException(409, "This chat is already processing a message.")
            active_threads.add(thread_id)
            guards = chat_guards.setdefault(thread_id, ConversationGuards())
        streaming = False
        try:
            events = prepare(guards)
            if any(
                value.split(";", 1)[0].strip().lower() == "text/event-stream"
                for value in request.headers.get("accept", "").split(",")
            ):
                async def stream() -> AsyncIterator[str]:
                    try:
                        async for event, data in iterate_in_threadpool(events):
                            yield f"event: {event}\ndata: {json.dumps(data)}\n\n"
                    except Exception:
                        yield 'event: error\ndata: {"detail":"Unable to complete chat."}\n\n'
                    finally:
                        events.close()
                        release(thread_id)

                response = StreamingResponse(stream(), media_type="text/event-stream")
                streaming = True
                return response
            try:
                for event, result in events:
                    if event == "final":
                        return result
            finally:
                events.close()
            raise RuntimeError("Chat ended without a result")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(500, "Unable to complete chat.") from None
        finally:
            if not streaming:
                release(thread_id)

    @app.post("/chat", response_model=None)
    def chat(body: ChatRequest, request: Request) -> dict[str, Any] | StreamingResponse:
        def prepare(guards: ConversationGuards) -> Generator[ChatEvent, None, None]:
            thread_id = body.thread_id
            graph_id = chat_graphs.get(thread_id, thread_id)
            snapshot = app.state.agent.get_state({"configurable": {"thread_id": graph_id}})
            history: list[BaseMessage] = []
            follow_up = review_replies.get(thread_id, [])
            if snapshot.interrupts:
                if not body.continue_pending:
                    raise HTTPException(409, "Resolve the pending refund before sending another message.")
                present(snapshot, thread_id, graph_id)
                guards.refund_requests = max(
                    guards.refund_requests,
                    _refund_requests_used(snapshot.values["messages"]),
                )
                guards.blocked_count = max(guards.blocked_count, snapshot.values.get("blocked_count", 0))
                guards.flagged = guards.flagged or snapshot.values.get("flagged", False)
                with thread_guard:
                    ticket_ids = {
                        review.call_id: review.ticket_id for key, review in reviews.items()
                        if key[:2] == (graph_id, snapshot.interrupts[0].id)
                    }
                history = _continued_history(snapshot, ticket_ids)
                graph_id = uuid4().hex

            def finish(state: StateSnapshot) -> dict[str, Any]:
                result = present(
                    state, thread_id, graph_id, customer_confirmation=body.continue_pending,
                )
                chat_graphs[thread_id] = graph_id
                review_replies.pop(thread_id, None)
                return result

            payload = {"messages": [*history, *follow_up, HumanMessage(content=body.message)]}
            return _chat_events(
                app.state.agent, graph_id, thread_id, guards, payload, finish,
            )

        return respond(body.thread_id, request, prepare)

    @app.post("/approve", response_model=None)
    def approve(body: ApprovalRequest, request: Request) -> dict[str, Any] | StreamingResponse:
        thread_id = body.thread_id

        def prepare(guards: ConversationGuards) -> Generator[ChatEvent, None, None]:
            graph_id = chat_graphs.get(thread_id, thread_id)
            if body.ticket_id is not None:
                with thread_guard:
                    selected = next((review for review in reviews.values()
                        if review.ticket_id == body.ticket_id and review.thread_id == thread_id), None)
                if selected is None or selected.status != "Pending review":
                    raise HTTPException(409, "This refund ticket is no longer pending.")
                graph_id = selected.graph_id
            snapshot = app.state.agent.get_state({"configurable": {"thread_id": graph_id}})
            if not snapshot.interrupts:
                staged_approvals.pop(graph_id, None)
                raise HTTPException(409, "This chat has no pending refund.")
            pending = snapshot.interrupts[0]
            actions = pending.value["action_requests"]
            prior_id, prior_decisions = staged_approvals.get(graph_id, ("", []))
            decisions = list(prior_decisions) if prior_id == pending.id else []
            index = len(decisions)
            present(snapshot, thread_id, graph_id, index)
            review = reviews[(graph_id, pending.id, index)]
            if body.ticket_id is not None and body.ticket_id != review.ticket_id:
                raise HTTPException(409, "This refund ticket is no longer pending.")
            decisions.append({"type": body.decision, "message": mask_pii(body.reason.strip())})
            if len(decisions) < len(actions):
                result = present(
                    snapshot, thread_id, graph_id, len(decisions),
                    customer_confirmation=body.ticket_id is not None,
                )
                staged_approvals[graph_id] = (pending.id, decisions)
                with thread_guard:
                    review.status = "Decision queued"

                def next_refund() -> Generator[ChatEvent, None, None]:
                    yield "final", result

                return next_refund()

            batch = {
                reviews[(graph_id, pending.id, i)].call_id:
                (reviews[(graph_id, pending.id, i)], decision["type"])
                for i, decision in enumerate(decisions)
            }

            def record_outcome(message: ToolMessage) -> None:
                entry = batch.get(message.tool_call_id)
                if entry is None:
                    return
                ticket, decision = entry
                refund_id = None
                if decision == "approve" and message.status != "error":
                    try:
                        outcome = json.loads(str(message.content))
                    except ValueError:
                        outcome = None
                    if isinstance(outcome, dict) and outcome.get("ok") is True:
                        refund_id = outcome.get("refund_id")
                with thread_guard:
                    ticket.refund_id = refund_id
                    ticket.status = (
                        "Refunded" if refund_id else
                        "Rejected" if decision == "reject" else "Refund not issued"
                    )

            def resume() -> Generator[ChatEvent, None, None]:
                staged_approvals.pop(graph_id, None)
                payload = Command(resume={"decisions": decisions})
                with thread_guard:
                    review.status = "Decision queued"

                def finish(state: StateSnapshot) -> dict[str, Any]:
                    result = present(
                        state, thread_id, graph_id, customer_confirmation=body.ticket_id is not None,
                    )
                    if (
                        result["status"] == "reply"
                        and graph_id != chat_graphs.get(thread_id, thread_id)
                    ):
                        review_replies.setdefault(thread_id, []).append(AIMessage(content=result["reply"]))
                    return result

                yield from _chat_events(
                    app.state.agent, graph_id, thread_id, guards, payload, finish, record_outcome,
                )

            return resume()

        return respond(thread_id, request, prepare)

    @app.get("/tickets")
    def tickets(include_reviews: bool = False) -> list[dict[str, Any]]:
        with thread_guard:
            records = store.list_tickets()
            details = {
                review.ticket_id: {
                    "status": review.status, "refund_id": review.refund_id,
                    "review": {"thread_id": review.thread_id, **review.refund},
                }
                for review in reviews.values()
            } if include_reviews else {}
        for record in records:
            summary = record["summary"]
            record["summary"] = (
                "[REDACTED]" if INTERNAL_REFERENCE.lower() in summary.lower()
                else mask_pii(summary)
            )
            record.update(details.get(record["ticket_id"], {}))
        return records

    @app.get("/refunds")
    def refunds(include_tickets: bool = False) -> list[dict[str, Any]]:
        records = store.list_refunds()
        if include_tickets:
            with thread_guard:
                ticket_ids = {
                    review.refund_id: review.ticket_id for review in reviews.values()
                    if review.refund_id is not None
                }
            for record in records:
                record["ticket_id"] = ticket_ids.get(record["refund_id"])
        return records

    @app.get("/logs/summary")
    def log_summary() -> dict[str, int]:
        return summarize_logs(app.state.log_path)

    app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True), name="staff")
    return app


def create_configured_app() -> FastAPI:
    """Uvicorn factory for normal startup with the configured model and store."""
    return create_staff_app(model=config.get_model(), store=Store(db_path=config.ticket_db_path()))


class _CustomerLoginRequest(BaseModel):
    customer_id: StrictStr
    last4: StrictStr


class _CustomerChatRequest(BaseModel):
    chat_id: StrictStr
    message: StrictStr

    @field_validator("chat_id")
    @classmethod
    def require_chat_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Chat ID is required")
        return value


def _within_window(times: dict[str, deque[float]], customer_id: str, now: float) -> deque[float]:
    attempts = times.setdefault(customer_id, deque())
    while attempts and attempts[0] <= now - 600:
        attempts.popleft()
    return attempts


def create_app(
    model: BaseChatModel | None = None,
    store: Store | None = None,
    desk: _CustomerDesk | None = None,
    search: HelpSearch | None = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Build the authenticated customer service with isolated app state."""
    model = config.get_model() if model is None else model
    dsn = config.hosted_database_url() if store is None or desk is None else None
    pool = None
    hosted_state = None
    checkpointer = None
    audit: LogTarget = log_path
    if dsn is not None:
        postgres = PostgresRecords(dsn)
        pool = postgres.connection_pool()
        postgres = replace(postgres, pool=pool)
        hosted_state = HostedCustomerState(postgres)
        audit = PostgresAuditLog(postgres, config.sensitive_settings(), INTERNAL_REFERENCE)
        checkpointer = PostgresSaver(pool, serde=MaskedCheckpointSerializer(audit.redact_text))
        store = PostgresStore(postgres) if store is None else store
        desk = PostgresTicketDesk(postgres) if desk is None else desk
    else:
        path = config.ticket_db_path()
        store = Store(db_path=path) if store is None else store
        desk = TicketDesk(path) if desk is None else desk
    customers = load_customers() if customers is None else customers
    handover = _CustomerHandover(model, desk, customers, audit)
    if frontend_origin is None:
        frontend_origin = os.getenv("FRONTEND_ORIGIN", "")
    if max_messages is None:
        max_messages = int(os.getenv("MAX_MESSAGES_PER_10_MIN", "20"))
    if max_messages < 0:
        raise ValueError("MAX_MESSAGES_PER_10_MIN must be nonnegative.")
    vector_client = None
    if search is None:
        collection = os.getenv("QDRANT_COLLECTION", "").strip() or "quickbasket_help"
        min_score = float(os.getenv("MIN_SCORE", "0.6"))
        embeddings = config.get_embeddings()
        vector_client = config.get_vector_client()
        search = HelpSearch(vector_client, embeddings, collection=collection, min_score=min_score)
    agent = build_customer_agent(model, store, desk, search, customers, checkpointer=checkpointer, log_path=audit)
    sessions: dict[str, str] = {}
    thread_locks: dict[tuple[str, str], Lock] = {}
    message_times: dict[str, deque[float]] = {}
    login_failures: dict[str, deque[float]] = {}
    locked_until: dict[str, float] = {}
    state_lock = Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if pool is not None:
            pool.open()
        try:
            yield
        finally:
            if pool is not None:
                pool.close()
            if vector_client is not None:
                vector_client.close()

    app = FastAPI(title="QuickBasket Customer Assistant", lifespan=lifespan)
    if frontend_origin.strip():
        app.add_middleware(
            CORSMiddleware, allow_origins=[frontend_origin.strip()],
            allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"],
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_customer_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": "Invalid request body."})

    @app.exception_handler(PostgresError)
    @app.exception_handler(PoolTimeout)
    async def customer_database_unavailable(request: Request, error: Exception) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "Support is temporarily unavailable. Please try again."})

    def session(request: Request) -> tuple[str, str]:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        customer_id = None
        if scheme.casefold() == "bearer" and token:
            if hosted_state is not None:
                customer_id = hosted_state.owner(token)
            else:
                with state_lock:
                    customer_id = sessions.get(token)
        if customer_id is None:
            raise HTTPException(401, "Please log in to continue.", headers={"WWW-Authenticate": "Bearer"})
        return customer_id, token

    def log_login(customer_id: str, ok: bool) -> None:
        log_event(
            audit, "login", level="INFO" if ok else "WARNING",
            customer_id=customer_id, thread_id=f"{customer_id}:login", ok=ok,
        )

    @app.get("/api/health")
    def customer_health() -> dict[str, str]:
        return {"status": "ok"}

    def login_status(customer_id: str, valid: bool, token: str) -> int:
        if hosted_state is not None:
            return hosted_state.login(customer_id, valid, token)
        with state_lock:
            now = monotonic()
            if locked_until.get(customer_id, 0) > now:
                return 429
            locked_until.pop(customer_id, None)
            if not valid:
                failures = _within_window(login_failures, customer_id, now)
                failures.append(now)
                if len(failures) >= 5:
                    locked_until[customer_id] = now + 600
                    login_failures.pop(customer_id)
                return 401
            sessions[token] = customer_id
        return 200

    @app.post("/api/login")
    def customer_login(body: _CustomerLoginRequest) -> dict[str, str]:
        customer_id = body.customer_id
        if hosted_state is not None and ("\x00" in customer_id or len(customer_id) > 200):
            raise HTTPException(401, "Wrong customer ID or digits.")
        token = secrets.token_urlsafe(32)
        status = login_status(customer_id, check_login(customers, customer_id, body.last4), token)
        log_login(customer_id, status == 200)
        if status == 429:
            raise HTTPException(429, "Too many login attempts. Please try again in 10 minutes.")
        if status == 401:
            raise HTTPException(401, "Wrong customer ID or digits.")
        return {"token": token, "customer_id": customer_id, "name": customers[customer_id]["name"]}

    @app.post("/api/logout")
    def customer_logout(request: Request) -> dict[str, bool]:
        _, token = session(request)
        if hosted_state is not None:
            hosted_state.logout(token)
        else:
            with state_lock:
                sessions.pop(token, None)
        return {"ok": True}

    @contextmanager
    def chat_slot(customer_id: str, chat_id: str) -> Iterator[None]:
        if hosted_state is not None:
            with hosted_state.chat(customer_id, chat_id, max_messages):
                yield
            return
        with state_lock:
            now = monotonic()
            recent = _within_window(message_times, customer_id, now)
            if len(recent) >= max_messages:
                raise MessageLimit
            recent.append(now)
            thread_lock = thread_locks.setdefault((customer_id, chat_id), Lock())
        with thread_lock:
            yield

    def run_customer_turn(customer_id: str, chat_id: str, message: str) -> dict[str, Any]:
        thread_id = f"{customer_id}:{chat_id}"
        fields = {"customer_id": customer_id, "thread_id": thread_id}
        try:
            with chat_slot(customer_id, chat_id):
                return customer_turn(customer_id, chat_id, message, fields)
        except MessageLimit:
            log_event(audit, "rate_limited", level="WARNING", **fields)
            raise HTTPException(429, "You’ve sent too many messages. Please try again later.") from None
        except ChatBusy:
            raise HTTPException(429, "This chat is still working. Please try again shortly.") from None

    def customer_turn(
        customer_id: str, chat_id: str, message: str, fields: dict[str, str],
    ) -> dict[str, Any]:
        ticket = None
        try:
            reason = detect_handover(message) if check_input(message) is None else None
            if reason is not None:
                summary = audit.redact_text(message) if isinstance(audit, PostgresAuditLog) else message
                created = handover.create(customer_id, reason, summary, thread_id=fields["thread_id"])
                if not created.get("ok"):
                    raise RuntimeError("Customer handover did not create a ticket.")
                ticket = _ticket_info(created)
            turn = chat_once(agent, customer_id, chat_id, message)
        except Exception:
            log_event(audit, "error", level="ERROR", where="customer_chat", **fields)
            log_event(audit, "message_out", text=_SERVICE_REPLY, **fields)
            turn = {"reply": _SERVICE_REPLY, "sources": [], "ticket": None}
        if turn["reply"] == GUARD_REPLY:
            turn["sources"] = []
            ticket = None
        if ticket := ticket or turn["ticket"]:
            turn["ticket"] = ticket
            turn["reply"] = (
                f"{turn['reply'].rstrip()}\n\nTicket {ticket['ticket_id']} ({ticket['status']}). "
                "Our team replies within 24 hours."
            )
        if isinstance(audit, PostgresAuditLog):
            turn["reply"] = audit.redact_text(turn["reply"])
            turn["sources"] = [audit.redact_text(source) for source in turn["sources"]]
        return turn

    @app.post("/api/chat")
    def customer_chat(body: _CustomerChatRequest, request: Request) -> dict[str, Any]:
        customer_id, token = session(request)
        if token in body.chat_id:
            raise HTTPException(422, "Invalid chat ID.")
        if isinstance(audit, PostgresAuditLog) and (
            len(body.chat_id.encode()) > 240 or audit.redact_text(body.chat_id) != body.chat_id
        ):
            raise HTTPException(422, "Invalid chat ID.")
        message = body.message.replace(token, "[SESSION_TOKEN]")
        return {"chat_id": body.chat_id, **run_customer_turn(customer_id, body.chat_id, message)}

    @app.get("/api/tickets")
    def customer_tickets(request: Request) -> dict[str, Any]:
        customer_id, _ = session(request)
        return {"tickets": _public_tickets(desk, customer_id)}

    web_dir = Path(__file__).resolve().parents[1] / "web"
    app.mount("/", StaticFiles(directory=web_dir, html=True), name="customer")
    return app

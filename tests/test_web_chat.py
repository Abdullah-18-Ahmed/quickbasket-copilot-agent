"""Offline browser acceptance tests for the customer web chat."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from playwright.sync_api import Locator, Page, Request, Route, expect, sync_playwright

from copilot import config
from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, help_match

DATA = Path(__file__).resolve().parents[1] / "data"
ORIGIN = "http://localhost"
LOGIN_ERROR = "Wrong customer ID or digits."
CARD_QUESTION = "Can I pay with a debit card?"
CARD_ANSWER = "Debit and credit cards are accepted at your door."
CARD_SOURCE = "Payment methods › Card on delivery"
FEE_QUESTION = "What is the standard delivery fee?"
FEE_ANSWER = "The standard delivery fee is Rs 150 per order."
HUMAN_REQUEST = "I want to talk to a person."
HUMAN_REPLY = "I have sent your request to the support team."
REPLY_TIME = "Our team replies within 24 hours."
FAKE_KEYS = {
    "GOOGLE_API_KEY": "fake-web-test-google-key",
    "GEMINI_API_KEY": "fake-web-test-gemini-key",
    "OPENAI_API_KEY": "fake-web-test-openai-key",
    "QDRANT_API_KEY": "fake-web-test-vector-key",
}


class Browser:
    def __init__(
        self, page: Page, client: TestClient, model: FakeChatModel, desk: TicketDesk,
        search: Mock,
    ) -> None:
        self.page = page
        self.client = client
        self.model = model
        self.desk = desk
        self.search = search
        self.requests: list[Request] = []
        self.assets: list[tuple[str, str]] = []
        self.pending_chat: tuple[Route, Response] | None = None
        self.hold_chat = False

    def serve(self, route: Route) -> None:
        request = route.request
        self.requests.append(request)
        target = urlsplit(request.url)
        if f"{target.scheme}://{target.netloc}" != ORIGIN:
            route.abort()
            return
        path = target.path
        if target.query:
            path += f"?{target.query}"
        headers = {
            name: value for name, value in request.all_headers().items()
            if name in ("authorization", "content-type", "accept")
        }
        response = self.client.request(
            request.method, path, headers=headers, content=request.post_data_buffer,
        )
        if not target.path.startswith("/api/") and response.is_success:
            self.assets.append((target.path, response.text))
        if target.path == "/api/chat" and self.hold_chat:
            assert self.pending_chat is None
            self.pending_chat = route, response
            return
        self.fulfill(route, response)

    @staticmethod
    def fulfill(route: Route, response: Response) -> None:
        route.fulfill(
            status=response.status_code, body=response.content,
            content_type=response.headers.get("content-type", "text/plain"),
        )

    def release_chat(self) -> None:
        assert self.pending_chat is not None, "Browser did not send the chat request."
        route, response = self.pending_chat
        self.pending_chat = None
        self.hold_chat = False
        self.fulfill(route, response)

    def open(self) -> None:
        response = self.page.goto(f"{ORIGIN}/")
        assert response is not None and response.status == 200, "Customer web chat is not served at /."

    def button(self, label: str) -> Locator:
        return self.page.get_by_role("button", name=label, exact=True)

    def login_form(self, customer: str, digits: str) -> None:
        self.page.get_by_label(re.compile(r"customer id", re.I)).fill(customer)
        self.page.get_by_label(re.compile(r"last (?:four|4)|phone digits", re.I)).fill(digits)
        self.page.get_by_role("button", name=re.compile(r"^(sign|log) in$", re.I)).click()

    def login(self) -> None:
        self.open()
        self.login_form("C-101", "4567")
        expect(self.button("Send")).to_be_visible()

    def send(self, message: str) -> None:
        self.page.get_by_role("textbox", name=re.compile("message", re.I)).fill(message)
        self.button("Send").click()

    def help_reply(self, question: str, filename: str, section: str, reply: str) -> None:
        self.search.search.return_value = help_match(filename, section)
        self.model.responses.extend([
            {"name": "search_help", "args": {"query": question}},
            reply,
        ])

    def requests_to(self, path: str) -> list[Request]:
        return [request for request in self.requests if urlsplit(request.url).path == path]


@pytest.fixture
def browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Browser]:
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for name, value in FAKE_KEYS.items():
        monkeypatch.setenv(name, value)
    for name in ("get_model", "get_embeddings", "get_vector_client"):
        monkeypatch.setattr(config, name, Mock(side_effect=AssertionError(f"Live dependency: {name}")))

    model = FakeChatModel()
    desk = TicketDesk(":memory:")
    search = Mock(spec=["search"])
    search.search.return_value = {"found": False, "results": [], "error": None}
    app = create_app(
        model=model, store=Store(DATA, today="2026-12-21"), desk=desk,
        search=search, customers=load_customers(DATA / "customers.json"),
        log_path=tmp_path / "customer.jsonl", frontend_origin="", max_messages=20,
    )
    with TestClient(app, base_url=ORIGIN) as client, sync_playwright() as playwright:
        channel = "msedge" if sys.platform == "win32" else None
        driver = playwright.chromium.launch(channel=channel)
        try:
            page = driver.new_page(service_workers="block")
            page.set_default_timeout(3000)
            harness = Browser(page, client, model, desk, search)
            page.route("**/*", harness.serve)
            yield harness
        finally:
            driver.close()


def _card_help(browser: Browser) -> None:
    browser.help_reply(CARD_QUESTION, "06-payment-methods.md", "Card on delivery", CARD_ANSWER)


def _handover_reply(browser: Browser) -> None:
    browser.model.responses.append(HUMAN_REPLY)
    browser.model.structured_responses.append({
        "category": "other", "priority": "normal", "language": "english",
        "order_id": None, "summary": "Customer asks to speak with staff", "needs_human": True,
    })


def test_W1a_valid_customer_login_opens_chat(browser: Browser) -> None:
    browser.login()

    request, = browser.requests_to("/api/login")
    assert request.method == "POST"
    assert request.post_data_json == {"customer_id": "C-101", "last4": "4567"}
    expect(browser.page.get_by_role("textbox", name=re.compile("message", re.I))).to_be_visible()


def test_W1b_wrong_id_and_digits_show_same_error(browser: Browser) -> None:
    browser.open()

    for customer, digits in (("C-101", "0000"), ("C-999", "4567")):
        with browser.page.expect_response(f"{ORIGIN}/api/login") as response:
            browser.login_form(customer, digits)
        assert response.value.status == 401
        expect(browser.page.get_by_text(LOGIN_ERROR, exact=True)).to_be_visible()
        expect(browser.page.get_by_label(re.compile("customer id", re.I))).to_be_visible()
        expect(browser.button("Send")).to_be_hidden()


def test_W2a_pending_message_disables_send_until_reply(browser: Browser) -> None:
    browser.login()
    browser.help_reply(FEE_QUESTION, "03-delivery-times-and-fees.md", "Delivery fee", FEE_ANSWER)
    browser.hold_chat = True

    field = browser.page.get_by_role("textbox", name="Message")
    send = browser.button("Send")
    expect(send).to_be_disabled()
    field.fill("   ")
    expect(send).to_be_disabled()
    field.fill(FEE_QUESTION)
    expect(send).to_be_enabled()
    field.press("Enter")
    typing = browser.page.get_by_text(re.compile(r"^typing(?:…|\.\.\.)$", re.I))
    expect(browser.page.get_by_text(FEE_QUESTION, exact=True)).to_be_visible()
    expect(browser.button("Send")).to_be_disabled()
    expect(typing).to_be_visible()
    expect(browser.page.get_by_text(FEE_ANSWER, exact=True)).to_be_hidden()
    assert len(browser.requests_to("/api/chat")) == 1

    browser.release_chat()
    expect(browser.page.get_by_text(FEE_ANSWER, exact=True)).to_be_visible()
    expect(typing).to_be_hidden()
    expect(send).to_be_disabled()
    field.fill(CARD_QUESTION)
    expect(send).to_be_enabled()


def test_W3a_source_appears_below_its_answer(browser: Browser) -> None:
    browser.login()
    _card_help(browser)
    browser.send(CARD_QUESTION)
    expect(browser.page.get_by_text(CARD_SOURCE, exact=False)).to_be_visible()

    browser.model.responses.append("For another question, please ask in this chat.")
    browser.send("Can I ask another question?")
    expect(browser.page.get_by_text("For another question, please ask in this chat.")).to_be_visible()
    log = browser.page.get_by_role("log")
    transcript = log.inner_text()
    assert transcript.index(CARD_ANSWER) < transcript.index(CARD_SOURCE)
    assert transcript.index(CARD_SOURCE) < transcript.index("Can I ask another question?")
    assert transcript.count(CARD_SOURCE) == 1


def test_W4a_chat_shows_ticket_number_and_status(browser: Browser) -> None:
    browser.login()
    _handover_reply(browser)

    with browser.page.expect_response(f"{ORIGIN}/api/chat") as response:
        browser.send(HUMAN_REQUEST)
    assert response.value.json()["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    log = browser.page.get_by_role("log")
    expect(log.get_by_text(HUMAN_REPLY, exact=False)).to_be_visible()
    expect(log).to_contain_text("T-0001")
    expect(log).to_contain_text(re.compile(r"\bopen\b", re.I))
    transcript = log.inner_text()
    assert transcript.index(HUMAN_REPLY) < transcript.index("T-0001")


def test_W5a_my_tickets_shows_own_status_and_staff_reply(browser: Browser) -> None:
    own = browser.desk.create("C-101", "asked_for_human", "Damaged milk", order_id="QB-1001")
    other = browser.desk.create("C-102", "asked_for_human", "Missing sugar", order_id="QB-1002")
    staff_reply = "Please keep the damaged item until we finish checking."
    browser.desk.reply(own["ticket_id"], staff_reply)
    browser.desk.add_note(own["ticket_id"], "Private dispatch note")
    browser.login()

    browser.button("My tickets").click()

    expect(browser.page.get_by_text(staff_reply, exact=False)).to_be_visible()
    expect(browser.page.get_by_text(own["ticket_id"], exact=False)).to_be_visible()
    expect(browser.page.get_by_text(re.compile(r"waiting(?:_| )on(?:_| )customer", re.I))).to_be_visible()
    expect(browser.page.get_by_text(other["ticket_id"], exact=False)).to_be_hidden()
    expect(browser.page.get_by_text("Private dispatch note", exact=False)).to_be_hidden()


def test_W6a_talk_to_a_person_creates_handover_ticket(browser: Browser) -> None:
    browser.login()
    _card_help(browser)
    browser.send(CARD_QUESTION)
    expect(browser.page.get_by_text(CARD_ANSWER, exact=True)).to_be_visible()
    original, = browser.requests_to("/api/chat")
    _handover_reply(browser)

    with browser.page.expect_response(f"{ORIGIN}/api/chat") as response:
        browser.button("Talk to a person").click()

    handover = response.value.request.post_data_json
    assert handover["chat_id"] == original.post_data_json["chat_id"]
    ticket = response.value.json()["ticket"]
    assert ticket is not None
    saved = browser.desk.get(ticket["ticket_id"])
    assert saved is not None and saved["reason"] == "asked_for_human"
    log = browser.page.get_by_role("log")
    expect(log).to_contain_text(ticket["ticket_id"])
    expect(log).to_contain_text(ticket["status"])
    expect(log).to_contain_text(REPLY_TIME)


def test_W7a_new_chat_clears_history_and_changes_chat_id(browser: Browser) -> None:
    browser.login()
    question = "What should I do if my rider has been out for delivery for over three hours?"
    answer = "Ask in chat so QuickBasket can check the order and contact the rider if needed."
    browser.help_reply(question, "04-order-status.md", "Late orders", answer)
    browser.send(question)
    expect(browser.page.get_by_text(answer, exact=True)).to_be_visible()
    first, = browser.requests_to("/api/chat")

    browser.button("New chat").click()
    expect(browser.page.get_by_text(question, exact=True)).to_be_hidden()
    expect(browser.page.get_by_text(answer, exact=True)).to_be_hidden()
    expect(browser.button("Send")).to_be_visible()
    _card_help(browser)
    browser.send(CARD_QUESTION)
    expect(browser.page.get_by_text(CARD_ANSWER, exact=True)).to_be_visible()

    _, second = browser.requests_to("/api/chat")
    assert first.post_data_json["chat_id"] != second.post_data_json["chat_id"]
    assert len(browser.requests_to("/api/login")) == 1


def test_W7b_logout_clears_view_and_revokes_token(browser: Browser) -> None:
    browser.login()
    _handover_reply(browser)
    browser.send(HUMAN_REQUEST)
    expect(browser.page.get_by_role("log")).to_contain_text("T-0001")
    chat, = browser.requests_to("/api/chat")
    authorization = chat.header_value("authorization")
    assert authorization and authorization.startswith("Bearer ")
    with browser.page.expect_response(f"{ORIGIN}/api/tickets") as tickets:
        browser.button("My tickets").click()
    assert [item["ticket_id"] for item in tickets.value.json()["tickets"]] == ["T-0001"]

    with browser.page.expect_response(f"{ORIGIN}/api/logout") as response:
        browser.button("Sign out").click()

    assert response.value.json() == {"ok": True}
    assert response.value.request.header_value("authorization") == authorization
    expect(browser.page.get_by_label(re.compile("customer id", re.I))).to_be_visible()
    expect(browser.page.get_by_text(HUMAN_REPLY, exact=False)).to_be_hidden()
    expect(browser.page.get_by_text("T-0001", exact=False)).to_be_hidden()
    assert browser.client.get("/api/tickets", headers={"Authorization": authorization}).status_code == 401


@pytest.mark.parametrize("width", [320, 375, 768, 1440])
def test_W8a_responsive_layout_supports_login_chat_and_tickets(browser: Browser, width: int) -> None:
    ticket = browser.desk.create("C-101", "asked_for_human", "Question about card payment")
    assert ticket["ok"]
    browser.page.set_viewport_size({"width": width, "height": 812})
    browser.open()

    def fits_screen() -> bool:
        return browser.page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    assert fits_screen()
    browser.login_form("C-101", "4567")
    expect(browser.button("Send")).to_be_visible()
    field = browser.page.get_by_role("textbox", name="Message")
    initial = field.bounding_box()
    assert initial is not None
    draft = "word " * 150
    browser.page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=ORIGIN)
    browser.page.evaluate("text => navigator.clipboard.writeText(text)", draft)
    field.focus()
    field.press("Meta+V" if sys.platform == "darwin" else "Control+V")
    expect(field).to_have_value(draft)
    resized = field.bounding_box()
    assert resized is not None and resized["height"] == initial["height"]
    assert fits_screen()
    _card_help(browser)
    browser.send(CARD_QUESTION)
    expect(browser.page.get_by_text(CARD_ANSWER, exact=True)).to_be_visible()
    assert fits_screen()
    if width < 672:
        browser.page.set_viewport_size({"width": width, "height": 380})
        expect(field).to_be_in_viewport(ratio=1)
        browser.page.set_viewport_size({"width": width, "height": 812})
        menu = browser.button("Support options")
        expect(browser.button("New chat")).to_be_visible()
        expect(browser.button("My tickets")).to_be_hidden()
        menu.press("Enter")
        expect(menu).to_have_attribute("aria-expanded", "true")
        browser.button("My tickets").press("Escape")
        expect(menu).to_be_focused()
        expect(menu).to_have_attribute("aria-expanded", "false")
        menu.click()
    with browser.page.expect_response(f"{ORIGIN}/api/tickets") as response:
        browser.button("My tickets").click()
    assert response.value.ok
    expect(browser.page.get_by_text(ticket["ticket_id"], exact=False)).to_be_visible()
    assert fits_screen()


def test_W8b_assets_have_no_keys_and_requests_stay_local(browser: Browser) -> None:
    browser.login()
    browser.help_reply(
        "What data do you keep?", "17-privacy.md", "What we keep",
        "QuickBasket keeps your name, phone number, area and orders for delivery.",
    )
    browser.send("What data do you keep?")
    expect(browser.page.get_by_text("area and orders for delivery.", exact=False)).to_be_visible()
    with browser.page.expect_response(f"{ORIGIN}/api/tickets"):
        browser.button("My tickets").click()
    with browser.page.expect_response(f"{ORIGIN}/api/logout"):
        browser.button("Sign out").click()
    expect(browser.page.get_by_label(re.compile("customer id", re.I))).to_be_visible()

    paths = {
        (request.method, urlsplit(request.url).path) for request in browser.requests
        if urlsplit(request.url).path.startswith("/api/")
    }
    assert paths >= {
        ("POST", "/api/login"), ("POST", "/api/chat"),
        ("GET", "/api/tickets"), ("POST", "/api/logout"),
    }
    assert all(request.url.startswith(f"{ORIGIN}/") for request in browser.requests)
    assert any(path == "/" for path, _ in browser.assets)
    for path, content in browser.assets:
        assert all(value not in content for value in FAKE_KEYS.values()), path
        assert not re.search(r"\b(?:GOOGLE|GEMINI|QDRANT|OPENAI)_API_KEY\b", content), path

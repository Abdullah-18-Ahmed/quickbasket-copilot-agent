# Plan: Customer web chat

- Spec: [spec.md](spec.md)

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Serve a plain HTML, CSS, and JavaScript page from the existing customer FastAPI app. Serve it on the same origin as the customer API.
Use the existing login, chat, ticket list, and logout routes. The backend continues to handle identity, handovers, and access to tickets.
Keep login state and the current conversation in memory for the open page. Render the conversation, sources, and public ticket fields as text.
Write all 11 offline browser tests before feature code. Reuse the installed Playwright and the existing test pattern that routes browser requests through FastAPI’s `TestClient`.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | New | Customer login, conversation, chat actions, and My tickets view. |
| `web/styles.css` | New | Layout, loading and error states, and the phone-sized layout. |
| `web/app.js` | New | Session and chat state, requests to the customer backend, and rendering. |
| `copilot/api.py` | Changed | Serve the customer page and its local assets from `create_app`. Register the static mount after the customer routes. |
| `tests/test_web_chat.py` | New | One browser acceptance test per criterion, using an offline customer app. |
| `tests/fakes.py` | Reused | Scripted chat and triage replies, fixture help results, fake embeddings, and in-memory Qdrant. |

The customer page lives in the top-level `web/` directory. The existing staff interface remains under `copilot/web/` and its app factory stays separate. The feature uses the existing dependencies.

## 3. Data

- Keep the session bearer token and current chat ID in browser memory. A sample chat has ID `chat-1`, a question about card payment, and a reply with source `Payment methods › Card on delivery`. A turn can also carry a ticket such as `T-0001` with status `open`.
- Keep chat turns and their sources and ticket details together. Keep the My tickets list separate from the conversation. Render only the documented public ticket fields, and read them afresh when opening My tickets.
- Use the backend-issued token only for authenticated requests to the same origin. Send the customer ID only as a login field. The backend derives the acting customer from the session on other requests.
- Give each conversation a fresh chat ID. Track which session and chat own an outstanding chat request so a late response can be discarded after New chat or Log out. Clear session state on logout or on a 401 from a protected request that belongs to the current session.

## 4. Functions

Use the Section 4 names, request fields, and response fields as written.

| Name | Input | Output or use | Rules |
|---|---|---|---|
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | Existing injected or configured dependencies | Existing customer FastAPI app with the customer page served at `/` after the API routes are registered | W1–W8 |
| `POST /api/login` | `customer_id`, `last4` | On success use `token`, `customer_id`, and `name`. Keep the login form open and show the backend’s error on 401 or 429 | W1 |
| `POST /api/chat` | `Authorization: Bearer <token>` and `chat_id`, `message` | Render `reply`, `sources`, and `ticket` for the returned `chat_id`. A ticket has `ticket_id` and `status`. Handle 401 and 429 through the same request flow | W2–W4, W6–W8 |
| `GET /api/tickets` | `Authorization: Bearer <token>` | Read `tickets` with only `ticket_id`, `status`, `summary`, `order_id`, and `staff_reply` | W5, W8 |
| `POST /api/logout` | `Authorization: Bearer <token>` | `{"ok": true}` confirms the token is no longer valid. The page clears its local session and returns to sign-in | W7, W8 |
| `GET /api/health` | None | Keeps its existing `{"status": "ok"}` response. The customer page does not need to poll it | W8 |

“Talk to a person” sends the message `Talk to a person` via `POST /api/chat` using the current `chat_id`. The backend’s existing `detect_handover(text)` selects `asked_for_human`. Sources, ticket details, and the 24-hour reply line come from the backend response.

## 5. Screens

- **Login** shows Customer ID, Last four phone digits, Sign in, and an error area. Keep the phone digits as text so leading zeros are accepted.
- **Chat** uses a scrollable transcript above a fixed-height input and Send button. Enter submits the message. Disable Send for a blank draft and disable both send actions while a request is pending. Keep New chat visible and move My tickets and Sign out into a disclosure on narrow screens. Size the chat to the visible viewport and respect reduced-motion preferences.
- **My tickets** shows ticket numbers, statuses, and staff replies, plus an empty message when there are no tickets and a visible error if loading fails. Customers can return to their conversation.
- **New chat and Sign out** discard the current transcript and any late chat response. Logout uses the current token to end the backend session. Clear the page’s session state and show an error if the backend cannot confirm logout.

## 6. Test plan

Use the established Playwright launch setup and send intercepted browser requests to a `TestClient` built with the real `create_app` and injected fakes. Use local sample customers, an in-memory ticket desk, and temporary logs. Use the existing fake search result helper for the supplied help pages. Hold and release the chat response explicitly in the loading test. Block requests outside the test backend origin and record their attempted destinations. No network service, real model, or real key is needed.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_W1a_valid_customer_login_opens_chat` | W1-a — Sign in as C-101 with 4567 and see the chat. | `tests/test_web_chat.py` |
| `test_W1b_wrong_id_and_digits_show_same_error` | W1-b — Wrong digits and an unknown customer ID show the same error and keep the login form open. | `tests/test_web_chat.py` |
| `test_W2a_pending_message_disables_send_until_reply` | W2-a — The delivery fee question appears during the delay. Send is disabled and typing is visible until the Rs 150 reply appears. | `tests/test_web_chat.py` |
| `test_W3a_source_appears_below_its_answer` | W3-a — The card-on-delivery source appears under the card-payment answer, in the same turn. | `tests/test_web_chat.py` |
| `test_W4a_chat_shows_ticket_number_and_status` | W4-a — A backend handover ticket is shown with its number and open status on the matching reply. | `tests/test_web_chat.py` |
| `test_W5a_my_tickets_shows_own_status_and_staff_reply` | W5-a — Show the signed-in customer’s status and reply while keeping another customer’s ticket and internal notes private. | `tests/test_web_chat.py` |
| `test_W6a_talk_to_a_person_creates_handover_ticket` | W6-a — The button uses the current chat and creates or reuses an `asked_for_human` ticket. Verify the reason in the injected desk and the 24-hour reply line in the UI. | `tests/test_web_chat.py` |
| `test_W7a_new_chat_clears_history_and_changes_chat_id` | W7-a — Clear the transcript, keep the login, and send the follow-up with a different `chat_id`. | `tests/test_web_chat.py` |
| `test_W7b_logout_clears_view_and_revokes_token` | W7-b — Return to login, clear prior ticket and chat data, and verify that the old token gets 401. | `tests/test_web_chat.py` |
| `test_W8a_responsive_layout_supports_login_chat_and_tickets` | W8-a — Use login, chat, and tickets at phone, tablet, and desktop widths. Verify fixed-height paste, viewport fit, and keyboard menu controls. | `tests/test_web_chat.py` |
| `test_W8b_assets_have_no_keys_and_requests_stay_local` | W8-b — Record login, chat, tickets, and logout requests. Verify same-origin destinations and inspect the served assets for provider-key or service-secret exposure using fake values. | `tests/test_web_chat.py` |

## 7. Risks

- A late fetch can put an old reply into a new conversation or signed-out view. Compare the session and chat associated with the response before updating the screen.
- A static root mount can intercept customer API routes if registered too early. Run the existing customer API suite and the browser tests together.
- Browser content and request traffic can reveal secrets or private fields. Render returned text as text, send authentication only to the QuickBasket backend, and check served assets and destinations with fakes.

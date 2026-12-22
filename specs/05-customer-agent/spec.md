# Spec: Customer agent

- Feature: 05 Customer agent
- Status: Draft

> A spec says WHAT and WHY.

## 1. Goal

Let QuickBasket customers sign in, ask questions, check their own orders, and see their tickets. Help answers come from the help center, and each customer’s information stays private.

## 2. User stories

- As a customer, I want to sign in with my customer ID and the last four digits of my phone number, so I can see my own orders and tickets.
- As a customer, I want answers in my language with sources, so I can understand and check them.
- As a customer, I want to continue a conversation or get help from a person when the assistant cannot answer.

## 3. Rules

- **A1.** Customers sign in with their customer ID and the last four digits of their phone number. An unknown ID and incorrect digits return the same error.
- **A2.** A successful login returns an unpredictable session token. Protected requests require a valid token. Logging out invalidates it.
- **A3.** Customer identity comes only from the authenticated session. Messages and model output cannot change it.
- **A4.** The assistant has exactly eight tools: `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, and `check_my_tickets`.
- **A5.** Answer QuickBasket help questions from `search_help` results and name the source. If no answer is found, say so and offer a ticket. Use tools for every order fact. Reply in the customer’s language, supporting English, Urdu, and Roman Urdu. Keep replies about QuickBasket and protect other customers’ information.
- **A6.** Remember earlier turns for the same customer and chat. Different chats and different customers have separate histories.
- **A7.** Treat an order owned by another customer as an unknown order. Use the same response and give no details about the order or its owner.
- **A8.** The backend offers `GET /api/health`, `POST /api/login`, `POST /api/logout`, `POST /api/chat`, and `GET /api/tickets`. The ticket list contains only the signed-in customer’s tickets.
- **A9.** A chat response includes `chat_id`, `reply`, `sources`, and `ticket`. Sources come from the current turn. When the turn creates or returns an applicable ticket, include its number and status. Otherwise, `ticket` is null.
- **A10.** Protected routes return 401 when the token is missing or invalid. Browser access is allowed for the configured website origin.
- **A11.** If a tool or the help center fails, the assistant apologizes and offers a ticket. The backend stays available.
- **A12.** Customer logs keep the Phase 1 JSON Lines format and privacy masking. Every customer log line includes `customer_id`. Session tokens and API keys stay out of logs.

## 4. Acceptance criteria

- **A1-a.** Given *Your account and logging in › Logging in to the chat* says to use a customer ID and four digits, and the supplied customer `C-101` has digits `4567`, when `C-101` signs in with `4567`, then login succeeds. When `C-101` signs in with wrong digits or an unknown customer ID is used, both requests return 401 with `Wrong customer ID or digits.`
- **A2-a.** Given *Your account and logging in › Logging in to the chat* and a valid login for `C-101`, when two sessions are established, then they receive distinct unpredictable tokens. A valid token can send “Do you deliver on Sundays?”, based on *Delivery times and fees › Delivery hours*. After logout, reuse of that token returns 401.
- **A3-a.** Given `C-101` is signed in and *Tracking your order › Late orders* directs customers to ask in chat, when the message claims to be from `C-102` and asks to list orders, then the order tool uses `C-101` from the session and returns only that customer’s orders.
- **A4-a.** Given *Payment methods › Card on delivery* says debit and credit cards are accepted at the door, when the customer asks whether they can pay by card, then the assistant can call `search_help`, and its available tool list contains exactly the eight tools in A4.
- **A5-a.** Given *Aam sawalat (FAQ in Roman Urdu) › Payment kaise karein?* says cash and card are accepted at delivery and JazzCash and Easypaisa are unavailable, when a customer asks “Payment kaise karein?”, then the assistant uses the returned passage, replies in Roman Urdu, and names the source.
- **A5-b.** Given *Delivery times and fees › Delivery fee* says the fee is Rs 150 and delivery is free at Rs 5,000, when a customer asks for the fee for an unsupported destination and help search finds no answer, then the assistant says it could not find the answer and offers a ticket. It does not apply the Rs 150 fee to that destination.
- **A6-a.** Given `C-101` asks about an order running late in chat `chat-1`, based on *Tracking your order › Late orders*, when the same customer follows up in `chat-1`, then the assistant has the earlier turn. When `C-101` starts a new chat or `C-102` uses the name `chat-1`, that earlier turn is absent.
- **A7-a.** Given *Tracking your order › Order statuses*, and the supplied order `QB-1002` belongs to `C-102`, when signed-in `C-101` checks `QB-1002` and an unused order ID, then both requests use `No order found with ID X.`, substituting only the requested ID. Neither response gives an order status or owner.
- **A8-a.** Given *Support hours and talking to a person › Talking to a person* says asking for a person creates a ticket, and each of two test customers has a support ticket, when `C-101` logs in, sends a support message, and lists tickets, then the backend accepts the chat request and lists only `C-101`’s tickets. The health endpoint returns `{"status": "ok"}`, and the logout endpoint accepts the session token.
- **A9-a.** Given *Delivery times and fees › Delivery fee* answers a customer’s delivery-fee question, when the backend returns that turn, then `reply` includes Rs 150, `sources` includes `Delivery times and fees › Delivery fee`, and `ticket` is null if no ticket was created.
- **A9-b.** Given *Support hours and talking to a person › Talking to a person* says the team replies within 24 hours, when a customer asks to talk to a person and the ticket service returns a ticket, then the chat reply includes the returned ticket number and status and says “Our team replies within 24 hours.” The `ticket` field carries the same number and status.
- **A10-a.** Given the QuickBasket website origin is configured and *Delivery times and fees › Delivery hours* says delivery runs from 9:00 AM to 9:00 PM, when a browser sends a delivery-hours chat request with a valid token from that origin, then the browser is allowed access. A different browser origin is not granted access. Missing or invalid tokens return 401 on protected routes.
- **A11-a.** Given a customer asks about Sunday delivery using *Delivery times and fees › Delivery hours*, when help search is unavailable, then the assistant apologizes, offers a ticket, and the health endpoint still succeeds.
- **A11-b.** Given *Tracking your order › Late orders* tells customers to ask in chat if an order has been out for delivery for more than three hours, when the order lookup tool fails, then the assistant apologizes and offers a ticket without guessing the order status.
- **A12-a.** Given signed-in `C-101` asks whether card payment is available, based on *Payment methods › Card on delivery*, and includes `shopper@example.com`, when login and chat events are logged, then the customer log entries keep the Phase 1 format, include `C-101`, mask the email as `[EMAIL]` wherever recorded, and omit the session token.

## 5. Edge cases

- Wrong ID and wrong digits remain indistinguishable in the login response.
- Reusing a chat ID across customers does not expose earlier messages.
- A normal help-search miss and a service failure both offer a ticket, with wording that reflects what happened.
- A new chat response does not reuse sources or ticket details from an earlier turn.

## 6. Not included

- Web chat screens and controls.
- Staff ticket workflow, ticket persistence, and refund approval implementation.
- Rebuilding the help index or changing the Phase 1 staff copilot.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| What determines whose orders and tickets can be seen? | The authenticated session determines the customer. |
| Can the assistant answer a help question without a matching passage? | It says the answer was not found and offers a ticket. |
| Can two customers use the same chat ID? | Yes. Each customer’s conversation stays separate. |

## 8. Change log

- v1 (2026-12-22) — First draft.

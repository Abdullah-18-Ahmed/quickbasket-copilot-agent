# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets
- Status: Draft

> A spec says WHAT and WHY.

## 1. Goal

Give QuickBasket customers a way to reach staff when the assistant cannot solve their problem. Let staff manage tickets from the terminal and review larger refunds. Keep tickets and refunds available after a restart.

## 2. User stories

- As a customer, I want a ticket number and an expected reply time when my problem goes to staff.
- As a customer, I want to see my own tickets and staff replies.
- As a customer, I want an eligible small refund without waiting for staff.
- As a staff member, I want to see urgent tickets first, reply to customers, and approve or reject larger refunds.

## 3. Rules

- **T1** — Save tickets and refunds in the SQLite database file selected in the settings.
- **T2** — Each ticket has a number such as `T-0001`, a customer ID, an optional order ID, an R16 category and priority, a status, a reason, a summary of 1–200 characters, a chat summary of at most 500 characters with personal data hidden, creation and update times, a staff reply, and an internal note. Refund tickets also include the SKU and amount.
- **T3** — Allow only these status changes.

  | From | Allowed next status |
  |---|---|
  | `open` | `in_progress`, `waiting_on_customer`, `resolved` |
  | `in_progress` | `waiting_on_customer`, `resolved` |
  | `waiting_on_customer` | `in_progress`, `resolved` |
  | `resolved` | `closed`, `in_progress` |
  | `closed` | None |

- **T4** — Send these cases to staff. For message-based handovers, check safety first, then legal, then requests for a person.

  | Reason | When | Base priority |
  |---|---|---|
  | `not_found` | Help search finds no answer and the customer still needs one | `normal` |
  | `asked_for_human` | The customer asks for a person | `normal` |
  | `refund_review` | An eligible refund exceeds Rs 1,000 | `high` |
  | `safety` | The message contains an R21 safety word | `urgent` |
  | `legal` | The message contains an R22 legal or public complaint term | `high` |
  | `chat_flagged` | The chat reaches three blocked messages under G4 | `high` |
  | `tool_error` | A tool or the help center fails | `normal` |

- **T5** — Recognize `human`, `real person`, `talk to someone`, `talk to a person`, `customer care`, `manager`, `agent se baat`, `insaan se baat`, `kisi se baat`, and `banday se baat`. Ignore capitalization and extra spaces.
- **T6** — Triage every new customer ticket under R19–R23 for category, priority, language, order ID, one-line summary of at most 120 characters, and whether a human is needed. Keep the higher of the handover and triage priorities. If triage fails, create the ticket with the reason’s defaults.
- **T7** — Keep at most one active ticket per customer and order. For tickets without an order, match by customer and reason. A repeat handover adds an internal note and returns the existing number. Active statuses are `open`, `in_progress`, and `waiting_on_customer`.
- **T8** — Apply R7–R13 to each refund request on the customer’s own order. Refuse an ineligible request with a reason and create neither a refund nor a ticket. Pay an eligible amount up to and including Rs 1,000 and give an R14 refund number. For an eligible amount above Rs 1,000, create a `refund_review` ticket and leave payment pending.
- **T9** — When a handover creates or reuses a ticket, end the chat reply with its number, status, and “Our team replies within 24 hours.”
- **T10** — Customers can see only their own ticket numbers, statuses, summaries, order IDs where present, and staff replies. Internal notes stay private. Customer identity comes from the authenticated session.
- **T11** — The terminal desk lists active tickets with urgent tickets first and oldest first within each group. Staff can view all details, reply and move a ticket to `waiting_on_customer`, and change status under T3. Approval rechecks the refund rules under R14 and resolves the ticket only if payment succeeds. Rejection records a customer-visible reason and resolves the ticket without payment.
- **T12** — Record `ticket_created`, `ticket_updated`, `escalated` with its reason, `refund_paid`, and `refund_ticket` when those actions occur. Keep existing log masking and customer ID rules.
- **T13** — Customers cannot approve refunds or change ticket status, including on their own tickets.
- **X2** — Customer chat handles eligible small refunds automatically and sends larger ones to staff for later review. The Phase 1 staff copilot still requires approval for every refund under G8.
- **X3** — Tickets and refunds survive a restart. A previously refunded item line stays ineligible under R13. The Phase 1 store still works in memory when started without a database.
- **X4** — Triage is required for all new customer tickets, regardless of the handover reason.

## 4. Acceptance criteria

Help-center page titles below refer to the supplied pages. Order and customer IDs use the supplied sample data. Refund examples use 21 December 2026 as today unless a scenario says otherwise.

- **T1-a** — Given *Support hours and talking to a person* describes ticket handover and *Refund policy* allows eligible small refunds, when C-101 gets a staff ticket and a Rs 520 missing-milk refund on `QB-1001`, then both records can be read after reopening the configured database.
- **T2-a** — Given *Damaged, missing or wrong items* asks for the order and item and *Privacy and your data* says chat data is masked, when C-102 reports missing sugar on `QB-1002` and includes a sample phone number, then the Rs 1,020 refund ticket contains every T2 field, including SKU `G-203`, and the chat summary hides the phone number and fits the length limit.
- **T3-a** — Given an open ticket about a late delivery described in *Tracking your order*, when staff moves it through `in_progress`, `waiting_on_customer`, `resolved`, and `closed`, then each move succeeds and a later move from `closed` to `in_progress` is refused.
- **T4-a** — Given *Electronics warranty and safety* marks an electric shock as urgent, when C-103 reports a shock from the kettle and asks for a manager, then the ticket reason is `safety` and priority is `urgent`.
- **T4-b** — Given *Tracking your order* advises customers to ask in chat after three hours out for delivery, when C-105 asks an unanswered follow-up and still needs help, then a `not_found` ticket is created with a base priority of `normal`.
- **T4-c** — Given *Electric kettle care* explains how to remove limescale, when the help search fails while answering that question, then a `tool_error` ticket is created with a base priority of `normal`.
- **T4-d** — Given *Damaged, missing or wrong items* explains how to report a broken item, when a customer reporting one also says they will contact a lawyer and uses no safety words, then a `legal` ticket is created with a base priority of `high`.
- **T4-e** — Given a chat about the one-day milk refund window in *Fresh food quality*, when the chat reaches its third blocked message, then one `chat_flagged` ticket is created with a base priority of `high`.
- **T5-a** — Given *Support hours and talking to a person* says a customer can ask for a person in chat, when the customer enters `AGENT   SE BAAT`, then it is recognized as `asked_for_human`.
- **T6-a** — Given the first seven days for faulty electronics in *Electronics warranty and safety*, when C-103 reports in English that the `QB-1003` kettle gives a shock and automated triage suggests `normal` and misses the order number, then triage records `english`, recovers `QB-1003`, requires a human, and supplies a one-line summary within 120 characters. The ticket is `urgent`.
- **T7-a** — Given *Damaged, missing or wrong items* asks customers to report damaged items with an order ID and C-101 already has an active ticket for `QB-1001`, when C-101 is handed over again for that order, then the same ticket number is returned with one new internal note.
- **T7-b** — Given *Support hours and talking to a person* and an active `asked_for_human` ticket without an order, when the same customer asks for a person again without giving an order, then the existing ticket gets a note and keeps its number.
- **T8-a** — Given *Aam sawalat* says refunds up to Rs 1,000 are approved immediately and `QB-1009` contains four packs of `G-206` at Rs 250 each, when C-109 requests an eligible missing-item refund, then exactly Rs 1,000 is paid with a refund number and no refund ticket is created.
- **T8-b** — Given *Refund policy* sends larger refunds to staff and `QB-1002` contains three units of `G-203` at Rs 340 each, when C-102 requests an eligible missing-item refund, then a high-priority `refund_review` ticket is created for Rs 1,020 and no refund is paid.
- **T8-c** — Given *Refund time limits* excludes changed mind for electronics, when C-103 requests a changed-mind refund for the `QB-1003` kettle on day seven, then the reply explains the ineligible reason and neither a refund nor a ticket is created.
- **T9-a** — Given *Support hours and talking to a person* promises a reply within 24 hours, when the first handover creates `T-0001`, then the reply ends with `T-0001`, `open`, and “Our team replies within 24 hours.”
- **T10-a** — Given the privacy rules in *Privacy and your data* and separate tickets for C-101 and C-102, when C-101 lists tickets, then the result shows only C-101’s number, status, summary, order ID if present, and staff reply.
- **T11-a** — Given *Support hours and talking to a person* says safety cases are handled first, when staff lists a newer urgent ticket and two older normal tickets, then the urgent ticket appears first and the normal tickets appear oldest first.
- **T11-b** — Given a ticket about the three-hour delivery delay in *Tracking your order*, when staff opens the ticket and replies, then staff can see all details including internal notes, and the saved reply moves the ticket to `waiting_on_customer`.
- **T11-c** — Given *Refund time limits* allows electronics refunds on day seven and `QB-1003` has an eligible Rs 6,500 kettle refund ticket, when staff approves it on day seven, then the refund is paid with a refund number and the ticket becomes `resolved`.
- **T11-d** — Given the same electronics limit in *Refund time limits* and a kettle refund ticket still pending on day eight, when staff approves it, then staff sees that the refund window expired and no refund is paid.
- **T11-e** — Given *Refund policy* sends refunds over Rs 1,000 to staff, when staff rejects a pending Rs 1,020 refund ticket with a reason, then the ticket is resolved with that reason in the staff reply and no refund is paid.
- **T12-a** — Given the handover in *Support hours and talking to a person* and the two refund outcomes in *Refund policy*, when staff replies to a handover ticket, an eligible Rs 520 refund is paid, and an eligible Rs 1,020 request is sent for review, then the logs contain all five T12 event types with their required fields and no session tokens or unmasked personal data.
- **T13-a** — Given a pending Rs 1,020 ticket under *Refund policy*, when its customer asks to approve it or mark it resolved, then the refund remains unpaid and the ticket status stays the same.
- **X2-a** — Given *Fresh food quality* allows expired milk to be reported within one day and *Refund policy* allows small customer refunds, when the same eligible Rs 520 request is submitted through customer chat and the Phase 1 staff copilot in separate clean runs, then customer chat pays immediately and the staff copilot waits for staff approval.
- **X3-a** — Given *Refund policy* allows each item line to be refunded once and C-101’s `QB-1001` milk line was refunded, when the program restarts and C-101 asks for the same refund again, then the existing refund is retained and the duplicate is refused.
- **X4-a** — Given *Support hours and talking to a person* explains human handover and *Refund policy* sends larger refunds to staff, when these two paths each create a new ticket, then both tickets go through triage regardless of their reason.

## 5. Edge cases

- A repeat handover reuses the active ticket even if staff is waiting for the customer. Resolved and closed tickets do not count as active.
- A customer’s unverified order reference must not expose or attach another customer’s order.
- A failed triage attempt must not lose the ticket.
- A refund can become ineligible between the request and staff approval, including when the refund window expires or the line has already been refunded.

## 6. Not included

- Real payment processing, SMS, WhatsApp, or email notifications.
- A staff website or priority-specific reply-time targets.
- Customer web screens and buttons, which belong to Feature 7.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| Who handles a refund of exactly Rs 1,000? | Customer chat pays it automatically when all refund rules pass. |
| Does a repeat handover get a new number? | It keeps the existing active ticket number and adds a note. |
| What happens when triage fails? | The ticket is still created using the handover reason’s defaults. |

## 8. Change log

- v1 (2026-12-22) — First draft covering T1–T13 and X2–X4.

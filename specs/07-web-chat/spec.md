# Spec: Customer web chat

- Feature: 07 Customer web chat
- Status: Done

> A spec says WHAT and WHY.

## 1. Goal

Let QuickBasket customers sign in, ask questions, and follow support tickets from the website. The chat should work on a phone and use the existing QuickBasket backend.

## 2. User stories

- As a customer, I want to sign in with my customer ID and the last four digits of my phone number.
- As a customer, I want to chat on my phone and see where each answer came from.
- As a customer, I want to reach a person and see the status of my tickets and any staff replies.
- As a customer, I want to start a fresh conversation or sign out when I’m done.

## 3. Rules

- **W1** — The login screen asks for the customer ID and the last four phone digits. If sign-in fails, it shows a clear message. A wrong ID and wrong digits use the same message.
- **W2** — The chat shows a scrollable conversation and a fixed-height, single-line message box next to Send. Enter and Send submit the message. Send is enabled only when the draft contains non-whitespace text and no reply is pending. The typing indicator is visible while waiting for a reply.
- **W3** — Show the sources returned for each answer underneath that answer. An answer with no sources has no source list.
- **W4** — When the backend returns a ticket for a chat message, show its number and status on that reply.
- **W5** — “My tickets” shows the signed-in customer’s tickets, including their numbers, statuses, and staff replies. Internal notes stay private.
- **W6** — “Talk to a person” sends a handover through the current chat. The backend records the reason as `asked_for_human`.
- **W7** — “New chat” starts an empty conversation while keeping the customer signed in. “Sign out” ends the session, clears the visible conversation and tickets, and returns to login.
- **W8** — The web chat fits phone, tablet, and desktop widths. At narrow widths, New chat stays visible and a keyboard-accessible Support options menu contains My tickets and Sign out. The composer stays within the visible viewport. The web chat calls only the QuickBasket backend. The page and its assets contain no API keys or service secrets.

## 4. Acceptance criteria

The examples use the supplied help pages and made-up customer data. Ticket numbers and replies are example backend results.

- **W1-a** — Given *Your account and logging in* says to use the customer ID and the last four phone digits, when sample customer `C-101` signs in with `4567`, then the chat opens.
- **W1-b** — Given the login instructions in *Your account and logging in*, when `C-101` enters `0000` or an unknown customer ID is entered with `4567`, then the login screen stays open and shows “Wrong customer ID or digits.” in both cases.
- **W2-a** — Given *Delivery times and fees* lists the standard fee as Rs 150 per order, when the customer presses Enter to send “What is the standard delivery fee?” and the reply is delayed, then the question is visible, Send is disabled, and “typing…” is shown. When the Rs 150 reply arrives, it appears in the conversation, the indicator disappears, and Send becomes available once the customer enters a new draft.
- **W3-a** — Given *Payment methods* says debit and credit cards are accepted at the door, when the assistant answers the card payment question with the source “Payment methods › Card on delivery,” then that source appears directly below that answer.
- **W4-a** — Given *Support hours and talking to a person* says a handover creates a ticket, when the backend returns `T-0001` with status `open`, then the chat displays both the ticket number and status with the reply.
- **W5-a** — Given *Damaged, missing or wrong items* asks customers to report broken items in chat, and staff has replied “Please keep the damaged item until we finish checking” on `C-101`’s ticket `T-0001`, when `C-101` opens “My tickets,” then the list shows `T-0001`, its `waiting_on_customer` status, and the reply. Other customers’ tickets and internal notes stay hidden.
- **W6-a** — Given *Support hours and talking to a person* says the team replies within 24 hours, when a signed-in customer presses “Talk to a person,” then the backend creates or reuses an `asked_for_human` ticket and the chat shows its number, status, and reply time.
- **W7-a** — Given the current chat answered a question about a rider delay of more than three hours using *Tracking your order*, when the customer selects “New chat,” then the conversation is empty, the customer stays signed in, and the next message starts a separate conversation.
- **W7-b** — Given the customer is signed in and has used the handover described in *Support hours and talking to a person*, when they select “Sign out,” then the login screen returns, the old chat and tickets disappear, and the previous session can no longer access them.
- **W8-a** — Given the card-on-delivery question from *Payment methods*, when the customer signs in, pastes a long draft, asks the question, and opens “My tickets” on a phone, tablet, or desktop, then the composer keeps its height and the views fit without horizontal scrolling. On a phone, the menu supports keyboard navigation and the composer fits when the visible viewport shrinks.
- **W8-b** — Given the privacy commitments in *Privacy and your data*, when the customer signs in, sends a chat message, lists tickets, and logs out, then the page sends those requests only to the QuickBasket backend. The page and its assets contain no provider API keys or service secrets.

## 5. Edge cases

- If a chat request fails, show a clear error, remove “typing…”, and allow the customer to send another non-empty draft.
- If the session is no longer valid, clear the signed-in view and return to login.
- If a reply arrives after “New chat” or “Log out,” keep it out of the new view.
- If the customer has no tickets, show an empty-state message in “My tickets.”

## 6. Not included

- Streaming replies, staff web tools, or online deployment.
- Account registration, password reset, or real payments.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| What does the customer enter to sign in? | Their customer ID and the last four digits of their phone number. |
| What does “Talk to a person” do? | It hands the chat to staff and shows the ticket. The team replies within 24 hours. |
| What happens when I select “New chat” or “Sign out”? | “New chat” starts a fresh conversation. “Sign out” ends the session. |

## 8. Change log

- v1 (2026-12-22) — First draft covering W1–W8.

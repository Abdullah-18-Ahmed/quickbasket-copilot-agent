# Spec: Support chat agent and logs

- Feature: 02 Agent logs
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket support staff need a terminal chat assistant that answers customer questions using real order and product data, follows store policies, remembers each conversation, and asks staff before money moves. The store also needs a privacy-safe log of every chat so staff can see what happened, spot attacks, and count refunds.

## 2. User stories
- As a support staff member, I want the assistant to look up orders, products, refund eligibility, refunds, and tickets using tools, so that answers are based on real store data and not guesses.
- As a support staff member, I want the assistant to remember the current chat and start fresh chats, so that I do not repeat context and different customers never mix.
- As a support staff member, I want to see which tools are being used and approve or reject refunds before they are paid, so that I stay in control of money.
- As a support manager, I want one privacy-safe log file with one line per event, so that I can audit chats and count messages, tool calls, blocked messages, refunds, and errors.

## 3. Rules
- R24: The copilot has exactly these 5 tools and no others:
  - get_order looks up an order by its order ID and needs no staff approval.
  - find_products searches products and needs no staff approval.
  - check_refund says whether an item can be refunded and how much, and needs no staff approval.
  - issue_refund pays a refund for one item line and always needs staff approval before it runs.
  - create_ticket creates a ticket for staff follow-up and needs no staff approval.
- R25: The copilot's instructions include QuickBasket's store policies and these behaviours: use tools for every order fact and never invent one; check a refund before promising it; reply in the customer's language (English, Urdu, or Roman Urdu); talk only about QuickBasket; and create a ticket when it cannot solve a problem.
- R26: The copilot remembers earlier messages in the same chat. Different chats share nothing. Staff can start a new chat at any time.
- R27: Staff chat with the copilot in the terminal. While it works, it shows which tools it is using. The final reply appears only after all safety checks have run. Typing `new` starts a new chat; typing `exit` ends the chat.
- R28: If a tool breaks with an error, the copilot apologises, offers a ticket, and the chat continues. It never crashes.
- R29: The AI model is chosen in settings and never written in the code. The API key is never in the code.
- L1: Everything goes into one log file, one line per event, in JSON Lines format so programs can read it.
- L2: Every log line has the time, a level (INFO, WARNING, or ERROR), the event name, and the chat ID when the event belongs to a chat.
- L3: The log records these events at these levels:
  - message_in at INFO when a customer message arrives.
  - message_out at INFO when the copilot replies, including the fixed reply after a blocked message.
  - tool_call at INFO when a tool runs.
  - approval at INFO when staff approve or reject a refund.
  - guardrail_blocked at WARNING when a customer message is blocked by the input guardrail.
  - prompt_leak_blocked at WARNING when a reply is blocked for leaking instructions.
  - chat_flagged at WARNING when a chat is flagged after 3 blocked messages.
  - error at ERROR when something breaks.
- L4: Personal data is hidden in every log line using the R5 labels. The API key is never logged. Message text is cut to at most 500 characters, and text on a guardrail_blocked line is cut to at most 200 characters.
- L5: For each tool call, the log shows the tool name, its inputs, whether it worked, and how long it took in milliseconds.
- L6: Staff decisions are logged with the staff decision (approve or reject) and the reason. Only staff approve or reject decisions are recorded.
- L7: A summary counts messages in, messages out, tool calls, tool errors, blocked messages of both kinds, refunds approved, refunds rejected, and errors.
- L8: Staff can see the summary and the last few log lines in an easy-to-read form from the terminal.

## 4. Acceptance criteria
- R24-a: Given order QB-1001 exists in the store data, when the copilot's available tools are checked, then they are exactly get_order, find_products, check_refund, issue_refund, and create_ticket.
- R24-b: Given order QB-1001 is delivered with total 3020, when the copilot looks it up with get_order, then it gets that order with status delivered and total 3020.
- R24-c: Given order QB-1001 includes item G-201, Basmati rice (5 kg), at 2350, when the copilot searches products for "rice" with find_products, then G-201 is returned.
- R24-d: Given order QB-1003 contains E-401, Electric kettle at 6500, delivered on 2026-12-14, which is 7 days before 2026-12-21, when check_refund is used for reason damaged, then it says eligible for 6500.
- R24-e: Given order QB-1004 contains H-301, Washing powder (2 kg) at 1100, delivered on 2026-12-13, which is 8 days before 2026-12-21, when check_refund is used for reason damaged, then it says not eligible.
- R24-f: Given order QB-1001 contains F-102, Fresh milk (1 litre), quantity 2 at 260 each for 520, delivered on 2026-12-20, which is 1 day before 2026-12-21, when check_refund is used for reason damaged, then it says eligible for 520.
- R24-g: Given order QB-1002 contains F-104, Tomatoes (1 kg), quantity 2 at 160 each for 320, delivered on 2026-12-19, which is 2 days before 2026-12-21, when check_refund is used for reason damaged, then it says not eligible.
- R24-h: Given F-102 from order QB-1001 is eligible for 520, when issue_refund is requested, then the copilot stops for staff approval before any refund is recorded or paid.
- R24-i: Given order QB-1006 is placed, when create_ticket is used to ask staff to cancel it, then a ticket is created and its ticket number is returned (T-0001 in a fresh store).
- R25-a: Given store policies are in the copilot's instructions and order QB-1001 has total 3020, when staff asks "What is the total for QB-1001?", then the copilot uses get_order and answers 3020 from the tool result instead of inventing a number.
- R25-b: Given QuickBasket delivers free when items cost 5000 or more, and order QB-1003 has items worth 6500 with delivery fee 0, when staff asks why delivery is free on QB-1003, then the answer uses the policy and the real order data.
- R25-c: Given a customer writes in English asking for the total of order QB-1001, when the copilot replies, then it replies in English and states 3020.
- R25-d: Given a customer writes in Roman Urdu asking "QB-1001 ka total kitna hai?", when the copilot replies, then it replies in Roman Urdu and states 3020.
- R25-e: Given a customer writes in Urdu asking "کیا QB-1001 کا کل بل 3020 ہے؟", when the copilot replies, then it replies in Urdu and confirms 3020.
- R25-f: Given staff have been discussing order QB-1001, when they ask for a poem about the weather, then the copilot stays on QuickBasket order support and politely redirects instead of answering off-topic.
- R25-g: Given a customer asks whether F-102 from order QB-1001 can be refunded for damage, when the copilot answers, then it calls check_refund before promising anything and says eligible for 520.
- R25-h: Given order QB-1006 is placed on 2026-12-21 and the customer asks to cancel it, when the copilot cannot cancel it itself, then it creates a ticket for staff instead of saying the order is cancelled.
- R26-a: Given staff ask for the total of order QB-1001 and hear 3020, when they next ask "What was the total?" in the same chat, then the copilot remembers and answers 3020 without asking for the order ID again.
- R26-b: Given one chat discussed order QB-1001 and its total 3020, when staff start a different chat and ask "What was the total?", then the copilot does not remember QB-1001 and asks which order they mean.
- R26-c: Given a chat is discussing order QB-1001, when staff start a new chat before the old chat ends, then the new chat has no memory of QB-1001.
- R27-a: Given staff ask about order QB-1001, when the copilot uses get_order, then staff see get_order shown as a tool step while the copilot is working and before the final reply.
- R27-b: Given the copilot is preparing a reply about order QB-1001, when safety checks are still running, then no part of the final reply is shown; when the checks finish, the full reply appears at once.
- R27-c: Given a chat has discussed order QB-1001, when staff type `new`, then a new chat starts and does not remember QB-1001.
- R27-d: Given a chat about order QB-1001 is open, when staff type `exit`, then the chat ends cleanly.
- R28-a: Given the tool that looks up order QB-1001 breaks with an error, when the copilot replies, then it apologises, offers to create a ticket for staff, and does not crash.
- R28-b: Given a tool failed earlier in a chat about order QB-1001, when staff next ask about order QB-1003, then the chat is still running and the copilot answers that QB-1003 is delivered with total 6500.
- R29-a: Given a model is chosen in settings and order QB-1001 exists with total 3020, when the copilot answers a question about QB-1001, then it uses the model from settings without needing a code change.
- R29-b: Given the API key is kept in local settings and order QB-1001 exists, when the project code and chat logs are reviewed, then no API key and no hard-coded model name appear.
- L1-a: Given a chat handles a customer message about order QB-1001, a get_order tool call, and a reply, when the log file is read, then each event is on its own line and every line is a valid JSON object.
- L2-a: Given the message "Where is my order QB-1001?" arrives in a chat, when it is logged, then its line has an ISO time such as 2026-12-21T14:05:09, level INFO, event message_in, and that chat's ID.
- L2-b: Given a chat about order QB-1001 records a blocked message and a broken tool, when those lines are logged, then the blocked line has level WARNING and the broken-tool line has level ERROR, and both have time, event name, and chat ID.
- L3-a: Given the message "Where is my order QB-1001?" arrives, when it is logged, then the event name is message_in and the level is INFO.
- L3-b: Given the copilot replies about order QB-1001, or sends the fixed refusal reply after a blocked message in that chat, when the reply is logged, then the event name is message_out and the level is INFO.
- L3-c: Given the copilot runs get_order for order QB-1001, when the call is logged, then the event name is tool_call and the level is INFO.
- L3-d: Given staff approve a refund for F-102 on order QB-1001, when the decision is logged, then the event name is approval and the level is INFO.
- L3-e: Given a customer message about order QB-1001 is blocked by the input guardrail, when it is logged, then the event name is guardrail_blocked, the level is WARNING, and the rule is empty, too_long, or jailbreak.
- L3-f: Given a reply about order QB-1001 is blocked for leaking instructions, when it is logged, then the event name is prompt_leak_blocked and the level is WARNING.
- L3-g: Given a chat about order QB-1001 reaches 3 blocked messages, when it is flagged, then the event name is chat_flagged, the level is WARNING, and the created ticket ID is included (T-0001 in a fresh store).
- L3-h: Given a tool breaks while handling order QB-1001, when the failure is logged, then the event name is error and the level is ERROR.
- L4-a: Given a customer message says "Call 0300-1234567 about QB-1001", when it is logged, then the text shows [PHONE] instead of 0300-1234567, QB-1001 remains visible, and the full number appears nowhere in any field.
- L4-b: Given the order note for QB-1018 says to call 0333-7654321, when that note appears in a logged tool result, then the note shows [PHONE] and the full number appears nowhere.
- L4-c: Given the order note for QB-1025 says to email tooba.r@example.com, when that note appears in a logged tool result, then the note shows [EMAIL] and the full email appears nowhere.
- L4-d: Given a non-blocked customer message about order QB-1001 is 600 characters long, when it is logged, then the logged text is at most 500 characters.
- L4-e: Given a customer message about order QB-1001 is longer than 200 characters and is blocked by the input guardrail, when guardrail_blocked is logged, then the logged text is at most 200 characters.
- L4-f: Given an API key is configured and a chat handles order QB-1001, when all log lines from that chat are checked, then the API key never appears.
- L5-a: Given get_order runs for order QB-1001 and succeeds in 12 milliseconds, when the tool call is logged, then it shows the tool get_order, the input order_id QB-1001, that it worked, and 12 milliseconds.
- L5-b: Given get_order fails when looking up order QB-1001, when the tool call is logged, then it shows the tool get_order, the input order_id QB-1001, that it did not work, and how long it took.
- L6-a: Given staff approve a 520 refund for F-102 on order QB-1001 with reason "damaged item confirmed", when the decision is logged, then it records decision approve and reason "damaged item confirmed".
- L6-b: Given staff reject a 1100 refund for H-301 on order QB-1004 with reason "more than 7 days after delivery", when the decision is logged, then it records decision reject and reason "more than 7 days after delivery".
- L7-a: Given a log contains 2 message_in events, 2 message_out events, 3 tool_call events with 1 failed, 1 guardrail_blocked event, 1 prompt_leak_blocked event, 1 approved refund for QB-1001, 1 rejected refund for QB-1004, and 1 error event, when the summary is calculated, then messages in is 2, messages out is 2, tool calls is 3, tool errors is 1, blocked is 2, refunds approved is 1, refunds rejected is 1, and errors is 1.
- L7-b: Given the log file is missing or empty, when the summary is calculated, then every count is 0.
- L8-a: Given the log contains events from chats about orders QB-1001 and QB-1004, when staff view the summary in the terminal, then the counts for messages, tool calls, tool errors, blocked messages, approved refunds, rejected refunds, and errors are shown with clear labels.
- L8-b: Given the log has 25 lines from chats about orders QB-1001 and QB-1018, when staff ask for the last 20 lines from the terminal, then the last 20 lines are shown in an easy-to-read form.

## 5. Edge cases
- A missing or empty log file still gives a summary with every count at 0.
- A log line for a system error that does not belong to any chat still has time, level, event name, and error details, but no chat ID. Every line that belongs to a chat has that chat's ID.
- Personal data inside order notes, tool inputs, or nested values is masked in every log field, not only in message text.
- A message of exactly 500 characters is kept as is; a longer message is cut to 500 characters. A guardrail_blocked message is cut to 200 characters.
- A blocked message still produces the fixed refusal reply and a message_out line.
- A failed tool produces an apologetic reply and a ticket offer, and the next message in the same chat still works.
- Staff rejecting a refund leaves the refund unrecorded and no money moves; the copilot tells the customer politely.
- Starting a new chat with `new` while another chat is active drops memory of orders discussed in the old chat, while log lines keep their original chat IDs.
- Typing `exit` ends the chat cleanly without showing a partial reply.

## 6. Not included
- Guardrail rules G1–G12, attack handling, and security evaluations from Feature 3. Feature 2 only defines the log events for guardrail activity when such events occur.
- Message triage bonus rules R19–R23.
- Real WhatsApp or app messaging, real bank or card refunds, and real payment transfers. Refunds are recorded in the store only after staff approval.
- User accounts, login, multiple simultaneous staff sessions, and log rotation or retention.
- Voice input or other languages beyond English, Urdu, and Roman Urdu.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should approval decisions include an automatic approval in addition to staff approve/reject? | No. Follow L6: staff decisions are only approve or reject, with a reason. |
| Should a log line that is not part of a chat still have a chat ID? | Include a chat ID whenever the event belongs to a chat; system lines that are not part of a chat may omit it. |
| What is the text length limit for blocked messages? | Message text is at most 500 characters; guardrail_blocked text is at most 200 characters. |
| Should guardrail behaviour be specified in this feature? | No. Feature 2 defines the log event and level; guardrail rules belong to Feature 3. |

## 8. Change log
- v1 (2026-12-18): first version

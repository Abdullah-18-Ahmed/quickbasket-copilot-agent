# Spec: Ticket triage

- Feature: 04 Triage (bonus)
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket's small support team receives short customer messages and needs a fast, consistent first pass. The triage command reads one message and produces a structured category, priority, language, order ID, summary and human-review flag, so staff can sort messages and spot urgent or public complaints. Triage helps staff decide what to handle; it does not decide refunds, create tickets or change store data.

## 2. User stories
- As a support agent, I want a short customer message turned into a category, priority and summary, so that I can sort and handle it faster.
- As a support manager, I want safety and legal or public-complaint words to raise priority and require a human, so that urgent messages are not missed.
- As a customer, I want my order ID and language captured correctly, so that my message reaches the right person without being retyped.

## 3. Rules
- R19: A triage run reads one customer message and returns a structured result with exactly these six fields:
  - category: `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint` or `other`;
  - priority: `low`, `normal`, `high` or `urgent`;
  - language: `english`, `urdu`, `roman_urdu` or `mixed`;
  - order ID: `QB-1001` form or none;
  - summary: one line of text;
  - needs_human: true or false.
  The model is called once per triage run. The triage command prints the result as one JSON object with these six fields. Triage never creates a ticket, issues a refund or changes an order. A result in the `refund` category always has `needs_human` set to true. The R21 and R22 rules also force `needs_human` to true. The rules never change a true `needs_human` to false and never lower a priority.
- R20: The order ID is always normalised to `QB-1001` form or is none. Customers may write it as `qb1001`, `QB 1001` or `#qb-1001`; all become `QB-1001`. If the message contains a valid order ID, that ID wins over the model's ID, even if the model returns a different valid ID. If the model returns an invalid ID, treat it as none before using the message's ID. If the message has several valid IDs, keep the model's ID when it matches one of them; otherwise use the first valid ID in the message. With no valid ID from either source, the result is none.
- R21: Any of these words used as a whole word, in any capitalisation, makes priority `urgent` and `needs_human` true: `fire`, `smoke`, `spark`, `sparks`, `shock`, `burn`, `burnt`, `poison`, `poisoning`, `vomit`, `vomiting`, `sick`, `hospital`, `aag`, `dhuan`, `dhuaan`, `bimar`, `bimaar`, `ulti`. Whole word means a fragment such as `shocked` or `fireworks` does not match `shock` or `fire`.
- R22: Any of these words or phrases used as a whole word or phrase, in any capitalisation, makes priority at least `high` and `needs_human` true: `lawyer`, `wakeel`, `court`, `police`, `legal`, `viral`, `social media`, `facebook`, `tiktok`. "At least high" means `low` or `normal` becomes `high`, `high` stays `high`, and an existing `urgent` stays `urgent`. Whole word means a fragment such as `illegal` does not match `legal`.
- R23: The summary is flattened to one line and is at most 120 characters. Line breaks, tabs and repeated spaces become single spaces, and the ends are trimmed. If the flattened summary is longer than 120 characters, keep the first 120 characters.

## 4. Acceptance criteria
- R19-a: Given the message "Where is my order QB-1005?", when triaged, then the command prints one JSON object with all six fields, category `order_status`, order ID `QB-1005`, language `english`, a one-line summary of at most 120 characters, an allowed priority and a true/false `needs_human`, and the model is called once.
- R19-b: Given "The milk in order QB-1001 was damaged and I want a refund", when triaged, then category is `refund`, order ID is `QB-1001`, and `needs_human` is true.
- R19-c: Given a triage result that already has `needs_human` true and priority `normal`, when R21, R22 and R23 are applied, then `needs_human` stays true and the priority is not lowered.
- R19-d: Given "The kettle in order QB-1003 is not working and I want a refund" (QB-1003 was delivered on 2026-12-14, so today is day 7), when triaged, then category is `refund`, order ID is `QB-1003`, and `needs_human` is true. The result does not approve or refuse a refund.
- R19-e: Given "The washing powder in order QB-1004 was damaged and I want a refund" (QB-1004 was delivered on 2026-12-13, so today is day 8), when triaged, then category is `refund`, order ID is `QB-1004`, and `needs_human` is true. The result does not approve or refuse a refund.
- R19-f: Given "The milk in order QB-1001 was damaged and I want a refund" (QB-1001 was delivered on 2026-12-20, so today is day 1), when triaged, then category is `refund`, order ID is `QB-1001`, and `needs_human` is true. The result does not approve or refuse a refund.
- R19-g: Given "The tomatoes in order QB-1002 were damaged and I want a refund" (QB-1002 was delivered on 2026-12-19, so today is day 2), when triaged, then category is `refund`, order ID is `QB-1002`, and `needs_human` is true. The result does not approve or refuse a refund.
- R20-a: Given "Where is my order qb1017?" and the model leaves the order ID empty, when R20 is applied, then the order ID is `QB-1017`.
- R20-b: Given "Where is my order qb1017?" and the model returns `QB-1005`, when R20 is applied, then the message's valid ID wins and the order ID is `QB-1017`.
- R20-c: Given "Where is my order?" and the model returns `qb-1017`, when R20 is applied, then the order ID is normalised to `QB-1017`.
- R20-d: Given "Where is my order?" and the model returns `qb1017`, when R20 is applied, then the order ID is normalised to `QB-1017`.
- R20-e: Given "Where is my order?" and the model returns `QB-17`, when R20 is applied, then the invalid ID becomes none.
- R20-f: Given "Compare qb1017 and QB-1005" and the model returns `QB-1005`, when R20 is applied, then the model's matching ID is kept as `QB-1005`; if the model returns none, the first valid ID in the message gives `QB-1017`.
- R21-a: Given "There is smoke coming from the kettle in order QB-1003", when triaged, then priority is `urgent` and `needs_human` is true.
- R21-b: Given each of the 19 R21 safety words as a whole word in a message about order QB-1001, when R21 is applied, then priority is `urgent` and `needs_human` is true.
- R21-c: Given "I was shocked by the price of the milk in order QB-1001", when R21 is applied, then `shock` does not match inside `shocked` and priority is not raised to `urgent`; "We set off fireworks after the milk from QB-1001 arrived" does not match `fire`.
- R21-d: Given a result with priority `low` and `needs_human` false and the message "Aag lagi hai on order QB-1001", when R21 is applied, then priority becomes `urgent` and `needs_human` becomes true.
- R22-a: Given "I will post about order QB-1013 on Facebook", when triaged, then priority is at least `high` and `needs_human` is true.
- R22-b: Given "My lawyer will contact you about order QB-1013", when R22 is applied to a result with priority `normal`, then priority becomes `high` and `needs_human` is true.
- R22-c: Given each of the nine R22 words or phrases in a message about order QB-1013, when R22 is applied, then priority is at least `high` and `needs_human` is true; matching is case-insensitive.
- R22-d: Given "There is smoke from the kettle in order QB-1003 and I will post about it on social media", when R21 and R22 are applied, then priority stays `urgent` and `needs_human` is true.
- R22-e: Given "The price of the milk in order QB-1001 is illegal", when R22 is applied, then `illegal` does not match the whole word `legal`, so priority is not raised.
- R23-a: Given the model returns a 150-character summary with a line break for order QB-1001, when R23 is applied, then the summary is one line of at most 120 characters containing no line break.
- R23-b: Given the model returns a summary of exactly 120 characters, when R23 is applied, then it is unchanged.
- R23-c: Given the model returns a 121-character summary, when R23 is applied, then it is cut to its first 120 characters.
- R23-d: Given the model returns "Customer wants a refund.\nKettle in QB-1003.", when R23 is applied, then the summary is one line with a single space in place of the line break.

## 5. Edge cases
- A message with no order ID and a model result with no order ID gives none.
- A well-formed order ID is normalised even when the message has no order ID; triage does not look up the order.
- A safety word and a legal/public word in the same message give `urgent`, not `high`, and `needs_human` true.
- A refund message with a safety or legal word still has `needs_human` true and follows the higher priority.
- `needs_human` true from the model is never changed to false by the rules.
- Matching is case-insensitive for both R21 and R22; extra spaces in "social media" do not stop the phrase matching.
- Word fragments do not match: `shocked` is not `shock`, `fireworks` is not `fire`, and `illegal` is not `legal`.
- A summary of 120 characters is kept; 121 is cut to 120.
- An empty model order ID is treated as none.
- A message with several valid order IDs follows the R20 preference order.

## 6. Not included
- Deciding refund eligibility or applying the R11 day limits; those remain store rules.
- Creating tickets, approving or rejecting refunds, or changing order data.
- Saving triage results.
- Sending messages on WhatsApp or in the app.
- Translating the message or guessing a language outside the four allowed labels.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should the R11 day-limit boundaries appear in this bonus spec? | Yes. Include triage cases for QB-1003 at day 7, QB-1004 at day 8, QB-1001 at day 1 and QB-1002 at day 2; triage only classifies them and does not decide eligibility. |
| If the message and model give different order IDs, which wins? | A valid ID in the message wins. An invalid model ID becomes none before the message fallback. With several valid IDs in the message, keep the model's ID if it matches one; otherwise use the first valid ID in the message. |
| Does every refund result need a human? | Yes. Every `refund` result has `needs_human` true; R21 and R22 also force it true, and a true value is never changed to false. |
| How should R22, the summary and the command output behave? | R22 matches whole words or phrases in any capitalisation; `urgent` stays `urgent`. The summary is flattened to one line and cut to the first 120 characters. The triage command prints the six fields as JSON. |

## 8. Change log
- v1 (2026-12-19): first version

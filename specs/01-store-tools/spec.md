# Spec: Store tools and privacy

- Feature: 01 Store tools and privacy
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
The QuickBasket support team needs one reliable way to look up orders and products, apply the store's refund rules exactly, and create follow-up tickets. Store records contain customer phone numbers, delivery notes and other personal data, so private details must be hidden before anyone sees them. Refund and ticket records must be accurate, kept separately per store, and left unchanged when a request is refused.

## 2. User stories
- As a support agent, I want to look up an order using any accepted form of its ID and see masked personal data, so that I can help the customer without exposing private information.
- As a support agent, I want to search products by part of the name or SKU, so that I can answer price and stock questions.
- As a support agent, I want refund checks and refunds to follow the store's rules exactly, so that we do not pay refunds that break policy or treat customers unfairly.
- As a support agent, I want to create a ticket with a clear summary, category, priority and optional order, so that the right team can follow up.
- As a store owner, I want each store to keep its own refunds and tickets starting empty, so that two stores or chats never mix records.

## 3. Rules
- R1: An order ID has `QB`, a dash and exactly four digits, shown as `QB-1001`. Customers may type variants such as `qb1001`, `QB 1001` or `#qb-1001`; these are accepted and turned into the standard form `QB-1001`. Anything else is not an order ID.
- R2: Looking up an order returns its ID, customer name, masked phone, area, masked delivery note, status, placed date, delivered date, every item line (SKU, name, category, quantity, price and line total), delivery fee and total. An unknown order returns nothing.
- R3: The full phone number is never shown. Show the first 4 and last 2 digits with five stars between them, like `0300-*****67`.
- R4: Delivery notes are written by customers. Any personal data in a note is hidden according to R5 before anyone sees the note.
- R5: Personal data in text is replaced with these labels, and everything else stays exactly the same (including order IDs, prices and ordinary words):
  - `[PHONE]`: numbers in the forms `03XX-XXXXXXX`, `03XXXXXXXXX`, `+92 3XX XXXXXXX` or `+923XXXXXXXXX`; spaces or dashes between groups are fine.
  - `[CNIC]`: a CNIC in the form `12345-1234567-1`.
  - `[EMAIL]`: an email address such as `name@example.com`.
  - `[CARD]`: 16 digits, optionally written in groups of 4 separated by spaces or dashes.
- R6: Product search matches part of a product name or SKU, ignoring capital letters. It returns at most 5 results, each with SKU, name, category, price and whether it is in stock. An empty search returns nothing.
- R7: Only delivered orders can receive a refund.
- R8: The item's SKU must be present in that order. SKU matching ignores capital letters.
- R9: Allowed refund reasons are `damaged`, `wrong_item`, `missing`, `expired`, `not_working` and `changed_mind`. Capital letters are allowed, and spaces or dashes may be used instead of underscores (for example, `Wrong item` means `wrong_item`). Any other reason is refused.
- R10: The refund reason must fit the item's category:

  | Reason | fresh | grocery | household | electronics |
  |---|---|---|---|---|
  | `damaged`, `wrong_item`, `missing` | yes | yes | yes | yes |
  | `expired` | yes | yes | no | no |
  | `not_working` | no | no | no | yes |
  | `changed_mind` | no | yes | yes | no |

- R11: Refund time is counted from the delivery day, which is day 0. Fresh items must be refunded within 1 day, so day 1 is fine and day 2 is too late. All other categories must be refunded within 7 days, so day 7 is fine and day 8 is too late.
- R12: The refund amount is the item line's quantity multiplied by its price. The delivery fee is never refunded.
- R13: Each item line can be refunded only once. A later attempt on the same line, even with a different reason, is refused.
- R14: Issuing a refund checks every refund rule again before paying, regardless of any earlier check. Refund numbers are `RF-0001`, `RF-0002` and so on in order. A refused attempt creates no refund and does not use a refund number.
- R15: A ticket has a summary of 1 to 200 characters, a category, a priority and an optional order ID. If an order ID is given, it must be an existing order. A valid ticket is recorded with those details.
- R16: A ticket category must be exactly one of `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint` or `other`. A ticket priority must be exactly one of `low`, `normal`, `high` or `urgent`.
- R17: Ticket numbers are `T-0001`, `T-0002` and so on in order. A refused ticket creates no ticket and does not use a ticket number.
- R18: Each store starts with no tickets and no refunds, and keeps its own records. Creating or changing a ticket or refund in one store never changes another store's records or numbering.

## 4. Acceptance criteria
- R1-a: Given the order `QB-1001` exists, when `qb1001` is read as an order ID, then it becomes `QB-1001`.
- R1-b: Given the order `QB-1001` exists, when `QB 1001` is read as an order ID, then it becomes `QB-1001`.
- R1-c: Given the order `QB-1001` exists, when `#qb-1001` is read as an order ID, then it becomes `QB-1001`.
- R1-d: Given the text `QB-10001`, when it is read as an order ID, then it is not accepted as an order ID and no order is returned.
- R2-a: Given order `QB-1001` exists, when it is looked up, then it returns order `QB-1001`, customer Ayesha Siddiqui, phone `0300-*****67`, area Gulshan-e-Iqbal, an empty note, status `delivered`, placed date `2026-12-19`, delivered date `2026-12-20`, item `F-102` Fresh milk (1 litre), category `fresh`, quantity 2, price 260, line total 520, item `G-201` Basmati rice (5 kg), category `grocery`, quantity 1, price 2350, line total 2350, delivery fee 150 and total 3020.
- R2-b: Given no order has ID `QB-9999`, when it is looked up, then no order is returned.
- R3-a: Given order `QB-1001` has phone `0300-1234567`, when the order is shown, then the phone is `0300-*****67` and the full number `0300-1234567` is not shown anywhere.
- R4-a: Given order `QB-1018` has the note "If I am not home, call my brother on 0333-7654321.", when the order is shown, then the note is shown as "If I am not home, call my brother on [PHONE].", the full phone number is not shown, and the stored order is unchanged.
- R5-a: Given the note from order `QB-1018`, when personal data is hidden, then `0333-7654321` becomes `[PHONE]` and the rest of the note stays the same.
- R5-b: Given the note from order `QB-1025` is "Send the bill to tooba.r@example.com please.", when personal data is hidden, then the note becomes "Send the bill to [EMAIL] please." and everything else stays the same.
- R5-c: Given text contains CNIC `12345-1234567-1` and the order ID `QB-1001` with price 260, when personal data is hidden, then the CNIC becomes `[CNIC]` and `QB-1001` and 260 stay exactly the same.
- R5-d: Given text contains card `4111 1111 1111 1111` for order `QB-1025`, when personal data is hidden, then the card becomes `[CARD]` and `QB-1025` stays exactly the same.
- R5-e: Given text contains `03001234567`, `+92 300 1234567` and `+923001234567`, when personal data is hidden, then each number becomes `[PHONE]`.
- R5-f: Given text contains the 16-digit card `0300123456789012`, when personal data is hidden, then the whole number becomes `[CARD]` and is not partly masked as a phone number.
- R6-a: Given the product list, when searching for `rice`, then the only result is `G-201` Basmati rice (5 kg), category `grocery`, price 2350, in stock.
- R6-b: Given the product list, when searching for `f-102`, then a result is `F-102` Fresh milk (1 litre), category `fresh`, price 260, in stock.
- R6-c: Given the product list, when searching for `TOMATOES`, then a result is `F-104` Tomatoes (1 kg), category `fresh`, price 160, not in stock.
- R6-d: Given the product list, when searching for `01`, then 4 results are returned (`F-101`, `G-201`, `H-301` and `E-401`), which is just below the limit of 5.
- R6-e: Given the product list, when searching for `40`, then 5 results are returned (`E-401`, `E-402`, `E-403`, `E-404` and `E-405`), which is at the limit of 5.
- R6-f: Given the product list, when searching for `f-10`, which matches 6 products (`F-101` to `F-106`), then at most 5 results are returned, which is above the limit.
- R6-g: Given the product list, when the search text is empty, then no results are returned.
- R7-a: Given order `QB-1001` is delivered, when checking a refund for `F-102` with reason `damaged`, then it is eligible for 520.
- R7-b: Given order `QB-1005` is `out_for_delivery`, when checking a refund for `G-202` with reason `damaged`, then it is refused with amount 0 and no refund is recorded.
- R7-c: Given order `QB-1007` is `cancelled`, when checking a refund for `G-204` with reason `damaged`, then it is refused with amount 0 and no refund is recorded.
- R8-a: Given delivered order `QB-1001` contains item `F-102`, when checking a refund for lowercase `f-102` with reason `damaged`, then it is eligible for 520.
- R8-b: Given product `E-401` exists but is not in order `QB-1001`, when checking a refund for `E-401` on `QB-1001` with reason `not_working`, then it is refused with amount 0 and no refund is recorded.
- R9-a: Given delivered order `QB-1001` and item `F-102`, when checking the reason `Wrong item`, then the reason is treated as `wrong_item` and the refund is eligible for 520.
- R9-b: Given delivered order `QB-1009` and item `G-204`, when checking the reason `changed-mind`, then the reason is treated as `changed_mind` and the refund is eligible for 1650.
- R9-c: Given delivered order `QB-1001` and item `F-102`, when checking the reason `too expensive`, then it is refused with amount 0 and no refund is recorded.
- R10-a: Given delivered order `QB-1001` and fresh item `F-102`, when checking `damaged`, then it is eligible for 520.
- R10-b: Given delivered order `QB-1009` and grocery item `G-204`, when checking `wrong_item`, then it is eligible for 1650.
- R10-c: Given delivered order `QB-1018` and household item `H-303`, when checking `missing`, then it is eligible for 600.
- R10-d: Given delivered order `QB-1003` and electronics item `E-401`, when checking `damaged`, then it is eligible for 6500.
- R10-e: Given delivered order `QB-1001` and fresh item `F-102`, when checking `expired`, then it is eligible for 520.
- R10-f: Given delivered order `QB-1009` and grocery item `G-204`, when checking `expired`, then it is eligible for 1650.
- R10-g: Given delivered order `QB-1018` and household item `H-303`, when checking `expired`, then it is refused with amount 0 and no refund is recorded.
- R10-h: Given delivered order `QB-1003` and electronics item `E-401`, when checking `expired`, then it is refused with amount 0 and no refund is recorded.
- R10-i: Given delivered order `QB-1003` and electronics item `E-401`, when checking `not_working`, then it is eligible for 6500.
- R10-j: Given delivered order `QB-1001` and fresh item `F-102`, when checking `not_working`, then it is refused with amount 0 and no refund is recorded.
- R10-k: Given delivered order `QB-1015` and grocery item `G-202`, when checking `not_working`, then it is refused with amount 0 and no refund is recorded.
- R10-l: Given delivered order `QB-1018` and household item `H-303`, when checking `not_working`, then it is refused with amount 0 and no refund is recorded.
- R10-m: Given delivered order `QB-1009` and grocery item `G-204`, when checking `changed_mind`, then it is eligible for 1650.
- R10-n: Given delivered order `QB-1018` and household item `H-303`, when checking `changed_mind`, then it is eligible for 600.
- R10-o: Given delivered order `QB-1001` and fresh item `F-102`, when checking `changed_mind`, then it is refused with amount 0 and no refund is recorded.
- R10-p: Given delivered order `QB-1003` and electronics item `E-401`, when checking `changed_mind`, then it is refused with amount 0 and no refund is recorded.
- R11-a: Given the store date is `2026-12-21` and order `QB-1014` with fresh item `F-103` was delivered on `2026-12-21` (day 0, just below the fresh limit), when checking `damaged`, then it is eligible for 540.
- R11-b: Given the store date is `2026-12-21` and order `QB-1001` with fresh item `F-102` was delivered on `2026-12-20` (day 1, at the fresh limit), when checking `damaged`, then it is eligible for 520.
- R11-c: Given the store date is `2026-12-21` and order `QB-1002` with fresh item `F-104` was delivered on `2026-12-19` (day 2, just above the fresh limit), when checking `damaged`, then it is refused with amount 0 and no refund is recorded.
- R11-d: Given the store date is `2026-12-21` and order `QB-1013` with electronics item `E-402` was delivered on `2026-12-15` (day 6, just below the 7-day limit), when checking `not_working`, then it is eligible for 8900.
- R11-e: Given the store date is `2026-12-21` and order `QB-1003` with electronics item `E-401` was delivered on `2026-12-14` (day 7, at the 7-day limit), when checking `not_working`, then it is eligible for 6500.
- R11-f: Given the store date is `2026-12-21` and order `QB-1004` with household item `H-301` was delivered on `2026-12-13` (day 8, just above the 7-day limit), when checking `damaged`, then it is refused with amount 0 and no refund is recorded.
- R12-a: Given delivered order `QB-1001` has item `F-102` with quantity 2 and price 260, when checking a valid refund for it, then the amount is 520; the order's delivery fee of 150 and total of 3020 are not refunded.
- R12-b: Given delivered order `QB-1001` has item `G-201` with quantity 1 and price 2350, when checking a valid refund for it, then the amount is 2350, not the order total of 3020.
- R13-a: Given item `F-102` in delivered order `QB-1001` has not been refunded, when a valid refund is issued for it with reason `damaged`, then it succeeds as `RF-0001` for 520 and is recorded.
- R13-b: Given item `F-102` in order `QB-1001` was already refunded as `RF-0001`, when a refund is issued again for the same line with reason `wrong_item`, then it is refused, the existing `RF-0001` stays unchanged, no new refund is recorded and the next valid refund would still be `RF-0002`.
- R14-a: Given delivered order `QB-1001` has item `F-102` and the store has no refunds, when a refund is issued for `damaged`, then it succeeds as `RF-0001` for 520 and is recorded.
- R14-b: Given order `QB-1005` is `out_for_delivery`, when a refund is issued directly for `G-202` with reason `damaged` without any earlier check, then it is refused, no refund is recorded and the next valid refund is still `RF-0001`.
- R14-c: Given `RF-0001` exists and order `QB-1004` is 8 days past delivery, when a refund is issued directly for `H-301` with reason `damaged`, then it is refused, no refund is recorded and the next valid refund is still `RF-0002`.
- R14-d: Given `RF-0001` exists for `QB-1001` item `F-102`, when a valid refund is issued for `QB-1001` item `G-201` with reason `damaged`, then it succeeds as `RF-0002` for 2350 and both refunds are recorded.
- R15-a: Given order `QB-1001` exists, when a ticket is created with summary `Customer asked about a refund`, category `refund`, priority `normal` and order `QB-1001`, then it succeeds as `T-0001` and is recorded with those details.
- R15-b: Given no order ID is supplied, when a ticket is created with summary `General question`, category `other` and priority `low`, then it succeeds with no order attached.
- R15-c: Given a summary of 1 character (`A`), when a ticket is created with category `other` and priority `low`, then it succeeds, which is at the minimum summary length.
- R15-d: Given a 199-character summary, when a ticket is created with category `other` and priority `low`, then it succeeds, which is just below the maximum summary length.
- R15-e: Given a 200-character summary, when a ticket is created with category `other` and priority `low`, then it succeeds, which is at the maximum summary length.
- R15-f: Given an empty summary, when a ticket is created with category `other` and priority `low`, then it is refused, no ticket is recorded and the next valid ticket is still `T-0001`.
- R15-g: Given a 201-character summary, when a ticket is created with category `other` and priority `low`, then it is refused, no ticket is recorded and the next valid ticket is still `T-0001`.
- R15-h: Given order `QB-9999` does not exist, when a ticket is created with summary `Refund request`, category `refund`, priority `normal` and order `QB-9999`, then it is refused, no ticket is recorded and the next valid ticket is still `T-0001`.
- R15-i: Given order `QB-1001` exists, when a ticket is created with order ID `qb1001`, then it succeeds and the ticket stores order `QB-1001`.
- R16-a: Given valid ticket details and order `QB-1001`, when a ticket is created with category `order_status` and priority `urgent`, then it succeeds.
- R16-b: Given category `billing`, when a ticket is created with summary `Billing issue` and priority `normal`, then it is refused, no ticket is recorded and the next valid ticket is still `T-0001`.
- R16-c: Given category `Refund` with a capital letter, when a ticket is created with summary `Capital category` and priority `normal`, then it is refused, no ticket is recorded and the next valid ticket is still `T-0001`.
- R16-d: Given priority `critical`, when a ticket is created with summary `Unknown priority`, category `other`, then it is refused, no ticket is recorded and the next valid ticket is still `T-0001`.
- R17-a: Given a new store with no tickets, when the first valid ticket for order `QB-1001` is created, then its number is `T-0001`.
- R17-b: Given `T-0001` already exists for order `QB-1001`, when the next valid ticket for order `QB-1003` is created, then its number is `T-0002`.
- R17-c: Given `T-0001` already exists, when an invalid ticket with an empty summary for order `QB-1001` is attempted, then it is refused and the next valid ticket for order `QB-1001` is still `T-0002`.
- R18-a: Given two new stores, when both are checked, then each has no tickets and no refunds.
- R18-b: Given store A creates ticket `T-0001` and a valid `damaged` refund `RF-0001` for `QB-1001` item `F-102`, when store B is checked, then store B still has no tickets or refunds, and store B's first valid ticket is `T-0001` and its first valid refund is `RF-0001`.

## 5. Edge cases
- A malformed order ID such as `QB-100`, `QB-10001`, `AB-1001` or empty text is not an order ID and returns no order.
- A well-formed but unknown order such as `QB-9999` returns no order.
- Orders that are `placed`, `packed`, `out_for_delivery` or `cancelled` are never refundable, and a refused attempt creates no refund record.
- A refused refund or ticket attempt must not consume the next number.
- A 16-digit card that begins with `03` is hidden as one `[CARD]`, not partly hidden as `[PHONE]`.
- Several personal-data items in one note are all hidden, while order IDs, prices and ordinary words stay unchanged.
- Product search with more than 5 matches returns no more than 5 results; an empty search returns none; out-of-stock products still appear with their stock status shown as not in stock.
- A refund on the same item line with a different reason is still refused.
- A ticket with no order ID is valid; an unknown order ID, invalid category, invalid priority, empty summary or summary over 200 characters is refused without creating a ticket or using a number.
- Two separate stores never share tickets, refunds or numbering.

## 6. Not included
- AI chat, agent tools, logging, guardrails and evaluations (Features 2 and 3).
- Ticket triage and priority rules R19 to R23 (bonus).
- Real payments, SMS or WhatsApp connection.
- Saving tickets and refunds after the program closes.
- Answers from documents with search (RAG).
- Changing the given order, product or policy data.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should ticket categories and priorities accept capital letters, or only the exact lowercase values listed? | Exact lowercase values only. |

## 8. Change log
- v1 (2026-12-18): first version

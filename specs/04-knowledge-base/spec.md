# Spec: Help center knowledge base

- Feature: 04 Help center knowledge base
- Status: Draft

> A spec says WHAT and WHY.

## 1. Goal

QuickBasket customers need accurate answers about delivery, payments, refunds, and other store policies. The customer assistant needs to find relevant passages from the help center and identify where each passage came from.

## 2. User stories

- As a customer, I want relevant help passages with clear sources, so that I can verify what QuickBasket tells me.
- As a customer, I want to know when the help center has no matching answer or is unavailable, so that I can decide what to do next.
- As a support operator, I want to rebuild the help index after an update, so that searches reflect the current pages without duplicate passages.

## 3. Rules

- **K1.** Customer help answers use only the supplied Markdown help pages. Each page has a title and sections.
- **K2.** Split pages at section headings. Split long sections into overlapping chunks of at most 800 characters. Each chunk keeps the original filename, page title, and section heading.
- **K3.** Create an embedding for every chunk using the configured embedding model. Use the same model to embed search questions.
- **K4.** Store chunks and their embeddings in the configured Qdrant collection. Use Qdrant Cloud when a cloud address is configured and local folder storage when the address is blank.
- **K5.** The rebuild command replaces the collection and indexes every current chunk. It reports the page and chunk counts. Rebuilding the same pages again produces the same counts with one stored entry per chunk.
- **K6.** Return up to three chunks in descending score order. Each result includes the chunk text, original filename, source label in the form `Page title › Section heading`, and score.
- **K7.** If the best score is below the configured cutoff, return a “not found” outcome with an empty result list. A score equal to the cutoff qualifies.
- **K8.** When the search cannot reach the help center, return an unsuccessful search with no results and a clear error. The search returns normally.

## 4. Acceptance criteria

- **K1-a.** Given the 20 supplied help pages, including **Delivery times and fees**, which says the fee is Rs 150 and delivery is free when the items total Rs 5,000 or more, when the help collection is rebuilt, then it includes that passage under the page’s **Delivery fee** heading and all indexed passages come from the supplied help pages.
- **K2-a.** Given **Refund time limits** with **Fresh items** and **Electronics** sections, when the page is split, then the fresh-item chunk retains the one-day rule, the electronics chunk retains the seven-day rule, and each carries the page’s original filename and title and its own heading.
- **K2-b.** Given a test copy of **Electric kettle care** with its real **Removing limescale** paragraph repeated under that heading until the section exceeds 800 characters, when the page is split, then multiple chunks cover the full section, each is at most 800 characters, adjacent chunks share a small portion of text, and all retain the copied page’s filename, title, and section heading.
- **K3-a.** Given **Delivery times and fees › Delivery hours**, which says deliveries run from 9:00 AM to 9:00 PM every day, when the help pages are indexed and a customer searches “Do you deliver on Sundays?”, then the configured embedding model embeds every indexed chunk, including that passage, and the same model embeds the question.
- **K4-a.** Given a configured cloud address and a named collection, when **Delivery areas › Areas we deliver to** is indexed, then the chunk that lists Clifton and DHA and its embedding are stored in that named cloud collection.
- **K4-b.** Given a blank cloud address and a configured local folder and collection, when the same **Delivery areas** passage is indexed, then the chunk and its embedding are stored in the named collection in the local folder.
- **K5-a.** Given the 20 supplied pages and a collection that already contains an obsolete copy of **Delivery times and fees › Delivery fee**, when the rebuild command runs twice against the same pages, then each run reports 20 pages and the same chunk count, the obsolete copy is gone, and the collection has exactly one stored entry per current chunk.
- **K6-a.** Given a cutoff of 0.60 and controlled scores of 0.92, 0.84, 0.75, and 0.68 for **Payment methods** sections **Card on delivery**, **Cash on delivery**, **What we do not accept yet**, and **Your card is safe**, respectively, when a customer searches “How can I pay the rider?”, then the first three sections are returned in that order with their actual passage text, the original filename, the source label, and the score. The first result is labeled `Payment methods › Card on delivery`.
- **K7-a.** Given a cutoff of 0.60 and a controlled best score of 0.59 for **Electric kettle care › Removing limescale**, when a customer asks “Do you repair microwaves?”, then the search reports “not found” with no results and no service error.
- **K7-b.** Given a cutoff of 0.60 and a controlled best score of exactly 0.60 for **Electric kettle care › Removing limescale**, when a customer asks “How do I remove limescale from my kettle?”, then the search reports a match and includes that passage.
- **K8-a.** Given **Delivery times and fees › Delivery fee** was indexed and Qdrant is now unavailable, when a customer asks “How much is delivery?”, then the search reports that the help center is unavailable, returns no results, and returns control without raising an exception.

## 5. Edge cases

- If fewer than three matching chunks are available, return only the available chunks.
- An empty collection produces a “not found” outcome with no results and no service error.
- If a rebuild is run after a help page is removed, chunks from the removed page are absent from the rebuilt collection.

## 6. Not included

- Composing customer replies, creating tickets, and presenting search results in the web chat.
- Uploading or editing help pages through the website.
- Changing the Phase 1 staff copilot’s policy source.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| Which content can supply customer help answers? | Only the supplied help pages. The Phase 1 staff copilot keeps its existing policy source. |
| Does a best score equal to the cutoff qualify? | Yes. The brief rejects results only when the best score is below the cutoff. |
| How is a failed lookup reported? | A weak or absent match produces “not found.” An unavailable help center produces a clear error. |

## 8. Change log

- v1 (2026-12-22) — First version.

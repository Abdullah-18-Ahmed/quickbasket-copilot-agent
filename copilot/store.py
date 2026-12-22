from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii


def normalize_order_id(text: str) -> str | None:
    if not isinstance(text, str):
        return None
    match = re.fullmatch(r"#?\s*QB[-\s]?(\d{4})", text.strip(), re.IGNORECASE)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def _mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return f"{digits[:4]}-*****{digits[-2:]}"


def _normalize_reason(reason: str) -> str:
    return re.sub(r"[\s-]+", "_", reason.strip().lower())


class Store:
    def __init__(self, data_dir: str = "data", today: str | None = None) -> None:
        data_path = Path(data_dir)
        orders = json.loads((data_path / "orders.json").read_text(encoding="utf-8"))
        products = json.loads((data_path / "products.json").read_text(encoding="utf-8"))
        self._orders: dict[str, dict[str, Any]] = {
            order["order_id"]: order for order in orders
        }
        self._products: list[dict[str, Any]] = list(products)
        self._products_by_sku: dict[str, dict[str, Any]] = {
            product["sku"]: product for product in self._products
        }
        self._today: str = today if today is not None else store_today()
        self._refunds: list[dict[str, Any]] = []
        self._refund_lock = Lock()
        self._tickets: list[dict[str, Any]] = []
        self._ticket_lock = Lock()

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        normalized = normalize_order_id(order_id)
        if normalized is None:
            return None
        order = self._orders.get(normalized)
        if order is None:
            return None
        items: list[dict[str, Any]] = []
        for line in order["items"]:
            product = self._products_by_sku.get(line["sku"], {})
            items.append(
                {
                    "sku": line["sku"],
                    "name": product.get("name", ""),
                    "category": product.get("category", ""),
                    "qty": line["qty"],
                    "price": line["price"],
                    "line_total": line["qty"] * line["price"],
                }
            )
        return {
            "order_id": order["order_id"],
            "customer_name": order["customer_name"],
            "phone": _mask_phone(order["phone"]),
            "area": order["area"],
            "note": mask_pii(order["note"]),
            "status": order["status"],
            "placed_on": order["placed_on"],
            "delivered_on": order["delivered_on"],
            "items": items,
            "delivery_fee": order["delivery_fee"],
            "total": order["total"],
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        if not isinstance(query, str):
            return []
        needle = query.strip().lower()
        if not needle:
            return []
        results: list[dict[str, Any]] = []
        for product in self._products:
            if (
                needle in product["name"].lower()
                or needle in product["sku"].lower()
            ):
                results.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
                if len(results) == 5:
                    break
        return results

    def check_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        order = self.get_order(order_id)
        if order is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": "Order not found.",
            }
        if order["status"] != "delivered":
            return {
                "eligible": False,
                "amount": 0,
                "message": "Only delivered orders can receive a refund.",
            }
        if not isinstance(sku, str):
            return {
                "eligible": False,
                "amount": 0,
                "message": "Item is not in this order.",
            }
        item = next(
            (
                line
                for line in order["items"]
                if line["sku"].lower() == sku.lower()
            ),
            None,
        )
        if item is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": "Item is not in this order.",
            }
        if not isinstance(reason, str):
            return {
                "eligible": False,
                "amount": 0,
                "message": "This refund reason is not allowed.",
            }
        normalized_reason = _normalize_reason(reason)
        allowed_reasons = (
            "damaged",
            "wrong_item",
            "missing",
            "expired",
            "not_working",
            "changed_mind",
        )
        if normalized_reason not in allowed_reasons:
            return {
                "eligible": False,
                "amount": 0,
                "message": "This refund reason is not allowed.",
            }
        allowed_by_category = {
            "fresh": {"damaged", "wrong_item", "missing", "expired"},
            "grocery": {
                "damaged",
                "wrong_item",
                "missing",
                "expired",
                "changed_mind",
            },
            "household": {
                "damaged",
                "wrong_item",
                "missing",
                "changed_mind",
            },
            "electronics": {
                "damaged",
                "wrong_item",
                "missing",
                "not_working",
            },
        }
        if normalized_reason not in allowed_by_category.get(
            item["category"], set()
        ):
            return {
                "eligible": False,
                "amount": 0,
                "message": "This refund reason is not allowed for this item category.",
            }
        delivered_on = order["delivered_on"]
        if not isinstance(delivered_on, str):
            return {
                "eligible": False,
                "amount": 0,
                "message": "Delivery date is not available.",
            }
        try:
            today = date.fromisoformat(self._today)
            delivered = date.fromisoformat(delivered_on)
        except ValueError:
            return {
                "eligible": False,
                "amount": 0,
                "message": "Delivery date is not available.",
            }
        max_days = 1 if item["category"] == "fresh" else 7
        if (today - delivered).days > max_days:
            return {
                "eligible": False,
                "amount": 0,
                "message": "This item is past the refund time limit.",
            }
        if any(
            refund["order_id"] == order["order_id"]
            and refund["sku"].lower() == item["sku"].lower()
            for refund in self._refunds
        ):
            return {
                "eligible": False,
                "amount": 0,
                "message": "This item line has already been refunded.",
            }
        return {
            "eligible": True,
            "amount": item["qty"] * item["price"],
            "message": "Refund is eligible.",
        }

    def issue_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        with self._refund_lock:
            return self._issue_refund(order_id, sku, reason)

    def _issue_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        check = self.check_refund(order_id, sku, reason)
        if not check["eligible"]:
            return {"ok": False, "error": check["message"]}
        order = self.get_order(order_id)
        if order is None:
            return {"ok": False, "error": "Order not found."}
        item = next(
            (
                line
                for line in order["items"]
                if line["sku"].lower() == sku.lower()
            ),
            None,
        )
        if item is None:
            return {"ok": False, "error": "Item is not in this order."}
        refund_id = f"RF-{len(self._refunds) + 1:04d}"
        self._refunds.append(
            {
                "refund_id": refund_id,
                "order_id": order["order_id"],
                "sku": item["sku"],
                "reason": _normalize_reason(reason),
                "amount": check["amount"],
            }
        )
        return {"ok": True, "refund_id": refund_id, "amount": check["amount"]}

    def list_refunds(self) -> list[dict[str, Any]]:
        return [dict(refund) for refund in self._refunds]

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(summary, str) or not 1 <= len(summary) <= 200:
            return {
                "ok": False,
                "error": "Summary must be between 1 and 200 characters.",
            }
        allowed_categories = (
            "order_status",
            "refund",
            "delivery_problem",
            "product_question",
            "complaint",
            "other",
        )
        if not isinstance(category, str) or category not in allowed_categories:
            return {"ok": False, "error": "Unknown ticket category."}
        allowed_priorities = ("low", "normal", "high", "urgent")
        if not isinstance(priority, str) or priority not in allowed_priorities:
            return {"ok": False, "error": "Unknown ticket priority."}
        normalized_order_id: str | None = None
        if order_id is not None:
            normalized_order_id = normalize_order_id(order_id)
            if (
                normalized_order_id is None
                or normalized_order_id not in self._orders
            ):
                return {"ok": False, "error": "Order not found."}
        with self._ticket_lock:
            ticket_id = f"T-{len(self._tickets) + 1:04d}"
            self._tickets.append(
                {
                    "ticket_id": ticket_id,
                    "summary": summary,
                    "category": category,
                    "priority": priority,
                    "order_id": normalized_order_id,
                }
            )
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        with self._ticket_lock:
            return [dict(ticket) for ticket in self._tickets]

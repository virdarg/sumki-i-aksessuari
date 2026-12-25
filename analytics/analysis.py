"""Calculations for the independent analytics database."""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Any

from database import ANALYTICS_DB, connect

START = "2026-01-01"
END = "2026-04-01"


def _quantile_linear(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def _pearson(pairs: list[tuple[float, float]]) -> float | None:
    if len(pairs) < 2:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    sum_x = sum((x - mean_x) ** 2 for x in xs)
    sum_y = sum((y - mean_y) ** 2 for y in ys)
    if sum_x == 0 or sum_y == 0:
        return None
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    return covariance / math.sqrt(sum_x * sum_y)


class Analytics:
    def __init__(self, db_path: str | Path = ANALYTICS_DB) -> None:
        self.db_path = Path(db_path)

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        if not self.db_path.exists():
            return []
        with connect(self.db_path) as conn:
            try:
                return conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                return []

    def has_data(self) -> bool:
        rows = self._rows("SELECT COUNT(*) AS n FROM sessions")
        return bool(rows and rows[0]["n"])

    def summary(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for table in ("sessions", "orders", "order_items", "models"):
            rows = self._rows(f"SELECT COUNT(*) AS n FROM {table}")
            result[table] = int(rows[0]["n"]) if rows else 0
        return result

    def conversion_by_device(self) -> list[dict[str, Any]]:
        visitors = self._rows("""
            SELECT device_type,COUNT(DISTINCT user_id) AS visitors
            FROM sessions WHERE session_start>=? AND session_start<?
            GROUP BY device_type ORDER BY device_type
        """, (START, END))
        buyers = self._rows("""
            SELECT s.device_type,COUNT(DISTINCT o.user_id) AS buyers
            FROM orders o JOIN sessions s ON s.session_id=o.session_id
            WHERE o.status='completed' AND o.order_date>=? AND o.order_date<?
            GROUP BY s.device_type
        """, (START, END))
        buyer_map = {r["device_type"]: int(r["buyers"]) for r in buyers}
        result = []
        for row in visitors:
            count = int(row["visitors"])
            purchased = buyer_map.get(row["device_type"], 0)
            result.append({"device_type": row["device_type"], "visitors": count,
                           "buyers": purchased,
                           "conversion_percent": (purchased / count * 100) if count else 0.0})
        return result

    def time_to_first_purchase(self) -> dict[str, Any]:
        rows = self._rows("""
            WITH first_sessions AS (
                SELECT user_id,MIN(session_start) AS first_session
                FROM sessions WHERE session_start>=? AND session_start<? GROUP BY user_id
            ), first_purchases AS (
                SELECT user_id,MIN(order_date) AS first_purchase
                FROM orders WHERE status='completed' AND order_date>=? AND order_date<? GROUP BY user_id
            )
            SELECT fs.user_id,fs.first_session,fp.first_purchase
            FROM first_sessions fs LEFT JOIN first_purchases fp ON fp.user_id=fs.user_id
        """, (START, END, START, END))
        deltas_hours: list[float] = []
        bought_within = 0
        for row in rows:
            if not row["first_purchase"]:
                continue
            try:
                from datetime import datetime
                start = datetime.fromisoformat(row["first_session"])
                purchase = datetime.fromisoformat(row["first_purchase"])
                hours = (purchase - start).total_seconds() / 3600
            except (TypeError, ValueError):
                continue
            if 0 <= hours <= 168:
                bought_within += 1
                deltas_hours.append(hours)
        total = len(rows)
        return {
            "visitors": total,
            "buyers_within_7_days": bought_within,
            "conversion_within_7_days_percent": bought_within / total * 100 if total else 0.0,
            "average_hours_within_7_days": sum(deltas_hours) / len(deltas_hours) if deltas_hours else None,
        }

    def february_retention_by_source(self) -> list[dict[str, Any]]:
        rows = self._rows("""
            WITH first_sessions AS (
                SELECT s.user_id,s.traffic_source,s.session_start,
                       ROW_NUMBER() OVER(PARTITION BY s.user_id ORDER BY s.session_start,s.session_id) AS rn
                FROM sessions s
            ), january_cohort AS (
                SELECT user_id,traffic_source FROM first_sessions
                WHERE rn=1 AND session_start>=? AND session_start<?
            ), february_visitors AS (
                SELECT DISTINCT user_id FROM sessions
                WHERE session_start>=? AND session_start<?
            )
            SELECT jc.traffic_source,COUNT(*) AS cohort_size,
                   SUM(CASE WHEN fv.user_id IS NOT NULL THEN 1 ELSE 0 END) AS retained
            FROM january_cohort jc LEFT JOIN february_visitors fv ON fv.user_id=jc.user_id
            GROUP BY jc.traffic_source ORDER BY jc.traffic_source
        """, (START, "2026-02-01", "2026-02-01", "2026-03-01"))
        return [{"traffic_source": r["traffic_source"], "cohort_size": int(r["cohort_size"]),
                 "retained": int(r["retained"]),
                 "retention_percent": int(r["retained"]) / int(r["cohort_size"]) * 100 if r["cohort_size"] else 0.0}
                for r in rows]

    def order_value_outliers(self) -> dict[str, Any]:
        rows = self._rows("""
            SELECT o.order_id,o.discount_percent,
                   SUM(oi.quantity*oi.unit_price*(1.0-o.discount_percent/100.0)) AS order_total
            FROM orders o JOIN order_items oi ON oi.order_id=o.order_id
            WHERE o.status='completed' AND o.order_date>=? AND o.order_date<?
            GROUP BY o.order_id ORDER BY o.order_id
        """, (START, END))
        values = [float(r["order_total"]) for r in rows]
        q1 = _quantile_linear(values, 0.25)
        q3 = _quantile_linear(values, 0.75)
        if q1 is None or q3 is None:
            return {"orders": values, "q1": None, "q3": None, "iqr": None,
                    "lower_fence": None, "upper_fence": None, "outliers": []}
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        outliers = [v for v in values if v < lower or v > upper]
        return {"orders": values, "q1": q1, "q3": q3, "iqr": iqr,
                "lower_fence": lower, "upper_fence": upper, "outliers": outliers}

    def discount_quantity_correlation(self) -> dict[str, Any]:
        rows = self._rows("""
            SELECT o.discount_percent,oi.quantity
            FROM orders o JOIN order_items oi ON oi.order_id=o.order_id
            WHERE o.status='completed' AND o.order_date>=? AND o.order_date<?
        """, (START, END))
        pairs = [(float(r["discount_percent"]), float(r["quantity"])) for r in rows]
        return {"pairs": len(pairs), "correlation": _pearson(pairs)}

    def category_quantities(self) -> list[dict[str, Any]]:
        rows = self._rows("""
            SELECT m.category,SUM(oi.quantity) AS quantity
            FROM orders o JOIN order_items oi ON oi.order_id=o.order_id
            JOIN models m ON m.model_id=oi.model_id
            WHERE o.status='completed' AND o.order_date>=? AND o.order_date<?
            GROUP BY m.category ORDER BY quantity DESC,m.category
        """, (START, END))
        return [{"category": r["category"], "quantity": int(r["quantity"])} for r in rows]

    def all_metrics(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            "conversion": self.conversion_by_device(),
            "first_purchase": self.time_to_first_purchase(),
            "retention": self.february_retention_by_source(),
            "outliers": self.order_value_outliers(),
            "correlation": self.discount_quantity_correlation(),
            "categories": self.category_quantities(),
        }

"""Business logic for the educational shop application."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from database import ANALYTICS_DB, SHOP_DB, connect, initialize_databases


class ShopService:
    """Use-case layer. The UI calls these methods instead of executing SQL."""

    def __init__(self, shop_path: str | Path = SHOP_DB,
                 analytics_path: str | Path = ANALYTICS_DB) -> None:
        self.shop_path = Path(shop_path)
        self.analytics_path = Path(analytics_path)
        self.current_user: dict[str, Any] | None = None
        self.shop_path.parent.mkdir(parents=True, exist_ok=True)
        initialize_databases(self.shop_path, self.analytics_path)

    @staticmethod
    def _dict(row: Any) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    @property
    def role(self) -> str:
        return self.current_user["role"] if self.current_user else "guest"

    def authenticate(self, login: str) -> dict[str, Any] | None:
        login = login.strip()
        if not login:
            return None
        with connect(self.shop_path) as conn:
            row = conn.execute(
                "SELECT user_id,login,last_name,first_name,middle_name,role FROM users WHERE login=? COLLATE NOCASE",
                (login,),
            ).fetchone()
        self.current_user = self._dict(row)
        return self.current_user

    def continue_as_guest(self) -> None:
        self.current_user = None

    def logout(self) -> None:
        self.current_user = None

    def get_categories(self) -> list[str]:
        with connect(self.shop_path) as conn:
            return [r[0] for r in conn.execute("SELECT name FROM categories ORDER BY name")]

    def get_catalog(self, search: str = "", category: str = "Все категории",
                    sort: str = "asc") -> list[dict[str, Any]]:
        direction = "DESC" if sort.lower() in {"desc", "убыванию", "по убыванию"} else "ASC"
        clauses: list[str] = []
        params: list[Any] = []
        if search.strip():
            clauses.append("m.name LIKE ?")
            params.append(f"%{search.strip()}%")
        if category and category != "Все категории":
            clauses.append("c.name = ?")
            params.append(category)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with connect(self.shop_path) as conn:
            rows = conn.execute(f"""
                SELECT m.model_id,m.name,m.production,m.category_id,c.name AS category,
                       m.subcategory,m.image,m.description,m.composition,m.base_price,
                       COALESCE(SUM(s.available_qty),0) AS total_stock
                FROM models m JOIN categories c ON c.category_id=m.category_id
                LEFT JOIN stock_items s ON s.model_id=m.model_id
                {where}
                GROUP BY m.model_id
                ORDER BY m.base_price {direction}, m.name
            """, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["variants"] = [dict(v) for v in conn.execute("""
                    SELECT s.stock_item_id,v.name AS variant,s.available_qty,s.variant_price
                    FROM stock_items s JOIN variants v ON v.variant_id=s.variant_id
                    WHERE s.model_id=? ORDER BY v.name
                """, (item["model_id"],)).fetchall()]
                result.append(item)
            return result

    def get_stock_item_details(self, stock_item_ids: list[int]) -> dict[int, dict[str, Any]]:
        """Fetch live stock and prices for cart display; checkout validates again transactionally."""
        ids = sorted({int(value) for value in stock_item_ids})
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with connect(self.shop_path) as conn:
            rows = conn.execute(f"""
                SELECT s.stock_item_id,s.available_qty,s.variant_price,
                       m.name AS product_name,m.production,v.name AS variant
                FROM stock_items s JOIN models m ON m.model_id=s.model_id
                JOIN variants v ON v.variant_id=s.variant_id
                WHERE s.stock_item_id IN ({placeholders})
            """, ids).fetchall()
        return {int(row["stock_item_id"]): dict(row) for row in rows}

    def get_customers(self) -> list[dict[str, Any]]:
        with connect(self.shop_path) as conn:
            return [dict(row) for row in conn.execute("""
                SELECT user_id,login,last_name,first_name,middle_name,
                       TRIM(last_name || ' ' || first_name || ' ' || middle_name) AS full_name
                FROM users WHERE role='user' ORDER BY last_name,first_name,middle_name
            """)]

    def place_order(self, cart: dict[int, int], customer_id: int | None = None) -> tuple[int, int]:
        if not self.current_user or self.role == "guest":
            raise PermissionError("Для оформления заказа необходимо войти в учётную запись.")
        if not cart:
            raise ValueError("Корзина пуста.")
        normalized: dict[int, int] = {}
        for stock_id, quantity in cart.items():
            try:
                sid = int(stock_id)
                qty = int(quantity)
            except (TypeError, ValueError):
                raise ValueError("Количество должно быть положительным целым числом.")
            if qty <= 0:
                raise ValueError("Количество должно быть положительным целым числом.")
            try:
                if float(quantity) != qty:
                    raise ValueError("Количество должно быть положительным целым числом.")
            except (TypeError, ValueError):
                raise ValueError("Количество должно быть положительным целым числом.")
            normalized[sid] = normalized.get(sid, 0) + qty

        if self.role == "user":
            target_customer_id = int(self.current_user["user_id"])
            if customer_id is not None and int(customer_id) != target_customer_id:
                raise PermissionError("Пользователь может оформить заказ только на себя.")
        elif self.role in {"manager", "admin"}:
            if customer_id is None:
                raise ValueError("Выбери клиента, на которого оформляется заказ.")
            target_customer_id = int(customer_id)
        else:
            raise PermissionError("Недостаточно прав для оформления заказа.")

        with connect(self.shop_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            customer = conn.execute("SELECT role FROM users WHERE user_id=?", (target_customer_id,)).fetchone()
            if not customer or customer["role"] != "user":
                raise ValueError("Выбранный клиент не найден.")
            max_in_orders = int(conn.execute("SELECT COALESCE(MAX(order_number),0) FROM orders").fetchone()[0])
            last_saved = conn.execute("SELECT value FROM app_meta WHERE key='last_order_number'").fetchone()
            last_number = int(last_saved[0]) if last_saved else max_in_orders
            order_number = max(max_in_orders, last_number) + 1
            conn.execute("INSERT INTO app_meta(key,value) VALUES('last_order_number',?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(order_number),))
            order_date = date.today().isoformat()
            cursor = conn.execute(
                "INSERT INTO orders(order_number,order_date,customer_id) VALUES(?,?,?)",
                (order_number, order_date, target_customer_id),
            )
            order_id = int(cursor.lastrowid)
            for stock_id, quantity in normalized.items():
                stock = conn.execute("""
                    SELECT available_qty,variant_price FROM stock_items WHERE stock_item_id=?
                """, (stock_id,)).fetchone()
                if not stock:
                    raise ValueError(f"Товарная позиция {stock_id} не найдена.")
                if stock["available_qty"] < quantity:
                    raise ValueError(f"Недостаточно остатка. Доступно: {stock['available_qty']} шт., запрошено: {quantity} шт.")
                updated = conn.execute("""
                    UPDATE stock_items SET available_qty=available_qty-?
                    WHERE stock_item_id=? AND available_qty>=?
                """, (quantity, stock_id, quantity)).rowcount
                if updated != 1:
                    raise ValueError("Остаток изменился. Обнови каталог и повтори оформление.")
                conn.execute("""
                    INSERT INTO order_items(order_id,stock_item_id,quantity,unit_price)
                    VALUES(?,?,?,?)
                    ON CONFLICT(order_id,stock_item_id) DO UPDATE SET
                    quantity=order_items.quantity+excluded.quantity,
                    unit_price=excluded.unit_price
                """, (order_id, stock_id, quantity, float(stock["variant_price"])))
            return order_id, order_number

    def list_orders(self) -> list[dict[str, Any]]:
        if self.role not in {"manager", "admin"}:
            raise PermissionError("Просмотр общего списка заказов доступен менеджеру и администратору.")
        with connect(self.shop_path) as conn:
            return [dict(row) for row in conn.execute("""
                SELECT o.order_id,o.order_number,o.order_date,u.user_id,
                       TRIM(u.last_name || ' ' || u.first_name || ' ' || u.middle_name) AS customer_name,
                       COALESCE(SUM(oi.quantity*oi.unit_price),0) AS total,
                       COUNT(oi.order_item_id) AS line_count
                FROM orders o JOIN users u ON u.user_id=o.customer_id
                LEFT JOIN order_items oi ON oi.order_id=o.order_id
                GROUP BY o.order_id ORDER BY o.order_number DESC
            """)]

    def get_order_details(self, order_id: int) -> dict[str, Any]:
        if self.role not in {"manager", "admin"}:
            raise PermissionError("Просмотр состава заказов доступен менеджеру и администратору.")
        with connect(self.shop_path) as conn:
            header = conn.execute("""
                SELECT o.order_id,o.order_number,o.order_date,
                       TRIM(u.last_name || ' ' || u.first_name || ' ' || u.middle_name) AS customer_name
                FROM orders o JOIN users u ON u.user_id=o.customer_id WHERE o.order_id=?
            """, (int(order_id),)).fetchone()
            if not header:
                raise ValueError("Заказ не найден.")
            lines = [dict(row) for row in conn.execute("""
                SELECT oi.order_item_id,oi.stock_item_id,oi.quantity,oi.unit_price,
                       m.name AS product_name,m.production,v.name AS variant,
                       oi.quantity*oi.unit_price AS line_total
                FROM order_items oi JOIN stock_items s ON s.stock_item_id=oi.stock_item_id
                JOIN models m ON m.model_id=s.model_id JOIN variants v ON v.variant_id=s.variant_id
                WHERE oi.order_id=? ORDER BY oi.order_item_id
            """, (int(order_id),)).fetchall()]
            return {"header": dict(header), "items": lines,
                    "total": sum(line["line_total"] for line in lines)}

    def delete_order(self, order_id: int) -> None:
        if self.role not in {"manager", "admin"}:
            raise PermissionError("Удалять заказы могут только менеджер и администратор.")
        with connect(self.shop_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT 1 FROM orders WHERE order_id=?", (int(order_id),)).fetchone()
            if not exists:
                raise ValueError("Заказ уже удалён или не существует.")
            for line in conn.execute("SELECT stock_item_id,quantity FROM order_items WHERE order_id=?", (int(order_id),)):
                conn.execute("UPDATE stock_items SET available_qty=available_qty+? WHERE stock_item_id=?",
                             (line["quantity"], line["stock_item_id"]))
            conn.execute("DELETE FROM orders WHERE order_id=?", (int(order_id),))

    def update_order_date(self, order_id: int, new_date: str) -> None:
        if self.role != "admin":
            raise PermissionError("Изменять дату заказа может только администратор.")
        try:
            parsed = datetime.strptime(new_date.strip(), "%d.%m.%Y").date()
        except ValueError:
            try:
                parsed = date.fromisoformat(new_date.strip())
            except ValueError:
                raise ValueError("Укажи дату в формате ДД.ММ.ГГГГ.")
        with connect(self.shop_path) as conn:
            changed = conn.execute("UPDATE orders SET order_date=? WHERE order_id=?",
                                   (parsed.isoformat(), int(order_id))).rowcount
            if not changed:
                raise ValueError("Заказ не найден.")

    def delete_order_item(self, order_item_id: int) -> int:
        """Delete one line and return its quantity to stock. Refuses last line."""
        if self.role != "admin":
            raise PermissionError("Удалять отдельные строки заказа может только администратор.")
        with connect(self.shop_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            line = conn.execute("SELECT order_id,stock_item_id,quantity FROM order_items WHERE order_item_id=?",
                                (int(order_item_id),)).fetchone()
            if not line:
                raise ValueError("Строка заказа не найдена.")
            count = conn.execute("SELECT COUNT(*) FROM order_items WHERE order_id=?", (line["order_id"],)).fetchone()[0]
            if count <= 1:
                raise ValueError("Это последняя строка заказа. Подтверди удаление всего заказа.")
            conn.execute("UPDATE stock_items SET available_qty=available_qty+? WHERE stock_item_id=?",
                         (line["quantity"], line["stock_item_id"]))
            conn.execute("DELETE FROM order_items WHERE order_item_id=?", (int(order_item_id),))
            return int(line["order_id"])

    def delete_order_if_last_line(self, order_item_id: int) -> None:
        """Admin-only helper used after the UI confirms deleting the last line/order."""
        if self.role != "admin":
            raise PermissionError("Недостаточно прав.")
        with connect(self.shop_path) as conn:
            line = conn.execute("SELECT order_id FROM order_items WHERE order_item_id=?", (int(order_item_id),)).fetchone()
        if not line:
            raise ValueError("Строка заказа не найдена.")
        self.delete_order(int(line["order_id"]))


def main() -> None:
    from ui import run_app
    service = ShopService()
    run_app(service)


if __name__ == "__main__":
    main()

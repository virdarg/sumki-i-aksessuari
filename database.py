"""SQLite schema and DB Browser import/migration helpers for SumkiAccessories."""
from __future__ import annotations

import argparse
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SHOP_DB = DATA_DIR / "shop.db"
ANALYTICS_DB = DATA_DIR / "analytics.db"

SHOP_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS variants (
    variant_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS models (
    model_id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(category_id),
    subcategory TEXT NOT NULL DEFAULT '',
    production TEXT NOT NULL,
    name TEXT NOT NULL,
    image TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    composition TEXT NOT NULL DEFAULT '',
    base_price REAL NOT NULL DEFAULT 0 CHECK(base_price >= 0),
    UNIQUE(name, production)
);
CREATE TABLE IF NOT EXISTS stock_items (
    stock_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id INTEGER NOT NULL REFERENCES models(model_id),
    variant_id INTEGER NOT NULL REFERENCES variants(variant_id),
    available_qty INTEGER NOT NULL DEFAULT 0 CHECK(available_qty >= 0),
    variant_price REAL NOT NULL CHECK(variant_price >= 0),
    UNIQUE(model_id, variant_id)
);
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL UNIQUE COLLATE NOCASE,
    last_name TEXT NOT NULL,
    first_name TEXT NOT NULL,
    middle_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK(role IN ('user', 'manager', 'admin'))
);
CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number INTEGER NOT NULL UNIQUE,
    order_date TEXT NOT NULL,
    customer_id INTEGER NOT NULL REFERENCES users(user_id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS order_items (
    order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
    stock_item_id INTEGER NOT NULL REFERENCES stock_items(stock_item_id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    UNIQUE(order_id, stock_item_id)
);
CREATE INDEX IF NOT EXISTS idx_models_category ON models(category_id);
CREATE INDEX IF NOT EXISTS idx_models_price ON models(base_price);
CREATE INDEX IF NOT EXISTS idx_stock_model ON stock_items(model_id);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);
"""

ANALYTICS_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    session_start TEXT NOT NULL,
    device_type TEXT NOT NULL,
    traffic_source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS models (
    model_id INTEGER PRIMARY KEY,
    model_name TEXT NOT NULL,
    category TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    session_id INTEGER NOT NULL REFERENCES sessions(session_id),
    order_date TEXT NOT NULL,
    status TEXT NOT NULL,
    discount_percent INTEGER NOT NULL DEFAULT 0 CHECK(discount_percent BETWEEN 0 AND 100)
);
CREATE TABLE IF NOT EXISTS order_items (
    order_item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
    model_id INTEGER NOT NULL REFERENCES models(model_id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price REAL NOT NULL CHECK(unit_price >= 0)
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_start ON sessions(session_start);
CREATE INDEX IF NOT EXISTS idx_analytics_orders_date ON orders(order_date);
CREATE INDEX IF NOT EXISTS idx_analytics_items_order ON order_items(order_id);
"""


@contextmanager
def connect(path: str | Path) -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, and always close."""
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_databases(shop_path: str | Path = SHOP_DB,
                          analytics_path: str | Path = ANALYTICS_DB) -> None:
    for path, schema in ((Path(shop_path), SHOP_SCHEMA), (Path(analytics_path), ANALYTICS_SCHEMA)):
        path.parent.mkdir(parents=True, exist_ok=True)
        with connect(path) as conn:
            conn.executescript(schema)


def _norm(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\ufeff", "").replace("ё", "е").replace("Ё", "Е").strip().lower()
    return re.sub(r"[^a-zа-я0-9]", "", text)


def _row_value(row: dict[str, Any], *aliases: str, default: Any = "") -> Any:
    normalized = {_norm(k): v for k, v in row.items()}
    for alias in aliases:
        key = _norm(alias)
        if key in normalized:
            value = normalized[key]
            if value is not None and str(value).strip() != "":
                return value
    return default


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _table_rows(conn: sqlite3.Connection, name: str) -> list[dict[str, Any]]:
    if not _table_exists(conn, name):
        raise ValueError(f"Не найдена таблица {name}. Импортируй соответствующий CSV через DB Browser.")
    return [dict(row) for row in conn.execute(f'SELECT * FROM "{name}"')]


def _row_preview(row: dict[str, Any], limit: int = 12) -> str:
    pairs = list(row.items())[:limit]
    rendered = "; ".join(f"{key}={value!r}" for key, value in pairs)
    if len(row) > limit:
        rendered += "; …"
    return rendered


def inspect_raw_tables(db_path: str | Path, table_names: tuple[str, ...]) -> str:
    """Show exact staging-table columns and sample rows to diagnose CSV imports."""
    lines: list[str] = [f"База: {db_path}"]
    with connect(db_path) as conn:
        for table in table_names:
            if not _table_exists(conn, table):
                lines.append(f"\n{table}: таблица не найдена")
                continue
            columns = [row["name"] for row in conn.execute(f'PRAGMA table_info("{table}")')]
            count = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            lines.append(f"\n{table}: строк={count}")
            lines.append("Столбцы: " + ", ".join(columns))
            for index, row in enumerate(conn.execute(f'SELECT * FROM "{table}" LIMIT 2'), start=1):
                lines.append(f"Пример {index}: {_row_preview(dict(row))}")
    return "\n".join(lines)


def _stock_quantity(row: dict[str, Any], row_number: int) -> int:
    aliases = (
        "available_qty", "available_quantity", "quantity_available",
        "qty_available", "available_stock", "available_count",
        "quantity_in_stock", "stock_qty", "stock_quantity",
        "available", "qty", "stock", "quantity",
        # Exact header used in the supplied Stock_Items_import file.
        "количество доступное для заказа", "количество доступно для заказа",
        "доступное количество", "доступное количество шт",
        "доступное количество товара", "количество доступных единиц",
        "количество единиц", "количество доступного остатка",
        "количество в наличии", "в наличии", "количество на складе",
        "доступный остаток", "остаток товара", "остаток на складе",
        "остаток шт", "остаток", "доступно", "количество товара", "количество",
    )
    value = _row_value(row, *aliases, default=None)
    if value is None:
        columns = ", ".join(str(key) for key in row.keys())
        raise ValueError(
            f"Не удалось найти заполненное поле остатка в raw_stock_items, строка {row_number}.\n"
            f"Найдены столбцы: {columns}.\n"
            f"Пример строки: {_row_preview(row)}\n"
            "Проверь заголовок колонки с количеством в DB Browser. Если пришлёшь этот вывод, "
            "я добавлю точное название поля в мигратор."
        )
    return int(_number(value, f"доступное количество (строка {row_number})", integer=True))


def _number(value: Any, field: str, *, integer: bool = False, allow_empty: bool = False) -> int | float:
    if value is None or str(value).strip() == "":
        if allow_empty:
            return 0
        raise ValueError(f"Пустое значение в поле «{field}».")
    try:
        result = float(str(value).strip().replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"Некорректное число в поле «{field}»: {value!r}.")
    if integer:
        if not result.is_integer():
            raise ValueError(f"Поле «{field}» должно быть целым числом: {value!r}.")
        return int(result)
    return result


def _date_text(value: Any) -> str:
    if value is None or str(value).strip() == "":
        raise ValueError("В заказе не указана дата.")
    raw = str(value).strip()
    # Excel serial date (the common DB Browser text import representation).
    try:
        serial = float(raw.replace(",", "."))
        if 20000 <= serial <= 80000:
            return (datetime(1899, 12, 30) + timedelta(days=serial)).date().isoformat()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        raise ValueError(f"Не удалось распознать дату заказа: {raw!r}.")


def _role(value: Any) -> str:
    role = _norm(value)
    if role in {"admin", "administrator", "администратор"}:
        return "admin"
    if role in {"manager", "менеджер"}:
        return "manager"
    if role in {
        "user", "client", "customer", "пользователь", "клиент",
        "авторизованныйпользователь", "авторизованныйклиент",
    }:
        return "user"
    raise ValueError(
        f"Неизвестная роль пользователя: {value!r}. Допустимые роли: "
        "Администратор, Менеджер, Авторизованный пользователь."
    )


def _full_name(row: dict[str, Any]) -> str:
    return " ".join(str(_row_value(row, *aliases, default="")).strip() for aliases in (
        ("last_name", "surname", "фамилия"),
        ("first_name", "имя"),
        ("middle_name", "patronymic", "отчество"),
    ) if str(_row_value(row, *aliases, default="")).strip())


def migrate_shop(shop_path: str | Path = SHOP_DB) -> dict[str, int]:
    """Move DB Browser staging tables raw_* into normalized shop tables.

    This procedure deliberately does not deduct stock for imported orders: source
    stock balances already include the imported orders.
    """
    with connect(shop_path) as conn:
        required = ("raw_products", "raw_stock_items", "raw_users", "raw_orders")
        missing = [table for table in required if not _table_exists(conn, table)]
        if missing:
            raise ValueError("Не найдены таблицы импорта: " + ", ".join(missing) + ". Проверь названия raw_* в DB Browser.")
        already_imported = conn.execute("SELECT value FROM app_meta WHERE key='shop_import_completed'").fetchone()
        if already_imported:
            raise ValueError("Оперативные исходные данные уже перенесены. Повторный импорт может сбросить актуальные остатки. Для полного переимпорта сделай резервную копию и создай чистую shop.db.")
        products = _table_rows(conn, "raw_products")
        stocks = _table_rows(conn, "raw_stock_items")
        users = _table_rows(conn, "raw_users")
        order_rows = _table_rows(conn, "raw_orders")
        variants = _table_rows(conn, "raw_variants") if _table_exists(conn, "raw_variants") else []

        # All data conversion happens before the transaction commits. Any invalid
        # reference aborts the whole migration without a partially imported shop.
        category_ids: dict[str, int] = {}
        model_ids: dict[tuple[str, str], int] = {}
        variant_ids: dict[str, int] = {}
        user_ids: dict[str, int] = {}
        counts = {"models": 0, "stock_items": 0, "users": 0, "orders": 0, "order_items": 0}

        with conn:
            for row in products:
                category = str(_row_value(row, "category", "категория")).strip()
                name = str(_row_value(row, "product_name", "product", "name", "наименование товара", "наименование", "товар")).strip()
                production = str(_row_value(row, "production", "manufacturer", "производство", "производитель")).strip()
                if not category or not name or not production:
                    raise ValueError("В Products_import обязательны категория, наименование товара и производство.")
                if category not in category_ids:
                    conn.execute("INSERT OR IGNORE INTO categories(name) VALUES(?)", (category,))
                    category_ids[category] = conn.execute("SELECT category_id FROM categories WHERE name=?", (category,)).fetchone()[0]
                subcategory = str(_row_value(row, "subcategory", "подкатегория")).strip()
                image = str(_row_value(row, "image", "изображение", "image_file", "filename")).strip()
                description = str(_row_value(row, "description", "описание")).strip()
                composition = str(_row_value(row, "composition", "состав", "material")).strip()
                base_price = float(_number(_row_value(row, "base_price", "базовая цена", "цена"), "базовая цена"))
                conn.execute("""INSERT INTO models(category_id,subcategory,production,name,image,description,composition,base_price)
                    VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(name,production) DO UPDATE SET
                    category_id=excluded.category_id, subcategory=excluded.subcategory, image=excluded.image,
                    description=excluded.description, composition=excluded.composition, base_price=excluded.base_price""",
                    (category_ids[category], subcategory, production, name, image, description, composition, base_price))
                mid = conn.execute("SELECT model_id FROM models WHERE name=? AND production=?", (name, production)).fetchone()[0]
                model_ids[(name, production)] = mid
            counts["models"] = len(model_ids)

            for row in variants:
                vname = str(_row_value(row, "variant_name", "variant", "name", "вариант исполнения", "вариант", "цвет")).strip()
                if vname:
                    conn.execute("INSERT OR IGNORE INTO variants(name) VALUES(?)", (vname,))
                    variant_ids[vname] = conn.execute("SELECT variant_id FROM variants WHERE name=?", (vname,)).fetchone()[0]

            for stock_row_number, row in enumerate(stocks, start=1):
                name = str(_row_value(row, "product_name", "product", "model_name", "наименование товара", "товар")).strip()
                production = str(_row_value(row, "production", "manufacturer", "производство", "производитель")).strip()
                variant = str(_row_value(row, "variant_name", "variant", "execution_variant", "вариант исполнения", "вариант", "цвет")).strip()
                key = (name, production)
                if key not in model_ids:
                    existing = conn.execute("SELECT model_id FROM models WHERE name=? AND production=?", key).fetchone()
                    if not existing:
                        raise ValueError(f"Stock_Items_import: модель не найдена: {name} / {production}.")
                    model_ids[key] = existing[0]
                if not variant:
                    raise ValueError(f"Для позиции {name} не указан вариант исполнения.")
                if variant not in variant_ids:
                    conn.execute("INSERT OR IGNORE INTO variants(name) VALUES(?)", (variant,))
                    variant_ids[variant] = conn.execute("SELECT variant_id FROM variants WHERE name=?", (variant,)).fetchone()[0]
                qty = _stock_quantity(row, stock_row_number)
                price = float(_number(_row_value(row, "variant_price", "price", "price_variant", "цена варианта", "цена"), "цена варианта"))
                if qty < 0 or price < 0:
                    raise ValueError("Остаток и цена варианта не могут быть отрицательными.")
                conn.execute("""INSERT INTO stock_items(model_id,variant_id,available_qty,variant_price) VALUES(?,?,?,?)
                    ON CONFLICT(model_id,variant_id) DO UPDATE SET available_qty=excluded.available_qty, variant_price=excluded.variant_price""",
                    (model_ids[key], variant_ids[variant], qty, price))
            counts["stock_items"] = len(stocks)

            for row in users:
                login = str(_row_value(row, "login", "логин")).strip()
                last_name = str(_row_value(row, "last_name", "surname", "фамилия")).strip()
                first_name = str(_row_value(row, "first_name", "имя")).strip()
                middle_name = str(_row_value(row, "middle_name", "patronymic", "отчество")).strip()
                role = _role(_row_value(row, "role", "роль"))
                if not login or not last_name or not first_name:
                    raise ValueError("В Users_import обязательны логин, фамилия и имя.")
                conn.execute("""INSERT INTO users(login,last_name,first_name,middle_name,role) VALUES(?,?,?,?,?)
                    ON CONFLICT(login) DO UPDATE SET last_name=excluded.last_name, first_name=excluded.first_name,
                    middle_name=excluded.middle_name, role=excluded.role""",
                    (login, last_name, first_name, middle_name, role))
                user_ids[_norm(login)] = conn.execute("SELECT user_id FROM users WHERE login=? COLLATE NOCASE", (login,)).fetchone()[0]
            counts["users"] = len(users)

            # Index users by normalized full name. Each imported client name must
            # correspond to exactly one user, per the assignment requirements.
            name_to_users: dict[str, list[int]] = {}
            for u in conn.execute("SELECT user_id,last_name,first_name,middle_name FROM users"):
                key = _norm(" ".join(x for x in (u["last_name"], u["first_name"], u["middle_name"]) if x))
                name_to_users.setdefault(key, []).append(u["user_id"])

            grouped: dict[str, list[dict[str, Any]]] = {}
            for row in order_rows:
                number = str(_row_value(row, "order_number", "order_no", "order_id", "number", "номер заказа", "номер")).strip()
                if not number:
                    raise ValueError("В Orders_import не указан номер заказа.")
                grouped.setdefault(number, []).append(row)

            for raw_number, rows in grouped.items():
                order_number = int(_number(raw_number, "номер заказа", integer=True))
                first = rows[0]
                order_date = _date_text(_row_value(first, "order_date", "date", "дата заказа", "дата"))
                client_fio = str(_row_value(first, "client_fio", "customer_fio", "client", "customer", "fio", "фио клиента", "клиент", "фио")).strip()
                matched = name_to_users.get(_norm(client_fio), [])
                if len(matched) != 1:
                    raise ValueError(f"Клиент заказа {order_number} должен однозначно соответствовать одному пользователю: {client_fio!r}.")
                customer_id = matched[0]
                for row in rows[1:]:
                    if _date_text(_row_value(row, "order_date", "date", "дата заказа", "дата")) != order_date:
                        raise ValueError(f"В заказе {order_number} различаются даты.")
                    fio = str(_row_value(row, "client_fio", "customer_fio", "client", "customer", "fio", "фио клиента", "клиент", "фио")).strip()
                    if _norm(fio) != _norm(client_fio):
                        raise ValueError(f"В заказе {order_number} различаются клиенты.")
                conn.execute("""INSERT INTO orders(order_number,order_date,customer_id) VALUES(?,?,?)
                    ON CONFLICT(order_number) DO UPDATE SET order_date=excluded.order_date, customer_id=excluded.customer_id""",
                    (order_number, order_date, customer_id))
                oid = conn.execute("SELECT order_id FROM orders WHERE order_number=?", (order_number,)).fetchone()[0]
                conn.execute("DELETE FROM order_items WHERE order_id=?", (oid,))
                for row in rows:
                    name = str(_row_value(row, "product_name", "product", "model_name", "наименование товара", "товар")).strip()
                    production = str(_row_value(row, "production", "manufacturer", "производство", "производитель")).strip()
                    variant = str(_row_value(row, "variant_name", "variant", "execution_variant", "вариант исполнения", "вариант", "цвет")).strip()
                    model_key = (name, production)
                    model_row = conn.execute("SELECT model_id FROM models WHERE name=? AND production=?", model_key).fetchone()
                    variant_row = conn.execute("SELECT variant_id FROM variants WHERE name=?", (variant,)).fetchone()
                    if not model_row or not variant_row:
                        raise ValueError(f"В заказе {order_number} не найдена позиция: {name} / {production} / {variant}.")
                    stock_row = conn.execute("SELECT stock_item_id FROM stock_items WHERE model_id=? AND variant_id=?", (model_row[0], variant_row[0])).fetchone()
                    if not stock_row:
                        raise ValueError(f"В заказе {order_number} отсутствует товарная позиция: {name} / {variant}.")
                    qty = int(_number(_row_value(row, "quantity", "qty", "количество"), "количество", integer=True))
                    price = float(_number(_row_value(row, "unit_price", "price", "historical_price", "цена за единицу", "цена заказа", "цена"), "историческая цена"))
                    if qty <= 0 or price < 0:
                        raise ValueError(f"Некорректное количество или цена в заказе {order_number}.")
                    conn.execute("INSERT INTO order_items(order_id,stock_item_id,quantity,unit_price) VALUES(?,?,?,?)",
                                 (oid, stock_row[0], qty, price))
                counts["orders"] += 1
                counts["order_items"] += len(rows)
            last_number = conn.execute("SELECT COALESCE(MAX(order_number),0) FROM orders").fetchone()[0]
            conn.execute("INSERT INTO app_meta(key,value) VALUES('last_order_number',?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(last_number),))
            conn.execute("INSERT INTO app_meta(key,value) VALUES('shop_import_completed',?)",
                         (datetime.now().isoformat(timespec="seconds"),))
        return counts


def migrate_analytics(analytics_path: str | Path = ANALYTICS_DB) -> dict[str, int]:
    with connect(analytics_path) as conn:
        required = ("raw_sessions", "raw_orders", "raw_order_items", "raw_models")
        missing = [table for table in required if not _table_exists(conn, table)]
        if missing:
            raise ValueError("Не найдены таблицы аналитического импорта: " + ", ".join(missing) + ".")
        sessions = _table_rows(conn, "raw_sessions")
        orders = _table_rows(conn, "raw_orders")
        items = _table_rows(conn, "raw_order_items")
        models = _table_rows(conn, "raw_models")
        counts = {"sessions": 0, "orders": 0, "order_items": 0, "models": 0}
        with conn:
            conn.execute("DELETE FROM order_items")
            conn.execute("DELETE FROM orders")
            conn.execute("DELETE FROM sessions")
            conn.execute("DELETE FROM models")
            for row in sessions:
                conn.execute("INSERT INTO sessions(session_id,user_id,session_start,device_type,traffic_source) VALUES(?,?,?,?,?)",
                    (int(_number(_row_value(row, "session_id"), "session_id", integer=True)),
                     int(_number(_row_value(row, "user_id"), "user_id", integer=True)),
                     str(_row_value(row, "session_start")), str(_row_value(row, "device_type")), str(_row_value(row, "traffic_source"))))
            counts["sessions"] = len(sessions)
            for row in models:
                conn.execute("INSERT INTO models(model_id,model_name,category) VALUES(?,?,?)",
                    (int(_number(_row_value(row, "model_id"), "model_id", integer=True)),
                     str(_row_value(row, "model_name", "name")), str(_row_value(row, "category"))))
            counts["models"] = len(models)
            for row in orders:
                conn.execute("INSERT INTO orders(order_id,user_id,session_id,order_date,status,discount_percent) VALUES(?,?,?,?,?,?)",
                    (int(_number(_row_value(row, "order_id"), "order_id", integer=True)),
                     int(_number(_row_value(row, "user_id"), "user_id", integer=True)),
                     int(_number(_row_value(row, "session_id"), "session_id", integer=True)),
                     str(_row_value(row, "order_date")), str(_row_value(row, "status")).strip().lower(),
                     int(_number(_row_value(row, "discount_percent"), "discount_percent", integer=True))))
            counts["orders"] = len(orders)
            for row in items:
                conn.execute("INSERT INTO order_items(order_item_id,order_id,model_id,quantity,unit_price) VALUES(?,?,?,?,?)",
                    (int(_number(_row_value(row, "order_item_id"), "order_item_id", integer=True)),
                     int(_number(_row_value(row, "order_id"), "order_id", integer=True)),
                     int(_number(_row_value(row, "model_id"), "model_id", integer=True)),
                     int(_number(_row_value(row, "quantity"), "quantity", integer=True)),
                     float(_number(_row_value(row, "unit_price"), "unit_price"))))
            counts["order_items"] = len(items)
            # Run a foreign-key check before commit.
            fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
            if fk_errors:
                raise ValueError(f"В аналитическом импорте найдены нарушенные связи: {len(fk_errors)}.")
        return counts


def database_status(shop_path: str | Path = SHOP_DB, analytics_path: str | Path = ANALYTICS_DB) -> str:
    parts: list[str] = []
    for label, path, tables in (
        ("Основная БД", shop_path, ("users", "models", "stock_items", "orders", "order_items")),
        ("Аналитическая БД", analytics_path, ("sessions", "orders", "order_items", "models")),
    ):
        if not Path(path).exists():
            parts.append(f"{label}: файл не создан")
            continue
        with connect(path) as conn:
            entries = []
            for table in tables:
                if _table_exists(conn, table):
                    entries.append(f"{table}={conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
            parts.append(f"{label}: " + ", ".join(entries))
    return "\n".join(parts)



def validate_databases(shop_path: str | Path = SHOP_DB,
                        analytics_path: str | Path = ANALYTICS_DB) -> str:
    """Print useful assignment control checks without modifying either database."""
    lines: list[str] = []
    expected_shop = {"models": 31, "stock_items": 93, "users": 20, "orders": 15, "order_items": 30}
    expected_analytics = {"sessions": 450, "orders": 150, "order_items": 225, "models": 31}
    if Path(shop_path).exists():
        with connect(shop_path) as conn:
            lines.append("ОПЕРАТИВНАЯ БД")
            for table, expected in expected_shop.items():
                actual = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                marker = "OK" if actual == expected else f"ПРОВЕРИТЬ (ожидалось {expected})"
                lines.append(f"  {table}: {actual} — {marker}")
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            lines.append(f"  Внешние ключи: {'OK' if not fk else f'ошибок: {len(fk)}'}")
            price_mismatch = conn.execute("""
                SELECT m.name,m.production,m.base_price,MIN(s.variant_price) AS min_price
                FROM models m JOIN stock_items s ON s.model_id=m.model_id
                GROUP BY m.model_id
                HAVING ABS(m.base_price-MIN(s.variant_price))>0.01
            """).fetchall()
            lines.append(f"  Базовая цена отличается от минимальной цены варианта: {len(price_mismatch)}")
            low_stock = conn.execute("""
                SELECT m.name,COALESCE(SUM(s.available_qty),0) AS quantity
                FROM models m LEFT JOIN stock_items s ON s.model_id=m.model_id
                GROUP BY m.model_id HAVING COALESCE(SUM(s.available_qty),0)<=3
                ORDER BY m.name
            """).fetchall()
            lines.append("  Модели с суммарным остатком ≤ 3: " + (", ".join(f"{r['name']} ({r['quantity']})" for r in low_stock) if low_stock else "нет"))
            missing_images = []
            for row in conn.execute("SELECT name,image FROM models WHERE TRIM(image)<>''"):
                image_path = BASE_DIR / "Images" / row["image"]
                if not image_path.is_file():
                    missing_images.append(f"{row['name']}: {row['image']}")
            lines.append(f"  Отсутствующие файлы изображений: {len(missing_images)}")
            for entry in missing_images[:10]:
                lines.append(f"    - {entry}")
    else:
        lines.append("ОПЕРАТИВНАЯ БД: файл не найден")

    if Path(analytics_path).exists():
        with connect(analytics_path) as conn:
            lines.append("АНАЛИТИЧЕСКАЯ БД")
            for table, expected in expected_analytics.items():
                actual = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                marker = "OK" if actual == expected else f"ПРОВЕРИТЬ (ожидалось {expected})"
                lines.append(f"  {table}: {actual} — {marker}")
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            lines.append(f"  Внешние ключи: {'OK' if not fk else f'ошибок: {len(fk)}'}")
    else:
        lines.append("АНАЛИТИЧЕСКАЯ БД: файл не найден")
    return "\n".join(lines)

def main() -> None:
    parser = argparse.ArgumentParser(description="Управление базами данных приложения «Сумки и аксессуары»")
    parser.add_argument("command", choices=("init", "migrate", "migrate-shop", "migrate-analytics", "status", "validate", "inspect-shop", "inspect-analytics"), nargs="?", default="init")
    args = parser.parse_args()
    if args.command == "init":
        initialize_databases()
        print(f"Базы созданы/проверены:\n  {SHOP_DB}\n  {ANALYTICS_DB}")
    elif args.command == "migrate":
        initialize_databases()
        print("Основные данные:", migrate_shop())
        print("Аналитические данные:", migrate_analytics())
    elif args.command == "migrate-shop":
        initialize_databases()
        print("Основные данные:", migrate_shop())
    elif args.command == "migrate-analytics":
        initialize_databases()
        print("Аналитические данные:", migrate_analytics())
    elif args.command == "validate":
        print(validate_databases())
    elif args.command == "inspect-shop":
        print(inspect_raw_tables(SHOP_DB, ("raw_products", "raw_stock_items", "raw_users", "raw_orders", "raw_variants")))
    elif args.command == "inspect-analytics":
        print(inspect_raw_tables(ANALYTICS_DB, ("raw_sessions", "raw_orders", "raw_order_items", "raw_models")))
    else:
        print(database_status())


if __name__ == "__main__":
    main()

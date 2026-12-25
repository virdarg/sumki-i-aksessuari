from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app import ShopService
from database import connect, initialize_databases, migrate_shop, migrate_analytics, _stock_quantity, _role
from analytics.analysis import Analytics


class ShopServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.shop_path = base / "shop.db"
        self.analytics_path = base / "analytics.db"
        initialize_databases(self.shop_path, self.analytics_path)
        self.service = ShopService(self.shop_path, self.analytics_path)
        with connect(self.shop_path) as conn:
            conn.execute("INSERT INTO categories(name) VALUES('Сумки')")
            conn.execute("INSERT INTO variants(name) VALUES('Чёрный')")
            category_id = conn.execute("SELECT category_id FROM categories").fetchone()[0]
            variant_id = conn.execute("SELECT variant_id FROM variants").fetchone()[0]
            conn.execute("""INSERT INTO models(category_id,subcategory,production,name,image,description,composition,base_price)
                VALUES(?,?,?,?,?,?,?,?)""", (category_id, "Повседневные", "ТестФабрика", "Сумка Тест", "", "Описание", "Ткань", 1000))
            model_id = conn.execute("SELECT model_id FROM models").fetchone()[0]
            conn.execute("INSERT INTO stock_items(model_id,variant_id,available_qty,variant_price) VALUES(?,?,?,?)",
                         (model_id, variant_id, 5, 1200))
            conn.execute("INSERT INTO variants(name) VALUES('Красный')")
            second_variant_id = conn.execute("SELECT variant_id FROM variants WHERE name='Красный'").fetchone()[0]
            conn.execute("INSERT INTO stock_items(model_id,variant_id,available_qty,variant_price) VALUES(?,?,?,?)",
                         (model_id, second_variant_id, 4, 1300))
            conn.execute("INSERT INTO users(login,last_name,first_name,middle_name,role) VALUES('client01','Иванов','Иван','Иванович','user')")
            conn.execute("INSERT INTO users(login,last_name,first_name,middle_name,role) VALUES('manager1','Петров','Пётр','Петрович','manager')")
            conn.execute("INSERT INTO users(login,last_name,first_name,middle_name,role) VALUES('admin','Сидоров','Алексей','Сергеевич','admin')")
        self.stock_id = 1
        self.client_id = 1

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_authentication_and_unknown_login(self) -> None:
        self.assertIsNone(self.service.authenticate("unknown"))
        user = self.service.authenticate("client01")
        self.assertEqual(user["role"], "user")
        self.assertEqual(self.service.role, "user")

    def test_order_deducts_stock_and_preserves_historical_price(self) -> None:
        self.service.authenticate("client01")
        order_id, order_number = self.service.place_order({self.stock_id: 2})
        self.assertEqual(order_number, 1)
        with connect(self.shop_path) as conn:
            self.assertEqual(conn.execute("SELECT available_qty FROM stock_items WHERE stock_item_id=1").fetchone()[0], 3)
            conn.execute("UPDATE stock_items SET variant_price=1500 WHERE stock_item_id=1")
        details = self.service.get_order_details(order_id) if self.service.role in {"manager", "admin"} else None
        self.assertIsNone(details)  # Customers cannot inspect the shared manager order detail.
        self.service.authenticate("manager1")
        details = self.service.get_order_details(order_id)
        self.assertEqual(details["items"][0]["unit_price"], 1200)
        self.assertEqual(details["total"], 2400)

    def test_rejects_excess_and_nonpositive_quantity(self) -> None:
        self.service.authenticate("client01")
        with self.assertRaises(ValueError):
            self.service.place_order({self.stock_id: 6})
        with self.assertRaises(ValueError):
            self.service.place_order({self.stock_id: 0})
        with connect(self.shop_path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT available_qty FROM stock_items WHERE stock_item_id=1").fetchone()[0], 5)

    def test_delete_order_restores_stock(self) -> None:
        self.service.authenticate("client01")
        order_id, _ = self.service.place_order({self.stock_id: 3})
        self.service.authenticate("manager1")
        self.service.delete_order(order_id)
        with connect(self.shop_path) as conn:
            self.assertEqual(conn.execute("SELECT available_qty FROM stock_items WHERE stock_item_id=1").fetchone()[0], 5)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)

    def test_customer_cannot_view_or_delete_global_orders(self) -> None:
        self.service.authenticate("client01")
        order_id, _ = self.service.place_order({self.stock_id: 1})
        with self.assertRaises(PermissionError):
            self.service.list_orders()
        with self.assertRaises(PermissionError):
            self.service.delete_order(order_id)

    def test_admin_can_delete_order_line_and_restore_quantity(self) -> None:
        self.service.authenticate("client01")
        order_id, _ = self.service.place_order({self.stock_id: 1})
        self.service.authenticate("admin")
        details = self.service.get_order_details(order_id)
        with self.assertRaises(ValueError):
            self.service.delete_order_item(details["items"][0]["order_item_id"])
        self.service.delete_order_if_last_line(details["items"][0]["order_item_id"])
        with connect(self.shop_path) as conn:
            self.assertEqual(conn.execute("SELECT available_qty FROM stock_items WHERE stock_item_id=1").fetchone()[0], 5)

    def test_deleted_highest_order_number_is_not_reused(self) -> None:
        self.service.authenticate("client01")
        first_id, first_number = self.service.place_order({self.stock_id: 1})
        self.service.authenticate("manager1")
        self.service.delete_order(first_id)
        self.service.authenticate("client01")
        _second_id, second_number = self.service.place_order({self.stock_id: 1})
        self.assertEqual(second_number, first_number + 1)

    def test_manager_can_create_order_for_selected_client(self) -> None:
        self.service.authenticate("manager1")
        customer_id = self.service.get_customers()[0]["user_id"]
        order_id, order_number = self.service.place_order({self.stock_id: 1}, customer_id)
        details = self.service.get_order_details(order_id)
        self.assertEqual(order_number, 1)
        self.assertEqual(details["header"]["customer_name"], "Иванов Иван Иванович")

    def test_admin_can_change_order_date(self) -> None:
        self.service.authenticate("client01")
        order_id, _ = self.service.place_order({self.stock_id: 1})
        self.service.authenticate("admin")
        self.service.update_order_date(order_id, "25.12.2026")
        details = self.service.get_order_details(order_id)
        self.assertEqual(details["header"]["order_date"], "2026-12-25")

    def test_admin_can_delete_one_of_multiple_lines(self) -> None:
        self.service.authenticate("client01")
        order_id, _ = self.service.place_order({1: 1, 2: 1})
        self.service.authenticate("admin")
        details = self.service.get_order_details(order_id)
        removed_item_id = details["items"][0]["order_item_id"]
        removed_stock_id = details["items"][0]["stock_item_id"]
        original_stock = 5 if removed_stock_id == 1 else 4
        self.service.delete_order_item(removed_item_id)
        updated = self.service.get_order_details(order_id)
        self.assertEqual(len(updated["items"]), 1)
        with connect(self.shop_path) as conn:
            quantity = conn.execute("SELECT available_qty FROM stock_items WHERE stock_item_id=?", (removed_stock_id,)).fetchone()[0]
        self.assertEqual(quantity, original_stock)

    def test_catalog_search_filter_and_sort(self) -> None:
        with connect(self.shop_path) as conn:
            conn.execute("INSERT INTO categories(name) VALUES('Рюкзаки')")
            category_id = conn.execute("SELECT category_id FROM categories WHERE name='Рюкзаки'").fetchone()[0]
            conn.execute("INSERT INTO models(category_id,subcategory,production,name,base_price) VALUES(?,?,?,?,?)",
                         (category_id, "Городские", "Вторая фабрика", "Рюкзак Тест", 500))
        all_products = self.service.get_catalog(sort="asc")
        self.assertEqual([p["name"] for p in all_products], ["Рюкзак Тест", "Сумка Тест"])
        filtered = self.service.get_catalog(search="Рюкзак", category="Сумки", sort="desc")
        self.assertEqual(filtered, [])

    def test_manager_cannot_edit_order_date(self) -> None:
        self.service.authenticate("client01")
        order_id, _ = self.service.place_order({self.stock_id: 1})
        self.service.authenticate("manager1")
        with self.assertRaises(PermissionError):
            self.service.update_order_date(order_id, "25.12.2026")


class AnalyticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.shop_path = base / "shop.db"
        self.analytics_path = base / "analytics.db"
        initialize_databases(self.shop_path, self.analytics_path)
        with connect(self.analytics_path) as conn:
            conn.executemany("INSERT INTO sessions VALUES(?,?,?,?,?)", [
                (1, 1, "2026-01-01 01:00:00", "mobile", "direct"),
                (2, 1, "2026-02-05 01:00:00", "mobile", "direct"),
                (3, 2, "2026-01-02 02:00:00", "desktop", "search"),
                (4, 3, "2026-01-03 03:00:00", "tablet", "social"),
                (5, 4, "2026-01-05 04:00:00", "mobile", "email"),
            ])
            conn.executemany("INSERT INTO models VALUES(?,?,?)", [
                (1, "Сумка Тест", "Сумки"), (2, "Рюкзак Тест", "Рюкзаки")
            ])
            conn.executemany("INSERT INTO orders VALUES(?,?,?,?,?,?)", [
                (1, 1, 1, "2026-01-02 01:00:00", "completed", 10),
                (2, 2, 3, "2026-01-03 02:00:00", "completed", 20),
                (3, 3, 4, "2026-02-03 03:00:00", "cancelled", 0),
            ])
            conn.executemany("INSERT INTO order_items VALUES(?,?,?,?,?)", [
                (1, 1, 1, 2, 100.0), (2, 2, 2, 3, 200.0), (3, 3, 1, 9, 300.0)
            ])
        self.analytics = Analytics(self.analytics_path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_device_conversion(self) -> None:
        result = {r["device_type"]: r for r in self.analytics.conversion_by_device()}
        self.assertAlmostEqual(result["mobile"]["conversion_percent"], 50.0)
        self.assertAlmostEqual(result["desktop"]["conversion_percent"], 100.0)

    def test_first_purchase_within_seven_days(self) -> None:
        result = self.analytics.time_to_first_purchase()
        self.assertEqual(result["buyers_within_7_days"], 2)
        self.assertEqual(result["visitors"], 4)

    def test_february_retention_by_first_source(self) -> None:
        result = {r["traffic_source"]: r for r in self.analytics.february_retention_by_source()}
        self.assertEqual(result["direct"]["retained"], 1)
        self.assertEqual(result["search"]["retained"], 0)

    def test_category_quantities_and_correlation_ignore_cancelled(self) -> None:
        result = {r["category"]: r["quantity"] for r in self.analytics.category_quantities()}
        self.assertEqual(result, {"Рюкзаки": 3, "Сумки": 2})
        correlation = self.analytics.discount_quantity_correlation()
        self.assertEqual(correlation["pairs"], 2)
        self.assertAlmostEqual(correlation["correlation"], 1.0)

    def test_order_value_quartiles_are_available(self) -> None:
        result = self.analytics.order_value_outliers()
        self.assertAlmostEqual(result["q1"], 255.0)
        self.assertAlmostEqual(result["q3"], 405.0)



    def test_role_import_accepts_russian_display_names(self) -> None:
        self.assertEqual(_role("Авторизованный пользователь"), "user")
        self.assertEqual(_role("Менеджер"), "manager")
        self.assertEqual(_role("Администратор"), "admin")


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.shop_path = base / "shop.db"
        self.analytics_path = base / "analytics.db"
        initialize_databases(self.shop_path, self.analytics_path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_shop_import_preserves_seed_stock_and_historical_price(self) -> None:
        with connect(self.shop_path) as conn:
            conn.executescript("""
                CREATE TABLE raw_products(category,subcategory,image,product_name,production,description,composition,base_price);
                INSERT INTO raw_products VALUES('Сумки','Городские','','Сумка Импорт','Фабрика','Описание','Ткань',100);
                CREATE TABLE raw_variants(variant_name);
                INSERT INTO raw_variants VALUES('Чёрный');
                CREATE TABLE raw_stock_items(product_name,production,variant_name,"Количество доступное для заказа",variant_price);
                INSERT INTO raw_stock_items VALUES('Сумка Импорт','Фабрика','Чёрный',3,100);
                CREATE TABLE raw_users(login,last_name,first_name,middle_name,role);
                INSERT INTO raw_users VALUES('client01','Иванов','Иван','Иванович','client');
                CREATE TABLE raw_orders(order_number,order_date,client_fio,product_name,production,variant_name,quantity,unit_price);
                INSERT INTO raw_orders VALUES(1,'2026-04-04','Иванов Иван Иванович','Сумка Импорт','Фабрика','Чёрный',2,90);
            """)
        counts = migrate_shop(self.shop_path)
        self.assertEqual(counts["models"], 1)
        self.assertEqual(counts["orders"], 1)
        with connect(self.shop_path) as conn:
            self.assertEqual(conn.execute("SELECT available_qty FROM stock_items").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT unit_price FROM order_items").fetchone()[0], 90)
        with self.assertRaises(ValueError):
            migrate_shop(self.shop_path)

    def test_analytics_import_uses_foreign_keys(self) -> None:
        with connect(self.analytics_path) as conn:
            conn.executescript("""
                CREATE TABLE raw_sessions(session_id,user_id,session_start,device_type,traffic_source);
                INSERT INTO raw_sessions VALUES(1,1,'2026-01-01 01:00:00','mobile','direct');
                CREATE TABLE raw_models(model_id,model_name,category);
                INSERT INTO raw_models VALUES(1,'Сумка Импорт','Сумки');
                CREATE TABLE raw_orders(order_id,user_id,session_id,order_date,status,discount_percent);
                INSERT INTO raw_orders VALUES(1,1,1,'2026-01-02 01:00:00','completed',5);
                CREATE TABLE raw_order_items(order_item_id,order_id,model_id,quantity,unit_price);
                INSERT INTO raw_order_items VALUES(1,1,1,2,100);
            """)
        counts = migrate_analytics(self.analytics_path)
        self.assertEqual(counts["sessions"], 1)
        self.assertEqual(counts["order_items"], 1)
        with connect(self.analytics_path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class StockQuantityImportTests(unittest.TestCase):
    def test_quantity_aliases_and_zero_stock(self) -> None:
        self.assertEqual(_stock_quantity({"Количество на складе": "4"}, 1), 4)
        self.assertEqual(_stock_quantity({"Количество доступное для заказа": "8"}, 2), 8)
        self.assertEqual(_stock_quantity({"Остаток, шт.": "0"}, 3), 0)
        self.assertEqual(_stock_quantity({"\ufeffДоступное количество": "3"}, 4), 3)

    def test_missing_quantity_has_useful_diagnostic(self) -> None:
        with self.assertRaisesRegex(ValueError, "raw_stock_items.*строка 7"):
            _stock_quantity({"Наименование товара": "Сумка Тест", "Вариант исполнения": "Чёрный"}, 7)

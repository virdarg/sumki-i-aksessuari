"""Tkinter interface for SumkiAccessories."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, ImageTk

from app import ShopService

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "Images"
BG = "#FFFFFF"
SOFT_BG = "#D2F6E7"
ACCENT = "#70B2AF"
LOW_STOCK = "#ff8080"
BLACK = "#000000"


def money(value: float) -> str:
    formatted = f"{float(value):,.2f}".replace(",", " ").replace(".", ",")
    return f"{formatted} ₽"


def display_date(value: str) -> str:
    try:
        from datetime import date
        return date.fromisoformat(value[:10]).strftime("%d.%m.%Y")
    except (ValueError, TypeError):
        return str(value)


class ShopUI:
    def __init__(self, root: tk.Tk, service: ShopService) -> None:
        self.root = root
        self.service = service
        self.cart: dict[int, int] = {}
        self.cart_meta: dict[int, dict[str, Any]] = {}
        self.photos: dict[str, ImageTk.PhotoImage] = {}
        self.sort_choice = "По возрастанию цены"
        self.root.title("Сумки и аксессуары")
        self.root.geometry("1180x800")
        self.root.minsize(900, 650)
        self.root.configure(bg=BG)
        self._set_style()
        try:
            icon_path = IMAGE_DIR / "Сумки и аксессуары.ico"
            if icon_path.exists():
                self.root.iconbitmap(str(icon_path))
        except tk.TclError:
            pass
        self.show_login()

    def _set_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=("Calibri", 11), foreground=BLACK, background=BG)
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=BLACK, font=("Calibri", 11))
        style.configure("Title.TLabel", font=("Calibri", 18, "bold"))
        style.configure("TButton", font=("Calibri", 11), padding=(10, 6), background=SOFT_BG)
        style.map("TButton", background=[("active", ACCENT), ("disabled", "#eeeeee")])
        style.configure("Primary.TButton", background=ACCENT, foreground=BLACK, font=("Calibri", 11, "bold"))
        style.map("Primary.TButton", background=[("active", "#5b9c99")])
        style.configure("Treeview", rowheight=28, font=("Calibri", 10), background=BG, fieldbackground=BG)
        style.configure("Treeview.Heading", font=("Calibri", 10, "bold"), background=SOFT_BG)
        style.configure("TCombobox", padding=4)

    def _clear(self) -> None:
        for child in self.root.winfo_children():
            child.destroy()

    def _logo(self, height: int = 64, parent: tk.Widget | None = None) -> tk.Widget:
        parent = parent or self.root
        path = IMAGE_DIR / "Сумки и аксессуары.png"
        if path.exists():
            try:
                image = Image.open(path).convert("RGBA")
                scale = height / image.height
                image = image.resize((max(1, int(image.width * scale)), height), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(image)
                self.photos[f"logo-{height}"] = photo
                return tk.Label(parent, image=photo, bg=BG)
            except Exception:
                pass
        return ttk.Label(parent, text="Сумки и аксессуары", style="Title.TLabel")

    def show_login(self) -> None:
        self._clear()
        outer = ttk.Frame(self.root, padding=30)
        outer.pack(expand=True)
        logo = self._logo(100, outer)
        logo.pack(pady=(0, 20))
        ttk.Label(outer, text="Вход в приложение", style="Title.TLabel").pack(pady=8)
        ttk.Label(outer, text="Введите логин из списка пользователей").pack(pady=(0, 8))
        login_var = tk.StringVar()
        entry = ttk.Entry(outer, textvariable=login_var, width=34, font=("Calibri", 12))
        entry.pack(pady=5)
        entry.focus_set()

        def login() -> None:
            user = self.service.authenticate(login_var.get())
            if user is None:
                messagebox.showerror("Ошибка входа", "Пользователь с таким логином не найден. Проверьте логин и повторите попытку.")
                return
            self.show_catalog()

        ttk.Button(outer, text="Войти", style="Primary.TButton", command=login).pack(fill="x", pady=(12, 6))
        ttk.Button(outer, text="Продолжить как гость", command=self._guest).pack(fill="x")
        ttk.Label(outer, text="Вход выполняется без пароля.", foreground="#666666").pack(pady=14)
        entry.bind("<Return>", lambda _event: login())

    def _guest(self) -> None:
        self.service.continue_as_guest()
        self.show_catalog()

    def _header(self, title: str) -> ttk.Frame:
        header = ttk.Frame(self.root, padding=(14, 10))
        header.pack(fill="x")
        logo_path = IMAGE_DIR / "Сумки и аксессуары.png"
        if logo_path.exists():
            try:
                image = Image.open(logo_path).convert("RGBA")
                image.thumbnail((180, 55), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(image)
                self.photos["header-logo"] = photo
                ttk.Label(header, image=photo).pack(side="left", padx=(0, 14))
            except Exception:
                ttk.Label(header, text="Сумки и аксессуары", style="Title.TLabel").pack(side="left", padx=(0, 14))
        else:
            ttk.Label(header, text="Сумки и аксессуары", style="Title.TLabel").pack(side="left", padx=(0, 14))
        ttk.Label(header, text=title, style="Title.TLabel").pack(side="left", padx=8)
        if self.service.current_user:
            u = self.service.current_user
            role_names = {"user": "Авторизованный пользователь", "manager": "Менеджер", "admin": "Администратор"}
            ttk.Label(header, text=f"{u['login']} · {role_names.get(u['role'], u['role'])}").pack(side="right", padx=8)
        else:
            ttk.Label(header, text="Гость").pack(side="right", padx=8)
        ttk.Separator(self.root).pack(fill="x")
        return header

    def _navigation(self, parent: ttk.Frame, active: str = "catalog") -> None:
        nav = ttk.Frame(parent, padding=(14, 7))
        nav.pack(fill="x")
        ttk.Button(nav, text="Каталог", command=self.show_catalog).pack(side="left", padx=3)
        if self.service.role != "guest":
            ttk.Button(nav, text=f"Корзина ({sum(self.cart.values())})", command=self.show_cart).pack(side="left", padx=3)
        if self.service.role in {"manager", "admin"}:
            ttk.Button(nav, text="Заказы", command=self.show_orders).pack(side="left", padx=3)
            ttk.Button(nav, text="Аналитика", command=self.show_analytics).pack(side="left", padx=3)
        ttk.Button(nav, text="Выйти", command=self._logout).pack(side="right", padx=3)

    def _logout(self) -> None:
        self.service.logout()
        self.cart.clear()
        self.cart_meta.clear()
        self.show_login()

    def show_catalog(self) -> None:
        self._clear()
        self._header("Каталог")
        self._navigation(self.root)
        controls = ttk.Frame(self.root, padding=(14, 6))
        controls.pack(fill="x")
        ttk.Label(controls, text="Поиск:").pack(side="left")
        self.search_var = tk.StringVar()
        search = ttk.Entry(controls, textvariable=self.search_var, width=32)
        search.pack(side="left", padx=(5, 14))
        ttk.Label(controls, text="Категория:").pack(side="left")
        categories = ["Все категории"] + self.service.get_categories()
        self.category_var = tk.StringVar(value="Все категории")
        category_box = ttk.Combobox(controls, textvariable=self.category_var, values=categories,
                                    state="readonly", width=20)
        category_box.pack(side="left", padx=(5, 14))
        ttk.Label(controls, text="Сортировка:").pack(side="left")
        self.sort_var = tk.StringVar(value=self.sort_choice)
        sort_box = ttk.Combobox(controls, textvariable=self.sort_var,
                                values=["По возрастанию цены", "По убыванию цены"],
                                state="readonly", width=23)
        sort_box.pack(side="left", padx=5)
        self.catalog_count = ttk.Label(controls, text="")
        self.catalog_count.pack(side="right")

        body = ttk.Frame(self.root, padding=(14, 4, 14, 14))
        body.pack(fill="both", expand=True)
        canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        self.cards_frame = tk.Frame(canvas, bg=BG)
        self.cards_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas_window = canvas.create_window((0, 0), window=self.cards_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(canvas_window, width=e.width))
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        self.search_var.trace_add("write", lambda *_: self.refresh_catalog())
        category_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_catalog())
        def sort_changed(_event: Any = None) -> None:
            self.sort_choice = self.sort_var.get()
            self.refresh_catalog()
        sort_box.bind("<<ComboboxSelected>>", sort_changed)
        self.refresh_catalog()

    def _load_product_photo(self, filename: str) -> ImageTk.PhotoImage:
        key = filename or "__placeholder__"
        if key in self.photos:
            return self.photos[key]
        path = IMAGE_DIR / filename if filename else IMAGE_DIR / "picture.png"
        if not path.exists():
            path = IMAGE_DIR / "picture.png"
        try:
            image = Image.open(path).convert("RGBA")
        except Exception:
            image = Image.new("RGBA", (160, 120), "#eeeeee")
        image = ImageOps.contain(image, (160, 120), Image.Resampling.LANCZOS)
        background = Image.new("RGBA", (160, 120), "white")
        background.alpha_composite(image, ((160 - image.width) // 2, (120 - image.height) // 2))
        photo = ImageTk.PhotoImage(background)
        self.photos[key] = photo
        return photo

    def refresh_catalog(self) -> None:
        if not hasattr(self, "cards_frame") or not self.cards_frame.winfo_exists():
            return
        for child in self.cards_frame.winfo_children():
            child.destroy()
        search = self.search_var.get() if hasattr(self, "search_var") else ""
        category = self.category_var.get() if hasattr(self, "category_var") else "Все категории"
        descending = "убыванию" in (self.sort_var.get() if hasattr(self, "sort_var") else "")
        products = self.service.get_catalog(search, category, "desc" if descending else "asc")
        self.catalog_count.configure(text=f"Найдено моделей: {len(products)}")
        if not products:
            ttk.Label(self.cards_frame, text="Товары не найдены.", font=("Calibri", 13)).pack(pady=35)
            return
        for index, product in enumerate(products):
            row, col = divmod(index, 2)
            card = self._product_card(self.cards_frame, product)
            card.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
            self.cards_frame.grid_columnconfigure(col, weight=1, uniform="cards")

    def _product_card(self, parent: tk.Widget, product: dict[str, Any]) -> tk.Frame:
        card_bg = LOW_STOCK if product["total_stock"] <= 3 else SOFT_BG
        card = tk.Frame(parent, bg=card_bg, bd=1, relief="solid", padx=10, pady=10)
        top = tk.Frame(card, bg=card_bg)
        top.pack(fill="x")
        photo = self._load_product_photo(product.get("image", ""))
        tk.Label(top, image=photo, bg=card_bg).pack(side="left", padx=(0, 10), anchor="n")
        details = tk.Frame(top, bg=card_bg)
        details.pack(side="left", fill="both", expand=True)
        tk.Label(details, text=product["name"], bg=card_bg, fg=BLACK,
                 font=("Calibri", 13, "bold"), anchor="w", justify="left").pack(fill="x")
        tk.Label(details, text=f"{product['category']} · {product['production']}", bg=card_bg,
                 fg=BLACK, anchor="w").pack(fill="x", pady=(2, 4))
        if product.get("description"):
            tk.Label(details, text=product["description"], bg=card_bg, fg=BLACK,
                     wraplength=300, justify="left", anchor="w").pack(fill="x")
        if product.get("composition"):
            tk.Label(details, text=f"Состав: {product['composition']}", bg=card_bg,
                     fg=BLACK, wraplength=300, justify="left", anchor="w").pack(fill="x", pady=(3, 0))
        tk.Label(card, text=f"Цена от: {money(product['base_price'])}", bg=card_bg,
                 fg=BLACK, font=("Calibri", 11, "bold"), anchor="w").pack(fill="x", pady=(8, 2))
        variants = product["variants"]
        if not variants:
            tk.Label(card, text="Варианты отсутствуют", bg=card_bg, fg=BLACK).pack(anchor="w")
            return card
        values = [f"{v['variant']} — {money(v['variant_price'])} · остаток {v['available_qty']} шт." for v in variants]
        variant_var = tk.StringVar(value=values[0])
        variant_box = ttk.Combobox(card, values=values, textvariable=variant_var, state="readonly")
        variant_box.pack(fill="x", pady=(4, 4))
        selected = {"item": variants[0]}
        status = tk.Label(card, text="", bg=card_bg, fg=BLACK, anchor="w")
        status.pack(fill="x")
        bottom = tk.Frame(card, bg=card_bg)
        bottom.pack(fill="x", pady=(5, 0))
        quantity_var = tk.StringVar(value="1")
        spin = ttk.Spinbox(bottom, from_=1, to=max(1, variants[0]["available_qty"]), width=6,
                           textvariable=quantity_var)
        spin.pack(side="left", padx=(0, 8))
        add_button = ttk.Button(bottom, text="В корзину", style="Primary.TButton")
        add_button.pack(side="left")
        price_var = tk.StringVar()

        def update_variant(_event: Any = None) -> None:
            idx = variant_box.current()
            if idx < 0:
                return
            v = variants[idx]
            selected["item"] = v
            price_var.set(money(v["variant_price"]))
            if v["available_qty"] <= 0:
                status.configure(text="Недоступно для заказа")
                spin.configure(state="disabled")
                add_button.configure(state="disabled")
            else:
                status.configure(text=f"Цена: {money(v['variant_price'])} · Доступно: {v['available_qty']} шт.")
                spin.configure(state="normal", to=v["available_qty"])
                add_button.configure(state="normal" if self.service.role != "guest" else "disabled")
            quantity_var.set("1")

        def add_to_cart() -> None:
            if self.service.role == "guest":
                messagebox.showinfo("Вход", "Чтобы оформить заказ, войдите в учётную запись.")
                return
            v = selected["item"]
            try:
                qty = int(quantity_var.get())
            except ValueError:
                messagebox.showwarning("Проверка количества", "Введите положительное целое количество.")
                return
            current = self.cart.get(v["stock_item_id"], 0)
            if qty <= 0 or current + qty > v["available_qty"]:
                messagebox.showwarning("Недостаточно товара", f"Доступно для добавления: {max(0, v['available_qty'] - current)} шт.")
                return
            self.cart[v["stock_item_id"]] = current + qty
            self.cart_meta[v["stock_item_id"]] = {
                "product_name": product["name"], "production": product["production"],
                "variant": v["variant"], "available_qty": v["available_qty"],
                "unit_price": v["variant_price"],
            }
            messagebox.showinfo("Корзина", "Позиция добавлена в корзину.")

        add_button.configure(command=add_to_cart)
        variant_box.bind("<<ComboboxSelected>>", update_variant)
        update_variant()
        if self.service.role == "guest":
            add_button.configure(state="disabled")
        return card

    def show_cart(self) -> None:
        if self.service.role == "guest":
            messagebox.showinfo("Корзина", "Войдите в учётную запись, чтобы оформить заказ.")
            return
        self._clear()
        self._header("Корзина")
        self._navigation(self.root)
        body = ttk.Frame(self.root, padding=16)
        body.pack(fill="both", expand=True)
        columns = ("product", "production", "variant", "quantity", "available", "price", "sum")
        tree = ttk.Treeview(body, columns=columns, show="headings", height=14, selectmode="browse")
        headings = {"product": "Товар", "production": "Производство", "variant": "Вариант",
                    "quantity": "Количество", "available": "Доступно, шт.", "price": "Цена за шт.", "sum": "Сумма"}
        widths = {"product": 190, "production": 140, "variant": 120, "quantity": 85, "available": 90, "price": 115, "sum": 115}
        for col in columns:
            tree.heading(col, text=headings[col])
            tree.column(col, width=widths[col], anchor="w" if col in {"product", "production", "variant"} else "center")
        tree.tag_configure("shortage", background=LOW_STOCK)
        tree.pack(fill="both", expand=True)
        bottom = ttk.Frame(body, padding=(0, 10))
        bottom.pack(fill="x")
        ttk.Label(bottom, text="Количество:").pack(side="left")
        quantity_var = tk.StringVar(value="1")
        quantity_spin = ttk.Spinbox(bottom, from_=1, to=9999, textvariable=quantity_var, width=8)
        quantity_spin.pack(side="left", padx=6)
        total_label = ttk.Label(bottom, text="Итого: 0,00 ₽", font=("Calibri", 13, "bold"))
        total_label.pack(side="right", padx=8)

        def refresh() -> None:
            for iid in tree.get_children():
                tree.delete(iid)
            live_details = self.service.get_stock_item_details(list(self.cart))
            for stock_id in list(self.cart):
                if stock_id not in live_details:
                    self.cart.pop(stock_id, None)
                    self.cart_meta.pop(stock_id, None)
                else:
                    self.cart_meta[stock_id].update({
                        "product_name": live_details[stock_id]["product_name"],
                        "production": live_details[stock_id]["production"],
                        "variant": live_details[stock_id]["variant"],
                        "available_qty": live_details[stock_id]["available_qty"],
                        "unit_price": live_details[stock_id]["variant_price"],
                    })
            total = 0.0
            has_shortage = False
            for stock_id, qty in self.cart.items():
                meta = self.cart_meta[stock_id]
                line_total = qty * float(meta["unit_price"])
                total += line_total
                shortage = qty > int(meta["available_qty"])
                has_shortage = has_shortage or shortage
                tree.insert("", "end", iid=str(stock_id), values=(meta["product_name"], meta["production"],
                    meta["variant"], qty, meta["available_qty"], money(meta["unit_price"]), money(line_total)),
                    tags=("shortage",) if shortage else ())
            total_label.configure(text=f"Итого: {money(total)}")
            cart_buttons_state = "normal" if self.cart else "disabled"
            update_button.configure(state=cart_buttons_state)
            remove_button.configure(state=cart_buttons_state)
            checkout_button.configure(state="normal" if self.cart and not has_shortage else "disabled")

        def on_select(_event: Any = None) -> None:
            selection = tree.selection()
            if selection:
                quantity_var.set(str(self.cart.get(int(selection[0]), 1)))

        def update_quantity() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showwarning("Корзина", "Сначала выберите позицию.")
                return
            try:
                qty = int(quantity_var.get())
            except ValueError:
                messagebox.showwarning("Количество", "Введите положительное целое число.")
                return
            stock_id = int(selection[0])
            if qty <= 0:
                messagebox.showwarning("Количество", "Количество должно быть больше нуля.")
                return
            if qty > self.cart_meta[stock_id]["available_qty"]:
                messagebox.showwarning("Остаток", f"Доступно не более {self.cart_meta[stock_id]['available_qty']} шт.")
                return
            self.cart[stock_id] = qty
            refresh()

        def remove_line() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showwarning("Корзина", "Сначала выберите позицию.")
                return
            stock_id = int(selection[0])
            self.cart.pop(stock_id, None)
            self.cart_meta.pop(stock_id, None)
            refresh()

        update_button = ttk.Button(bottom, text="Изменить количество", command=update_quantity)
        update_button.pack(side="left", padx=5)
        remove_button = ttk.Button(bottom, text="Удалить позицию", command=remove_line)
        remove_button.pack(side="left", padx=5)

        checkout_area = ttk.Frame(body)
        checkout_area.pack(fill="x", pady=5)
        if self.service.role in {"manager", "admin"}:
            customers = self.service.get_customers()
            self.customer_lookup = {f"{c['full_name']} ({c['login']})": c["user_id"] for c in customers}
            self.customer_var = tk.StringVar(value=next(iter(self.customer_lookup), ""))
            ttk.Label(checkout_area, text="Клиент:").pack(side="left")
            ttk.Combobox(checkout_area, textvariable=self.customer_var, values=list(self.customer_lookup),
                         state="readonly", width=45).pack(side="left", padx=6)
        checkout_button = ttk.Button(checkout_area, text="Подтвердить заказ", style="Primary.TButton",
                                     command=lambda: checkout(), state="disabled")
        checkout_button.pack(side="right")
        tree.bind("<<TreeviewSelect>>", on_select)

        def checkout() -> None:
            if not self.cart:
                return
            customer_id = None
            if self.service.role in {"manager", "admin"}:
                customer_id = self.customer_lookup.get(self.customer_var.get())
                if customer_id is None:
                    messagebox.showwarning("Клиент", "Выберите клиента для нового заказа.")
                    return
            if not messagebox.askyesno("Подтверждение заказа", "Оформить заказ и списать товары с остатков?"):
                return
            try:
                _order_id, order_number = self.service.place_order(self.cart.copy(), customer_id)
            except Exception as exc:
                messagebox.showerror("Не удалось оформить заказ", str(exc))
                return
            self.cart.clear()
            self.cart_meta.clear()
            messagebox.showinfo("Заказ оформлен", f"Заказ №{order_number} успешно сохранён.")
            self.show_catalog()

        refresh()

    def show_orders(self) -> None:
        if self.service.role not in {"manager", "admin"}:
            messagebox.showerror("Доступ запрещён", "Просмотр всех заказов доступен менеджеру и администратору.")
            return
        self._clear()
        self._header("Заказы")
        self._navigation(self.root)
        body = ttk.Frame(self.root, padding=16)
        body.pack(fill="both", expand=True)
        columns = ("number", "date", "customer", "lines", "total")
        tree = ttk.Treeview(body, columns=columns, show="headings", height=18, selectmode="browse")
        for col, heading, width in (("number", "Номер", 100), ("date", "Дата", 120),
                                    ("customer", "Клиент", 300), ("lines", "Строк", 90), ("total", "Итого", 150)):
            tree.heading(col, text=heading)
            tree.column(col, width=width, anchor="w" if col == "customer" else "center")
        tree.pack(fill="both", expand=True)
        buttons = ttk.Frame(body, padding=(0, 10))
        buttons.pack(fill="x")

        def refresh() -> None:
            for iid in tree.get_children():
                tree.delete(iid)
            try:
                orders = self.service.list_orders()
            except Exception as exc:
                messagebox.showerror("Ошибка загрузки заказов", str(exc))
                return
            for order in orders:
                tree.insert("", "end", iid=str(order["order_id"]), values=(
                    f"№{order['order_number']}", display_date(order["order_date"]), order["customer_name"],
                    order["line_count"], money(order["total"])))

        def selected_id() -> int | None:
            selection = tree.selection()
            return int(selection[0]) if selection else None

        ttk.Button(buttons, text="Открыть состав", style="Primary.TButton",
                   command=lambda: self.open_order_details(selected_id(), refresh)).pack(side="left", padx=4)

        def delete_selected() -> None:
            oid = selected_id()
            if oid is None:
                messagebox.showwarning("Заказы", "Выберите заказ.")
                return
            if not messagebox.askyesno("Удаление заказа", "Удалить заказ? Количество товаров будет возвращено в остаток."):
                return
            try:
                self.service.delete_order(oid)
            except Exception as exc:
                messagebox.showerror("Ошибка удаления", str(exc))
                return
            refresh()
            messagebox.showinfo("Заказ удалён", "Заказ удалён, остатки восстановлены.")

        ttk.Button(buttons, text="Удалить заказ", command=delete_selected).pack(side="left", padx=4)
        ttk.Button(buttons, text="Обновить", command=refresh).pack(side="right", padx=4)
        refresh()

    def open_order_details(self, order_id: int | None, refresh_parent: Any = None) -> None:
        if order_id is None:
            messagebox.showwarning("Состав заказа", "Выберите заказ.")
            return
        try:
            details = self.service.get_order_details(order_id)
        except Exception as exc:
            messagebox.showerror("Состав заказа", str(exc))
            return
        win = tk.Toplevel(self.root)
        win.title(f"Состав заказа №{details['header']['order_number']}")
        win.geometry("850x530")
        win.transient(self.root)
        container = ttk.Frame(win, padding=14)
        container.pack(fill="both", expand=True)
        header = details["header"]
        ttk.Label(container, text=f"Заказ №{header['order_number']} · {header['customer_name']}",
                  style="Title.TLabel").pack(anchor="w")
        header_date_label = ttk.Label(container, text=f"Дата: {display_date(header['order_date'])}")
        header_date_label.pack(anchor="w", pady=(4, 10))
        if self.service.role == "admin":
            date_row = ttk.Frame(container)
            date_row.pack(fill="x", pady=(0, 10))
            date_var = tk.StringVar(value=display_date(header["order_date"]))
            ttk.Label(date_row, text="Изменить дату (ДД.ММ.ГГГГ):").pack(side="left")
            ttk.Entry(date_row, textvariable=date_var, width=15).pack(side="left", padx=6)

            def save_date() -> None:
                try:
                    self.service.update_order_date(order_id, date_var.get())
                except Exception as exc:
                    messagebox.showerror("Дата заказа", str(exc), parent=win)
                    return
                header_date_label.configure(text=f"Дата: {self._to_display_date(date_var.get())}")
                messagebox.showinfo("Дата изменена", "Дата заказа сохранена.", parent=win)
                if refresh_parent:
                    refresh_parent()

            ttk.Button(date_row, text="Сохранить дату", command=save_date).pack(side="left", padx=5)
        columns = ("product", "production", "variant", "quantity", "price", "sum")
        tree = ttk.Treeview(container, columns=columns, show="headings", height=12, selectmode="browse")
        heads = {"product": "Модель", "production": "Производство", "variant": "Вариант",
                 "quantity": "Количество", "price": "Цена за шт.", "sum": "Сумма"}
        for col in columns:
            tree.heading(col, text=heads[col])
            tree.column(col, width=145 if col in {"product", "production"} else 105, anchor="w" if col in {"product", "production"} else "center")
        tree.pack(fill="both", expand=True)
        total_label = ttk.Label(container, text=f"Итого: {money(details['total'])}", font=("Calibri", 13, "bold"))
        total_label.pack(anchor="e", pady=8)

        def reload_lines() -> None:
            for iid in tree.get_children():
                tree.delete(iid)
            try:
                fresh = self.service.get_order_details(order_id)
            except Exception as exc:
                messagebox.showerror("Обновление состава", str(exc), parent=win)
                return
            for line in fresh["items"]:
                tree.insert("", "end", iid=str(line["order_item_id"]), values=(
                    line["product_name"], line["production"], line["variant"], line["quantity"],
                    money(line["unit_price"]), money(line["line_total"])))
            total_label.configure(text=f"Итого: {money(fresh['total'])}")
            if refresh_parent:
                refresh_parent()

        reload_lines()
        if self.service.role == "admin":
            def delete_line() -> None:
                selection = tree.selection()
                if not selection:
                    messagebox.showwarning("Удаление строки", "Выберите строку заказа.", parent=win)
                    return
                item_id = int(selection[0])
                current = self.service.get_order_details(order_id)
                if len(current["items"]) == 1:
                    confirmed = messagebox.askyesno("Последняя строка заказа",
                        "Это последняя строка. Удалить весь заказ? Остатки будут восстановлены.", parent=win)
                    if not confirmed:
                        return
                    try:
                        self.service.delete_order_if_last_line(item_id)
                    except Exception as exc:
                        messagebox.showerror("Удаление заказа", str(exc), parent=win)
                        return
                    messagebox.showinfo("Заказ удалён", "Заказ удалён, остатки восстановлены.", parent=win)
                    win.destroy()
                    if refresh_parent:
                        refresh_parent()
                    self.refresh_catalog_if_visible()
                    return
                if not messagebox.askyesno("Удаление строки", "Удалить выбранную строку и вернуть количество в остаток?", parent=win):
                    return
                try:
                    self.service.delete_order_item(item_id)
                except Exception as exc:
                    messagebox.showerror("Удаление строки", str(exc), parent=win)
                    return
                reload_lines()
                self.refresh_catalog_if_visible()
            ttk.Button(container, text="Удалить выбранную строку", command=delete_line).pack(anchor="w")

    def refresh_catalog_if_visible(self) -> None:
        # The catalog screen is rebuilt on navigation; this helper is intentionally safe.
        if hasattr(self, "cards_frame") and self.cards_frame.winfo_exists():
            self.refresh_catalog()

    @staticmethod
    def _to_display_date(value: str) -> str:
        from datetime import date, datetime
        try:
            return datetime.strptime(value.strip(), "%d.%m.%Y").date().strftime("%d.%m.%Y")
        except ValueError:
            return date.fromisoformat(value.strip()).strftime("%d.%m.%Y")

    def show_analytics(self) -> None:
        if self.service.role not in {"manager", "admin"}:
            messagebox.showerror("Доступ запрещён", "Аналитика доступна менеджеру и администратору.")
            return
        try:
            from analytics.charts import show_analytics
            show_analytics(self.root, self.service.analytics_path)
        except Exception as exc:
            messagebox.showerror("Аналитика", f"Не удалось открыть аналитику: {exc}")


def run_app(service: ShopService | None = None) -> None:
    root = tk.Tk()
    ShopUI(root, service or ShopService())
    root.mainloop()

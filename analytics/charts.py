"""Tkinter/Matplotlib presentation for analytics results."""
from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Any

from .analysis import Analytics


def _table(parent: tk.Widget, columns: tuple[str, ...], headers: tuple[str, ...], rows: list[tuple[Any, ...]]) -> None:
    tree = ttk.Treeview(parent, columns=columns, show="headings", height=max(4, min(12, len(rows) + 1)))
    for key, header in zip(columns, headers):
        tree.heading(key, text=header)
        tree.column(key, width=150, anchor="center")
    tree.pack(fill="both", expand=True, padx=8, pady=8)
    for row in rows:
        tree.insert("", "end", values=row)


def show_analytics(parent: tk.Widget, db_path: str | Path) -> None:
    try:
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    except ImportError as exc:
        messagebox.showerror("Аналитика", "Для диаграмм установи зависимости из requirements.txt.\n" + str(exc), parent=parent)
        return

    analytics = Analytics(db_path)
    if not analytics.has_data():
        messagebox.showinfo("Аналитика", "Аналитическая база пока пуста. Импортируй CSV в raw_* таблицы и выполни python database.py migrate.", parent=parent)
        return
    data = analytics.all_metrics()
    window = tk.Toplevel(parent)
    window.title("Аналитика сайта · январь–март 2026")
    window.geometry("1000x720")
    window.transient(parent)
    notebook = ttk.Notebook(window)
    notebook.pack(fill="both", expand=True, padx=10, pady=10)

    overview = ttk.Frame(notebook, padding=12)
    notebook.add(overview, text="Сводка")
    summary = data["summary"]
    ttk.Label(overview, text=(f"Период: 01.01.2026–31.03.2026 · В расчётах заказов учитываются только completed\n"
        f"Сессии: {summary['sessions']} · Заказы: {summary['orders']} · Строки состава: {summary['order_items']} · Модели: {summary['models']}"),
        font=("Calibri", 12, "bold")).pack(anchor="w", pady=(0, 14))
    first = data["first_purchase"]
    avg = first["average_hours_within_7_days"]
    corr = data["correlation"]["correlation"]
    corr_text = "нет данных" if corr is None else f"{corr:.3f}"
    avg_text = "нет данных" if avg is None else f"{avg:.2f} ч"
    ttk.Label(overview, text=(f"Первая покупка в течение 7 суток: {first['buyers_within_7_days']} из {first['visitors']} посетителей "
        f"({first['conversion_within_7_days_percent']:.2f}%). Среднее время среди них: {avg_text}.\n"
        f"Корреляция скидки и количества строки (Pearson): {corr_text}; пар: {data['correlation']['pairs']}."),
        justify="left", wraplength=900).pack(anchor="w", pady=5)
    out = data["outliers"]
    if out["q1"] is not None:
        ttk.Label(overview, text=(f"Стоимость завершённых заказов: Q1={out['q1']:.2f} ₽; Q3={out['q3']:.2f} ₽; "
            f"IQR={out['iqr']:.2f} ₽; границы выбросов: {out['lower_fence']:.2f}–{out['upper_fence']:.2f} ₽; "
            f"выбросов: {len(out['outliers'])}."), wraplength=900).pack(anchor="w", pady=5)
    else:
        ttk.Label(overview, text="Недостаточно завершённых заказов для расчёта выбросов.").pack(anchor="w")

    def add_chart_tab(title: str, labels: list[str], values: list[float], ylabel: str,
                      *, percent: bool = False) -> None:
        frame = ttk.Frame(notebook, padding=10)
        notebook.add(frame, text=title)
        if not labels:
            ttk.Label(frame, text="Нет данных для построения диаграммы.").pack(pady=25)
            return
        fig = Figure(figsize=(8.5, 4.8), dpi=100)
        ax = fig.add_subplot(111)
        ax.bar(labels, values)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.tick_params(axis="x", labelrotation=15)
        if percent:
            ax.set_ylim(bottom=0, top=max(100, max(values) * 1.1))
        fig.tight_layout()
        chart = FigureCanvasTkAgg(fig, master=frame)
        chart.draw()
        chart.get_tk_widget().pack(fill="both", expand=True)

    conversion = data["conversion"]
    frame = ttk.Frame(notebook, padding=8)
    notebook.add(frame, text="Устройства")
    _table(frame, ("device", "visitors", "buyers", "conversion"),
           ("Устройство", "Посетители", "Покупатели", "Конверсия, %"),
           [(r["device_type"], r["visitors"], r["buyers"], f"{r['conversion_percent']:.2f}") for r in conversion])
    add_chart_tab("Конверсия по устройствам", [r["device_type"] for r in conversion],
                  [r["conversion_percent"] for r in conversion], "Конверсия, %", percent=True)

    retention = data["retention"]
    frame = ttk.Frame(notebook, padding=8)
    notebook.add(frame, text="Удержание")
    _table(frame, ("source", "cohort", "retained", "rate"),
           ("Канал первой сессии", "Когорта", "Вернулись в феврале", "Удержание, %"),
           [(r["traffic_source"], r["cohort_size"], r["retained"], f"{r['retention_percent']:.2f}") for r in retention])
    add_chart_tab("Удержание январской когорты", [r["traffic_source"] for r in retention],
                  [r["retention_percent"] for r in retention], "Удержание, %", percent=True)

    categories = data["categories"]
    frame = ttk.Frame(notebook, padding=8)
    notebook.add(frame, text="Категории")
    _table(frame, ("category", "quantity"), ("Категория", "Количество проданных единиц"),
           [(r["category"], r["quantity"]) for r in categories])
    add_chart_tab("Продажи по категориям", [r["category"] for r in categories],
                  [r["quantity"] for r in categories], "Количество")

    values = out["orders"]
    frame = ttk.Frame(notebook, padding=8)
    notebook.add(frame, text="Стоимость заказов")
    if values:
        fig = Figure(figsize=(8.5, 4.8), dpi=100)
        ax = fig.add_subplot(111)
        ax.hist(values, bins=min(15, max(5, len(values) // 5)))
        ax.set_title("Распределение стоимости завершённых заказов")
        ax.set_xlabel("Стоимость, ₽")
        ax.set_ylabel("Число заказов")
        if out["lower_fence"] is not None:
            ax.axvline(out["lower_fence"], linestyle="--", label="Нижняя граница")
            ax.axvline(out["upper_fence"], linestyle="--", label="Верхняя граница")
            ax.legend()
        fig.tight_layout()
        chart = FigureCanvasTkAgg(fig, master=frame)
        chart.draw()
        chart.get_tk_widget().pack(fill="both", expand=True)
        ttk.Label(frame, text=f"Обнаружено выбросов: {len(out['outliers'])}").pack(anchor="w")
    else:
        ttk.Label(frame, text="Нет завершённых заказов.").pack(pady=25)

"""Generate a reproducible DEMO replacement for the missing Order_items_analytics.csv.

The generated rows satisfy the task's 150 orders / 225 order lines / 31 models shape,
but prices and quantities are synthetic because the original source file was not supplied.
Run: python analytics/generate_order_items.py
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
IMPORT_DIR = BASE_DIR / "import_templates"
ORDERS_FILE = IMPORT_DIR / "Orders_analytics.csv"
MODELS_FILE = IMPORT_DIR / "Models_analytics.csv"
OUTPUT_FILE = IMPORT_DIR / "Order_items_analytics_GENERATED.csv"

PRICE_RANGES = {
    "Сумки": (2400, 7200),
    "Рюкзаки": (2800, 8500),
    "Кошельки": (650, 2600),
    "Ремни": (800, 3200),
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Не найден файл: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def generate(output_path: Path = OUTPUT_FILE, seed: int = 24024) -> int:
    orders = read_csv(ORDERS_FILE)
    models = read_csv(MODELS_FILE)
    if len(orders) != 150:
        raise ValueError(f"Ожидалось 150 заказов, найдено {len(orders)}.")
    if len(models) != 31:
        raise ValueError(f"Ожидалась 31 модель, найдено {len(models)}.")

    model_ids = [int(row["model_id"]) for row in models]
    if len(set(model_ids)) != 31:
        raise ValueError("В Models_analytics.csv повторяются model_id.")

    rng = random.Random(seed)
    order_ids = [int(row["order_id"]) for row in orders]
    if len(set(order_ids)) != 150:
        raise ValueError("В Orders_analytics.csv повторяются order_id.")

    # Every order receives at least one line; 75 selected orders receive a second.
    two_line_orders = set(rng.sample(order_ids, 75))
    rows: list[dict[str, int | float]] = []
    model_by_id = {int(row["model_id"]): row for row in models}

    for order_index, order_id in enumerate(order_ids):
        line_count = 2 if order_id in two_line_orders else 1
        for line_index in range(line_count):
            # Ensure that all 31 models appear at least once, then use weighted
            # category selection for the remaining rows.
            if len(rows) < len(model_ids):
                model_id = model_ids[len(rows)]
            else:
                category = rng.choices(
                    ["Сумки", "Рюкзаки", "Кошельки", "Ремни"],
                    weights=[35, 30, 20, 15], k=1
                )[0]
                eligible = [int(m["model_id"]) for m in models if m["category"] == category]
                model_id = rng.choice(eligible)

            category = model_by_id[model_id]["category"]
            low, high = PRICE_RANGES[category]
            price = rng.randrange(low // 50, high // 50 + 1) * 50
            quantity = rng.choices([1, 2, 3, 4], weights=[48, 32, 15, 5], k=1)[0]
            rows.append({
                "order_item_id": len(rows) + 1,
                "order_id": order_id,
                "model_id": model_id,
                "quantity": quantity,
                "unit_price": price,
            })

    if len(rows) != 225:
        raise AssertionError(f"Генератор создал {len(rows)} строк вместо 225.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["order_item_id", "order_id", "model_id", "quantity", "unit_price"],
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Создание синтетической замены Order_items_analytics.csv")
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE, help="Путь выходного CSV")
    parser.add_argument("--seed", type=int, default=24024, help="Seed для воспроизводимой генерации")
    args = parser.parse_args()
    count = generate(args.output, args.seed)
    print(f"Создано строк: {count}")
    print(f"Файл: {args.output}")
    print("ВНИМАНИЕ: данные количества и цены синтетические, не исходные данные задания.")


if __name__ == "__main__":
    main()

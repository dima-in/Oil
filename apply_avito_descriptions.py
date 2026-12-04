"""Publish the edited seller descriptions once without resetting later CRM edits."""
import json
from pathlib import Path

from shop import card_key, ensure_products_schema
from UseDatabase import UseDatabase, config


def apply():
    descriptions = json.loads(Path(__file__).with_name('data').joinpath('avito_descriptions.json').read_text(encoding='utf-8'))
    ensure_products_schema()
    with UseDatabase(config, use_override=False) as cursor:
        cursor.execute("CREATE TABLE IF NOT EXISTS oil_data_migrations (name VARCHAR(100) PRIMARY KEY)")
        cursor.execute("INSERT IGNORE INTO oil_data_migrations(name) VALUES ('avito_descriptions_20261204')")
        if not cursor.rowcount:
            return
        cursor.executemany("UPDATE shop_products SET description=%s WHERE product_key=%s",
                           [(description, card_key(name)) for name, description in descriptions.items()])


if __name__ == '__main__':
    apply()

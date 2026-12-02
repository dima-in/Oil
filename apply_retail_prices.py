"""One-time correction of the shared CRM/storefront price list."""
from Database import create_tables_sync
from UseDatabase import UseDatabase, config
from crm import _norm_name


PRICES = {
    'подсолнечное': {250: 750, 500: 1350, 1000: 2430},
    'рыжиковое': {250: 1160, 500: 2080, 1000: 3740},
    'горчичное': {250: 900, 500: 1620, 1000: 2910},
    'льняное': {250: 870, 500: 1560, 1000: 2800},
    'кокосовое': {200: 810},
    'кунжут нешлифованный': {100: 430, 250: 880, 500: 1580, 1000: 2840},
    'конопляное': {100: 640, 250: 1280, 500: 2300, 1000: 4140},
    'расторопши': {100: 1020, 250: 2030, 500: 3650, 1000: 6570},
    'тыквы штирийской': {100: 1040, 250: 2070, 500: 3720, 1000: 6690},
    'миндальное': {100: 880, 250: 1760, 500: 3160, 1000: 5680},
    'кедровое': {100: 1040, 250: 2070, 500: 3720, 1000: 6690},
    'черного тмина': {50: 920, 100: 1610, 250: 3220, 500: 5790, 1000: 10420},
    'облепиховое': {50: 1970, 100: 3430, 200: 6170},
    'амарантовое': {50: 2780, 100: 4840, 250: 10890, 500: 19600},
}


def apply():
    create_tables_sync()
    with UseDatabase(config, use_override=False) as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS oil_data_migrations (name VARCHAR(100) PRIMARY KEY)")
        cur.execute("INSERT IGNORE INTO oil_data_migrations(name) VALUES ('retail_prices_20261202')")
        if not cur.rowcount:
            return
        cur.execute("SELECT id, oil_name, volume FROM price_list ORDER BY id FOR UPDATE")
        ids, spelling = {}, {}
        for row_id, raw, volume in cur.fetchall():
            key = _norm_name(raw)
            ids.setdefault((key, volume), []).append(row_id)
            spelling.setdefault(key, raw)
        for name, variants in PRICES.items():
            for ml, price in variants.items():
                matched = ids.get((name, ml))
                if matched:
                    cur.executemany("UPDATE price_list SET price=%s WHERE id=%s", [(price, i) for i in matched])
                else:
                    cur.execute("INSERT INTO price_list(oil_name,volume,price) VALUES (%s,%s,%s)",
                                (spelling.get(name, name), ml, price))


def retire_unlisted():
    sheet_oils = set(PRICES) | {'кунжут черный', 'грецкого ореха'}
    with UseDatabase(config, use_override=False) as cur:
        cur.execute("INSERT IGNORE INTO oil_data_migrations(name) VALUES ('retail_prices_20261202_blank_cells')")
        if not cur.rowcount:
            return
        cur.execute("SELECT id,oil_name,volume FROM price_list WHERE price>0 FOR UPDATE")
        obsolete = [(i,) for i, raw, ml in cur.fetchall()
                    if _norm_name(raw) in sheet_oils and ml not in PRICES.get(_norm_name(raw), {})]
        if obsolete:
            cur.executemany("UPDATE price_list SET price=0 WHERE id=%s", obsolete)
        print(f'Retired {len(obsolete)} unlisted price rows')


if __name__ == '__main__':
    apply()
    retire_unlisted()

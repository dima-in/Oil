from decimal import Decimal


class SeedStockError(ValueError):
    pass


def schema(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS seed_layers (
        id BIGINT AUTO_INCREMENT PRIMARY KEY, material VARCHAR(100) NOT NULL,
        oil_name VARCHAR(255) NOT NULL, remaining DECIMAL(12,3) NOT NULL,
        price DECIMAL(12,2) NOT NULL, receipt BIGINT UNIQUE, INDEX(oil_name,id), INDEX(material))""")
    cur.execute("""CREATE TABLE IF NOT EXISTS seed_usage (
        batch_id BIGINT NOT NULL, layer_id BIGINT NOT NULL, kg DECIMAL(12,3) NOT NULL,
        PRIMARY KEY(batch_id,layer_id))""")


def allocate(layers, weight):
    left = Decimal(str(weight))
    if not left.is_finite() or left <= 0 or left != round(left, 3):
        raise SeedStockError('Вес отжима должен быть положительным, с точностью до грамма')
    result = []
    for layer, material, remaining, price in layers:
        take = min(left, remaining)
        if take:
            result.append((layer, material, take, price))
            left -= take
        if not left:
            return result
    raise SeedStockError('Недостаточно семян на складе для этого отжима')


def refresh(cur, oil):
    cur.execute("""SELECT price FROM seed_layers WHERE oil_name=%s
        ORDER BY (remaining>0) DESC, IF(remaining>0,id,-id) LIMIT 1 FOR UPDATE""", (oil,))
    row = cur.fetchone()
    if row:
        cur.execute("UPDATE production_profiles SET seed_price_per_kg=%s WHERE oil_name=%s", (row[0], oil))

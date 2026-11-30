"""YooKassa redirect checkout for pickup orders."""
import base64
import json
import os
import re
from decimal import Decimal
from urllib.request import Request, urlopen
from uuid import uuid4

from UseDatabase import UseDatabase, config


def enabled():
    return bool(os.getenv('YOOKASSA_SHOP_ID') and os.getenv('YOOKASSA_SECRET_KEY'))


def _api(path, payload=None, key=None):
    credentials = os.environ['YOOKASSA_SHOP_ID'] + ':' + os.environ['YOOKASSA_SECRET_KEY']
    headers = {'Authorization': 'Basic ' + base64.b64encode(credentials.encode()).decode(),
               'Content-Type': 'application/json'}
    if key:
        headers['Idempotence-Key'] = key
    req = Request('https://api.yookassa.ru/v3/payments' + path,
                  data=json.dumps(payload).encode() if payload else None, headers=headers)
    with urlopen(req, timeout=10) as response:
        return json.load(response)


def create(order_id, total):
    key = str(uuid4())
    amount = format(Decimal(str(total)), '.2f')
    with UseDatabase(config) as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS shop_payments (
            token CHAR(36) PRIMARY KEY, order_id INT NOT NULL UNIQUE, amount DECIMAL(12,2) NOT NULL,
            paid BOOLEAN NOT NULL DEFAULT FALSE)""")
        cur.execute("INSERT INTO shop_payments(token,order_id,amount) VALUES (%s,%s,%s)", (key, order_id, amount))
    payment = _api('', {'amount': {'value': amount, 'currency': 'RUB'}, 'capture': True,
                        'confirmation': {'type': 'redirect', 'return_url': 'https://vyzhimalnya.ru/'},
                        'description': f'Заказ №{order_id}, самовывоз',
                        'metadata': {'oil_checkout': key}}, key)
    return payment['confirmation']['confirmation_url']


def confirm(payload):
    payment_id = (payload.get('object') or {}).get('id')
    if not enabled() or payload.get('event') != 'payment.succeeded' or not re.fullmatch(
            r'[0-9a-fA-F-]{36}', str(payment_id)):
        return
    payment = _api('/' + payment_id)
    key = (payment.get('metadata') or {}).get('oil_checkout')
    if not key or payment['status'] != 'succeeded' or not payment['paid'] or payment['amount']['currency'] != 'RUB':
        return
    with UseDatabase(config, use_override=False) as cur:
        cur.execute("SELECT order_id,amount,paid FROM shop_payments WHERE token=%s FOR UPDATE", (key,))
        row = cur.fetchone()
        if not row or row[2] or row[1] != Decimal(payment['amount']['value']):
            return
        cur.execute("UPDATE shop_payments SET paid=TRUE WHERE token=%s", (key,))
        cur.execute("UPDATE orders SET status=1 WHERE id=%s AND status IN (0,7)", (row[0],))
        cur.execute("INSERT INTO statuses_list(order_id,order_status,name,datetime) VALUES (%s,1,%s,NOW())",
                    (row[0], 'Оплачено через ЮKassa'))

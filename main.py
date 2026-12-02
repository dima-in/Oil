import logging
import math
from datetime import date, datetime, timedelta
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from starlette.responses import RedirectResponse
from starlette.staticfiles import StaticFiles

import assistant
import auth
import crm
import order_import
import reviews
import shop
from auth import get_current_user
from Catalog import add_price_data_to_table, get_oil_catalog, load_pricelist_from_pdf
from Customer import Customer
from Database import (
    add_expense_entry,
    add_price_item,
    add_production_batch,
    clear_price_list,
    delete_production_profile,
    create_tables,
    delete_expense_entry,
    delete_order_dy_id,
    delete_price,
    delete_production_batch,
    get_batch_counts_by_date,
    get_all_prices,
    get_batch_analytics,
    get_customer_by_phone,
    list_expense_entries,
    list_production_profiles,
    list_production_batches,
    get_price_item,
    get_profit_summary,
    get_status_name,
    insert_statuses_to_database,
    is_id_exist,
    save_customer,
    save_order,
    save_order_details,
    save_status,
    select_all_orders,
    select_all_orders_for_api,
    update_price_item,
    upsert_production_profile,
    UseDatabase,
    config,
)
from mysql.connector import Error as DatabaseError
from OilOrder import OilOrder
from OrderItem import OrderItem
from sql_safety import validate_sql_query

log = logging.getLogger('oilpress')


def execute_safe_sql(query: str, params: tuple = None):
    """Execute a validated read-only query and return plain tuple rows."""
    if not validate_sql_query(query):
        raise ValueError("Only a single read-only SELECT query is allowed")
    try:
        with UseDatabase(config) as cursor:
            if params is None:
                cursor.execute(query)
            else:
                cursor.execute(query, params)
            return cursor.fetchall()
    except DatabaseError as exc:
        raise RuntimeError("Database query failed") from exc


def get_database_schema():
    """Return the static database schema used as context for analytics SQL."""
    return {
        'customers': {
            'columns': ['id', 'name', 'surname', 'phone', 'address'],
        },
        'orders': {
            'columns': ['id', 'customer_id', 'date', 'shipping_date', 'total_price', 'status'],
        },
        'order_details': {
            'columns': ['id', 'order_id', 'oil_name', 'volume', 'count', 'price'],
        },
        'price_list': {
            'columns': ['id', 'oil_name', 'volume', 'price'],
        },
        'expense_entries': {
            'columns': [
                'id', 'expense_date', 'item_name', 'weight_kg', 'price_per_kg',
                'goods_total', 'delivery_cost', 'carsharing_cost', 'note',
            ],
        },
        'production_batches': {
            'columns': [
                'id', 'batch_date', 'oil_name', 'seed_weight_kg', 'seed_price_per_kg',
                'yield_percent', 'output_volume_ml', 'labor_cost', 'packaging_cost',
                'other_cost', 'note',
            ],
        },
        'production_profiles': {
            'columns': ['id', 'oil_name', 'batch_seed_weight_kg', 'yield_percent', 'daily_batch_limit', 'note'],
        },
        'order_statuses': {
            'columns': ['id', 'name'],
        },
        'statuses_list': {
            'columns': ['id', 'order_id', 'order_status', 'name', 'datetime'],
        },
        'relationships': [
            {'from': 'orders.status', 'to': 'order_statuses.id'},
            {'from': 'orders.customer_id', 'to': 'customers.id'},
            {'from': 'order_details.order_id', 'to': 'orders.id'},
        ],
    }


def generate_sql_from_question(question: str) -> str:
    """Generate and validate one read-only SQL query for a natural-language question."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must be a non-empty string")

    schema = get_database_schema()
    prompt = (
        "You translate the user's question into exactly one MySQL SELECT query. "
        "Use only the tables and columns in the schema. Do not include markdown, "
        "comments, parameters, or a trailing semicolon. The query must be read-only.\n\n"
        f"Database schema: {schema}\n\nUser question: {question.strip()}"
    )
    payload = {
        "model": os.getenv("OIL_SQL_MODEL", "auto"),
        "messages": [
            {"role": "system", "content": "Return only SQL."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
    }
    headers = {"Content-Type": "application/json"}
    # Reuse the same LLM gateway as the deployed assistant (novpnai.ru via OPENROUTER_API_KEY).
    api_key = os.getenv("OPENROUTER_API_KEY")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    response = requests.post(
        os.getenv("OIL_LLM_URL") or "https://novpnai.ru/v1/chat/completions",
        json=payload,
        headers=headers,
        timeout=60,
    )
    if hasattr(response, "raise_for_status"):
        response.raise_for_status()
    data = response.json()
    try:
        raw_sql = data["choices"][0]["message"]["content"]
        if not isinstance(raw_sql, str):
            raise TypeError("SQL content must be text")
        sql_query = raw_sql.strip()
        if sql_query.startswith("```") and sql_query.endswith("```"):
            sql_query = sql_query[3:-3].strip()
            if sql_query.lower().startswith("sql"):
                sql_query = sql_query[3:].lstrip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("LLM response did not contain SQL") from exc

    if not validate_sql_query(sql_query):
        raise ValueError("LLM returned an unsafe or invalid SQL query")
    return sql_query


from fastapi.responses import JSONResponse
from seed_fifo import SeedStockError

app = FastAPI()


@app.exception_handler(SeedStockError)
async def seed_stock_error(request, error):
    return JSONResponse(status_code=400, content={'detail': str(error)})

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory='templates')
app.add_middleware(auth.DemoDatabaseMiddleware)
app.include_router(auth.router)
app.include_router(crm.router)
app.include_router(assistant.router)
app.include_router(order_import.router)
app.include_router(reviews.router)
app.include_router(shop.router)
app.include_router(shop.admin_router)


@app.on_event('startup')
def prepare_database():
    # Схема досоздаётся и лениво при первом обращении, поэтому недоступная на старте
    # база не роняет приложение — только пишем в лог.
    try:
        auth.ensure_auth_schema()
        crm.ensure_crm_schema()
        assistant.ensure_assistant_schema()
        reviews.ensure_reviews_schema()
        shop.ensure_products_schema()
    except Exception as error:  # noqa: BLE001
        log.warning('database is not ready at startup: %s', error)
    reviews.start_background_sync()


def get_current_username(user: dict = Depends(get_current_user)):
    return user['username']


def parse_date_or_none(value: Optional[str]):
    if not value:
        return None
    return datetime.strptime(value, '%Y-%m-%d').date()


def default_analytics_range():
    today = date.today()
    start = today.replace(day=1)
    return start, today


def get_customer_analytics(start_date=None, end_date=None):
    """
    Возвращает аналитику по клиентам: выручка, количество заказов.
    Использует только существующие колонки из schema ground truth.
    """
    from Database import UseDatabase
    
    db_config = {
        'host': os.getenv('DB_HOST', 'localhost'),
        'user': os.getenv('DB_USER', 'root'),
        'password': os.getenv('DB_PASSWORD', ''),
        'database': os.getenv('DB_NAME', 'oil_press_db'),
    }
    
    query = """
        SELECT 
            c.id,
            c.name,
            c.surname,
            COUNT(DISTINCT o.id) as orders_count,
            COALESCE(SUM(od.price * od.count), 0) as total_revenue
        FROM customers c
        LEFT JOIN orders o ON c.id = o.customer_id
        LEFT JOIN order_details od ON o.id = od.order_id
    """
    
    params = []
    if start_date or end_date:
        query += " WHERE 1=1"
        if start_date:
            query += " AND o.date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND o.date <= %s"
            params.append(end_date)
    
    query += " GROUP BY c.id, c.name, c.surname ORDER BY total_revenue DESC"
    
    with UseDatabase(db_config) as cursor:
        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()
    
    return [
        {
            'id': row[0],
            'name': row[1],
            'surname': row[2],
            'orders_count': row[3],
            'total_revenue': float(row[4]),
        }
        for row in rows
    ]


def get_product_analytics(start_date=None, end_date=None):
    """
    Возвращает аналитику по товарам: проданные единицы, выручка.
    Использует только существующие колонки из schema ground truth.
    """
    from Database import UseDatabase
    
    db_config = {
        'host': os.getenv('DB_HOST', 'localhost'),
        'user': os.getenv('DB_USER', 'root'),
        'password': os.getenv('DB_PASSWORD', ''),
        'database': os.getenv('DB_NAME', 'oil_press_db'),
    }
    
    query = """
        SELECT 
            od.oil_name,
            od.volume,
            SUM(od.count) as units_sold,
            SUM(od.price * od.count) as total_revenue
        FROM order_details od
        JOIN orders o ON od.order_id = o.id
    """
    
    params = []
    if start_date or end_date:
        query += " WHERE 1=1"
        if start_date:
            query += " AND o.date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND o.date <= %s"
            params.append(end_date)
    
    query += " GROUP BY od.oil_name, od.volume ORDER BY total_revenue DESC"
    
    with UseDatabase(db_config) as cursor:
        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()
    
    return [
        {
            'oil_name': row[0],
            'volume': row[1],
            'units_sold': int(row[2]),
            'total_revenue': float(row[3]),
        }
        for row in rows
    ]


def get_summary_analytics(start_date=None, end_date=None):
    """
    Возвращает общую аналитику: суммарная выручка, количество заказов.
    Использует только существующие колонки из schema ground truth.
    """
    from Database import UseDatabase
    
    db_config = {
        'host': os.getenv('DB_HOST', 'localhost'),
        'user': os.getenv('DB_USER', 'root'),
        'password': os.getenv('DB_PASSWORD', ''),
        'database': os.getenv('DB_NAME', 'oil_press_db'),
    }
    
    query = """
        SELECT 
            COUNT(DISTINCT o.id) as total_orders,
            COALESCE(SUM(od.price * od.count), 0) as total_revenue
        FROM orders o
        LEFT JOIN order_details od ON o.id = od.order_id
    """
    
    params = []
    if start_date or end_date:
        query += " WHERE 1=1"
        if start_date:
            query += " AND o.date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND o.date <= %s"
            params.append(end_date)
    
    with UseDatabase(db_config) as cursor:
        cursor.execute(query, tuple(params))
        row = cursor.fetchone()
    
    return {
        'total_orders': row[0] if row else 0,
        'total_revenue': float(row[1]) if row else 0.0,
    }


def _schedule_batch_dates(batch_count, target_date, daily_batch_limit, occupied_counts):
    if batch_count <= 0:
        return []

    planned_dates = []
    cursor_date = target_date
    used_counts = dict(occupied_counts)

    while len(planned_dates) < batch_count:
        key = cursor_date.isoformat()
        used_today = used_counts.get(key, 0)
        free_slots = max(daily_batch_limit - used_today, 0)

        if free_slots > 0:
            to_assign = min(free_slots, batch_count - len(planned_dates))
            planned_dates.extend([key] * to_assign)
            used_counts[key] = used_today + to_assign

        cursor_date -= timedelta(days=1)

    return sorted(planned_dates)


def _build_order_production_plan(order_items, shipping_date, profiles_by_oil, occupied_counts):
    grouped = {}
    for item in order_items:
        plan_item = grouped.setdefault(item['oil_name'], {
            'oil_name': item['oil_name'],
            'total_volume_ml': 0,
            'bottles': [],
        })
        plan_item['total_volume_ml'] += int(item['volume']) * int(item['count'])
        plan_item['bottles'].append({
            'volume': int(item['volume']),
            'count': int(item['count']),
        })

    plan = []
    planning_counts = dict(occupied_counts)
    target_date = shipping_date or date.today()

    for oil_name in sorted(grouped.keys()):
        item = grouped[oil_name]
        profile = profiles_by_oil.get(crm._norm_name(oil_name))
        bottles = sorted(item['bottles'], key=lambda bottle: bottle['volume'])
        profile_ready = bool(
            profile
            and float(profile.get('batch_seed_weight_kg', 0) or 0) > 0
            and float(profile.get('yield_percent', 0) or 0) > 0
        )

        output_per_batch_ml = 0
        batches_needed = 0
        suggested_dates = []
        daily_batch_limit = int(profile.get('daily_batch_limit', 3) or 3) if profile else 3

        if profile_ready:
            output_per_batch_ml = float(profile['batch_seed_weight_kg']) * float(profile['yield_percent']) * 10
            if output_per_batch_ml > 0:
                batches_needed = math.ceil(item['total_volume_ml'] / output_per_batch_ml)
                suggested_dates = _schedule_batch_dates(
                    batches_needed,
                    target_date,
                    daily_batch_limit,
                    planning_counts,
                )
                for scheduled_date in suggested_dates:
                    planning_counts[scheduled_date] = planning_counts.get(scheduled_date, 0) + 1

        plan.append({
            'oil_name': oil_name,
            'total_volume_ml': item['total_volume_ml'],
            'bottles': bottles,
            'profile_id': profile.get('id') if profile else None,
            'profile_ready': profile_ready,
            'batch_seed_weight_kg': float(profile.get('batch_seed_weight_kg', 0) or 0) if profile else 0,
            'yield_percent': float(profile.get('yield_percent', 0) or 0) if profile else 0,
            'output_per_batch_ml': output_per_batch_ml,
            'batches_needed': batches_needed,
            'daily_batch_limit': daily_batch_limit,
            'suggested_dates': suggested_dates,
        })

    return plan


@app.post('/create-order')
async def create_order(request: Request, current_username: str = Depends(get_current_username)):
    await create_tables()
    await insert_statuses_to_database()
    add_price_data_to_table()
    form_data = await request.form()

    order_date = datetime.now()
    name = form_data.get('name')
    surname = form_data.get('surname')
    phone = form_data.get('phone')
    address = form_data.get('address')
    order_status = int(form_data.get('status'))
    products = form_data.get('selected_products')
    shipping_date = datetime.strptime(form_data.get('shipping_date'), '%Y-%m-%d')

    existing_customer = await get_customer_by_phone(phone)
    if existing_customer is None:
        customer_id = await save_customer(address, name, phone, surname)
    else:
        customer_id = existing_customer[0]

    customer = Customer(id=customer_id, name=name, surname=surname, phone=phone, address=address)
    order = OilOrder(customer, data=order_date, shipping_date=shipping_date)

    profiles = crm.order_profiles()
    for product in products.split(','):
        oil_name, volume, price, count = product.split('_')
        price_item = get_price_item(oil_name, int(volume.replace('мл', '')))
        order_item = OrderItem(
            oil_name=oil_name,
            volume=int(volume.replace('мл', '')),
            count=int(count.replace('x ', '')),
            price=float(price.replace('руб', '')),
            **crm.order_seed_fields(profiles, oil_name, int(volume.replace('мл', '')), price_item),
        )
        order.add_bottle(order_item)

    order_id = await save_order(customer_id, order_date, order, shipping_date, order_status)

    for product in order.order_details:
        await save_order_details(order_id, product)

    status_name = await get_status_name(order_status)
    await save_status(order_id, order_status, status_name)

    oil_catalog = get_oil_catalog()
    context = {"request": request, 'title': "Начальная страница", 'oil_catalog': oil_catalog}
    return templates.TemplateResponse('inputdata.html', context)


@app.get("/users/me")
def read_current_user(username: str = Depends(get_current_username)):
    return {"username": username}


@app.get('/view-all-orders')
async def show_orders(request: Request, current_username: str = Depends(get_current_username)):
    order = select_all_orders()
    context = {'request': request, 'title': "Начальная страница", 'order': order}
    return templates.TemplateResponse('viewallorder.html', context)


@app.get('/view-orders', dependencies=[Depends(get_current_username)])
def show_orders_public(request: Request):
    order = select_all_orders()
    context = {'request': request, 'title': "Начальная страница", 'order': order}
    return templates.TemplateResponse('vieworder.html', context)


@app.post('/delete-order', dependencies=[Depends(get_current_username)])
async def delite_order(request: Request):
    form_data = await request.form()
    order_id = int(form_data.get('id_to_delete'))
    if is_id_exist(order_id):
        delete_order_dy_id(order_id)
    return RedirectResponse("/view-all-orders", status_code=303)


@app.get('/admin/pricelist')
def admin_pricelist(request: Request, current_username: str = Depends(get_current_username)):
    prices = get_all_prices()
    context = {
        'request': request,
        'title': "Управление прайс-листом",
        'prices': prices
    }
    return templates.TemplateResponse('admin_pricelist.html', context)


@app.post('/admin/pricelist/update')
async def admin_update_price(request: Request, current_username: str = Depends(get_current_username)):
    form_data = await request.form()
    price_id = int(form_data.get('price_id'))
    new_price = float(form_data.get('new_price'))
    item = get_price_item(form_data.get('oil_name'), int(form_data.get('volume')))
    update_price_item(
        price_id,
        form_data.get('oil_name'),
        int(form_data.get('volume')),
        new_price,
        float(item['seed_weight_kg']) if item else 0,
        float(item['seed_price_per_kg']) if item else 0,
    )
    return RedirectResponse("/admin/pricelist", status_code=303)


@app.post('/admin/pricelist/delete')
async def admin_delete_price(request: Request, current_username: str = Depends(get_current_username)):
    form_data = await request.form()
    price_id = int(form_data.get('price_id'))
    delete_price(price_id)
    return RedirectResponse("/admin/pricelist", status_code=303)


@app.post('/admin/pricelist/add')
async def admin_add_price(request: Request, current_username: str = Depends(get_current_username)):
    form_data = await request.form()
    add_price_item(
        form_data.get('oil_name'),
        int(form_data.get('volume')),
        float(form_data.get('price')),
        float(form_data.get('seed_weight_kg', 0) or 0),
        float(form_data.get('seed_price_per_kg', 0) or 0),
    )
    return RedirectResponse("/admin/pricelist", status_code=303)


@app.post('/admin/pricelist/clear')
async def admin_clear_pricelist(request: Request, current_username: str = Depends(get_current_username)):
    clear_price_list()
    return RedirectResponse("/admin/pricelist", status_code=303)


@app.get('/admin/upload-pricelist')
def admin_upload_pricelist(request: Request, current_username: str = Depends(get_current_username)):
    context = {
        'request': request,
        'title': "Загрузка прайс-листа"
    }
    return templates.TemplateResponse('admin_upload.html', context)


@app.post('/admin/upload-pricelist')
async def admin_process_upload(request: Request, current_username: str = Depends(get_current_username)):
    try:
        form_data = await request.form()
        pdf_file = form_data.get('pdf_file')

        if pdf_file and pdf_file.filename:
            file_contents = await pdf_file.read()
            filename = Path(pdf_file.filename).name.replace(' ', '_')
            with open('tmp/' + filename, 'wb') as temp_file:
                temp_file.write(file_contents)

            loaded_count = load_pricelist_from_pdf('tmp/' + filename)

            context = {
                'request': request,
                'title': "Загрузка завершена",
                'message': f"Прайс-лист успешно загружен: {loaded_count} позиций."
            }
            return templates.TemplateResponse('admin_upload.html', context)

        context = {
            'request': request,
            'title': "Ошибка загрузки",
            'error': "Файл не выбран"
        }
        return templates.TemplateResponse('admin_upload.html', context, status_code=400)
    except Exception as error:
        context = {
            'request': request,
            'title': "Ошибка загрузки",
            'error': str(error)
        }
        return templates.TemplateResponse('admin_upload.html', context, status_code=500)


@app.get('/api/catalog')
async def api_get_catalog():
    await create_tables()
    catalog = get_oil_catalog()
    return [{"oil_name": item[0], "volume": item[1], "price": item[2]} for item in catalog]


@app.post('/api/analytics/assistant')
def analytics_assistant(question: str = Body(..., embed=True), username: str = Depends(get_current_username)):
    """
    Ассистент-аналитик (text-to-SQL). По вопросу на естественном языке строит read-only
    SQL по реальной схеме БД, безопасно выполняет его (только SELECT) и формулирует ответ.
    Видит всю базу на чтение, а не фиксированный набор метрик.
    """
    openrouter_api_key = os.getenv('OPENROUTER_API_KEY')
    if not openrouter_api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail='OPENROUTER_API_KEY not configured'
        )

    # 1) Естественный язык -> проверенный read-only SELECT (грунтовка по get_database_schema()).
    try:
        sql_query = generate_sql_from_question(question)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='Не удалось построить безопасный SQL-запрос под этот вопрос. Переформулируйте.'
        )

    # 2) Безопасное выполнение (validate_sql_query внутри execute_safe_sql гарантирует SELECT-only).
    try:
        rows = execute_safe_sql(sql_query)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f'Ошибка выполнения запроса: {exc}'
        )

    max_rows = 50
    capped_rows = [list(row) for row in rows[:max_rows]]

    # 3) Человекочитаемый ответ строго на основе фактического результата запроса.
    phrasing_prompt = (
        'Ты — бизнес-аналитик компании по производству масел. Ответь на вопрос владельца '
        'КРАТКО и по делу, на русском, ТОЛЬКО на основе результата SQL-запроса ниже. '
        'Не выдумывай данных. Если результат пуст — так и скажи.\n\n'
        f'Вопрос: {question}\n'
        f'SQL: {sql_query}\n'
        f'Результат (до {max_rows} строк, кортежи значений): {capped_rows}'
    )
    try:
        response = requests.post(
            os.getenv('OIL_LLM_URL') or 'https://novpnai.ru/v1/chat/completions',
            headers={
                'Authorization': f'Bearer {openrouter_api_key}',
                'Content-Type': 'application/json'
            },
            json={
                'model': os.getenv('OIL_SQL_MODEL', 'auto'),
                'messages': [
                    {'role': 'system', 'content': 'Отвечай кратко, по делу, на русском.'},
                    {'role': 'user', 'content': phrasing_prompt}
                ]
            },
            timeout=90
        )
        response.raise_for_status()
        answer = response.json()['choices'][0]['message']['content']
    except requests.exceptions.RequestException as api_error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f'LLM API error: {str(api_error)}'
        )

    return {'answer': answer, 'sql': sql_query, 'rows_count': len(rows)}


@app.get('/api/analytics/customers', dependencies=[Depends(get_current_username)])
def get_customer_analytics(start_date: Optional[str] = None, end_date: Optional[str] = None):
    """
    Возвращает аналитику по клиентам: выручка, количество заказов.
    Использует только существующие колонки из schema ground truth.
    """
    from Database import UseDatabase, config
    
    query = """
        SELECT 
            c.id,
            c.name,
            c.surname,
            COUNT(DISTINCT o.id) as orders_count,
            COALESCE(SUM(od.price * od.count), 0) as total_revenue
        FROM customers c
        LEFT JOIN orders o ON c.id = o.customer_id
        LEFT JOIN order_details od ON o.id = od.order_id
    """
    
    params = []
    if start_date or end_date:
        query += " WHERE 1=1"
        if start_date:
            query += " AND o.date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND o.date <= %s"
            params.append(end_date)
    
    query += " GROUP BY c.id, c.name, c.surname ORDER BY total_revenue DESC"
    
    with UseDatabase(config) as cursor:
        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()
    
    return [
        {
            'id': row[0],
            'name': row[1],
            'surname': row[2],
            'orders_count': row[3],
            'total_revenue': float(row[4]),
        }
        for row in rows
    ]


@app.get('/api/analytics/products', dependencies=[Depends(get_current_username)])
def get_product_analytics(start_date: Optional[str] = None, end_date: Optional[str] = None):
    """
    Возвращает аналитику по товарам: проданные единицы, выручка.
    Использует только существующие колонки из schema ground truth.
    """
    from Database import UseDatabase, config
    
    query = """
        SELECT 
            od.oil_name,
            od.volume,
            SUM(od.count) as units_sold,
            SUM(od.price * od.count) as total_revenue
        FROM order_details od
        JOIN orders o ON od.order_id = o.id
    """
    
    params = []
    if start_date or end_date:
        query += " WHERE 1=1"
        if start_date:
            query += " AND o.date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND o.date <= %s"
            params.append(end_date)
    
    query += " GROUP BY od.oil_name, od.volume ORDER BY total_revenue DESC"
    
    with UseDatabase(config) as cursor:
        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()
    
    return [
        {
            'oil_name': row[0],
            'volume': row[1],
            'units_sold': int(row[2]),
            'total_revenue': float(row[3]),
        }
        for row in rows
    ]


@app.get('/api/analytics/summary', dependencies=[Depends(get_current_username)])
def get_summary_analytics(start_date: Optional[str] = None, end_date: Optional[str] = None):
    """
    Возвращает общую аналитику: суммарная выручка, количество заказов.
    Использует только существующие колонки из schema ground truth.
    """
    from Database import UseDatabase, config
    
    query = """
        SELECT 
            COUNT(DISTINCT o.id) as total_orders,
            COALESCE(SUM(od.price * od.count), 0) as total_revenue
        FROM orders o
        LEFT JOIN order_details od ON o.id = od.order_id
    """
    
    params = []
    if start_date or end_date:
        query += " WHERE 1=1"
        if start_date:
            query += " AND o.date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND o.date <= %s"
            params.append(end_date)
    
    with UseDatabase(config) as cursor:
        cursor.execute(query, tuple(params))
        row = cursor.fetchone()
    
    return {
        'total_orders': row[0] if row else 0,
        'total_revenue': float(row[1]) if row else 0.0,
    }


@app.get('/api/orders')
async def api_get_orders(current_username: str = Depends(get_current_username)):
    await create_tables()
    orders = select_all_orders_for_api()
    profiles_by_oil = crm.order_profiles()
    occupied_counts = get_batch_counts_by_date()
    grouped_orders = {}

    for row in orders:
        order = grouped_orders.setdefault(row[0], {
            "id": row[0],
            "customer_id": row[1],
            "date": str(row[2]) if row[2] else None,
            "shipping_date": str(row[3]) if row[3] else None,
            "total_price": row[4],
            "status": row[5],
            "note": row[6],
            "customer_name": row[7],
            "customer_surname": row[8],
            "customer_phone": row[9],
            "customer_address": row[10],
            "items": [],
        })
        order["items"].append({
            "oil_name": row[11],
            "volume": row[12],
            "count": row[13],
            "price": row[14],
            "seed_weight_kg": row[15],
            "seed_price_per_kg": row[16],
            "seed_cost": row[17],
            "revenue": row[18],
            "profit": row[19],
        })
        item = order["items"][-1]
        if not item['seed_weight_kg'] or not item['seed_price_per_kg']:
            fields = crm.order_seed_fields(profiles_by_oil, item['oil_name'], item['volume'])
            for field, value in fields.items():
                if not item[field]:
                    item[field] = value
            if item['seed_weight_kg'] and item['seed_price_per_kg'] and not item['seed_cost']:
                item['seed_cost'] = float(item['seed_weight_kg']) * float(item['seed_price_per_kg']) * item['count']
                item['revenue'] = float(item['price']) * item['count']
                item['profit'] = item['revenue'] - item['seed_cost']

    result = []
    for order in grouped_orders.values():
        shipping_date = parse_date_or_none(order['shipping_date'])
        order['production_plan'] = _build_order_production_plan(
            order['items'],
            shipping_date,
            profiles_by_oil,
            occupied_counts,
        )
        result.append(order)

    return result


@app.post('/api/order')
async def api_create_order(request: Request, current_username: str = Depends(get_current_username)):
    await create_tables()
    await insert_statuses_to_database()

    data = await request.json()

    order_date = datetime.now()
    name = (data.get('name') or '').strip()
    surname = (data.get('surname') or '').strip()
    phone = (data.get('phone') or '').strip()
    address = (data.get('address') or '').strip()
    note = (data.get('note') or '').strip() or None
    order_status = int(data.get('status', 0))
    items = data.get('items', [])
    shipping_date_raw = data.get('shipping_date')
    shipping_date = (
        datetime.strptime(shipping_date_raw, '%Y-%m-%d')
        if shipping_date_raw
        else datetime.now()
    )

    if not name:
        raise HTTPException(status_code=400, detail='name is required')
    if not items:
        raise HTTPException(status_code=400, detail='items are required')

    existing_customer = await get_customer_by_phone(phone) if phone else None
    if existing_customer is None:
        customer_id = await save_customer(address, name, phone, surname)
    else:
        customer_id = existing_customer[0]

    customer = Customer(id=customer_id, name=name, surname=surname, phone=phone, address=address)
    order = OilOrder(customer, data=order_date, shipping_date=shipping_date)

    profiles = crm.order_profiles()
    for item in items:
        price_item = get_price_item(item['oil_name'], int(item['volume']))
        product = OrderItem(
            oil_name=item['oil_name'],
            volume=int(item['volume']),
            count=int(item['count']),
            price=float(item['price']),
            **crm.order_seed_fields(profiles, item['oil_name'], item['volume'], price_item),
        )
        order.add_bottle(product)

    order_id = await save_order(customer_id, order_date, order, shipping_date, order_status, note)

    for product in order.order_details:
        await save_order_details(order_id, product)

    status_name = await get_status_name(order_status)
    await save_status(order_id, order_status, status_name)

    return {"success": True, "order_id": order_id}


@app.get('/api/admin/pricelist')
async def api_get_pricelist(current_username: str = Depends(get_current_username)):
    await create_tables()
    prices = get_all_prices()
    return [
        {
            "id": p[0],
            "oil_name": p[1],
            "volume": p[2],
            "price": p[3],
            "seed_weight_kg": p[4],
            "seed_price_per_kg": p[5],
        }
        for p in prices
    ]


@app.post('/api/admin/pricelist')
async def api_add_price_item(item: dict, current_username: str = Depends(get_current_username)):
    await create_tables()
    add_price_item(
        item['oil_name'],
        int(item['volume']),
        float(item['price']),
        float(item.get('seed_weight_kg', 0) or 0),
        float(item.get('seed_price_per_kg', 0) or 0),
    )
    return {"success": True}


@app.put('/api/admin/pricelist/{price_id}')
async def api_update_price(price_id: int, price_data: dict, current_username: str = Depends(get_current_username)):
    await create_tables()
    current_item = next((item for item in get_all_prices() if item[0] == price_id), None)
    if current_item is None:
        raise HTTPException(status_code=404, detail="Товар не найден")

    update_price_item(
        price_id,
        price_data.get('oil_name', current_item[1]),
        int(price_data.get('volume', current_item[2])),
        float(price_data.get('price', current_item[3])),
        float(price_data.get('seed_weight_kg', current_item[4])),
        float(price_data.get('seed_price_per_kg', current_item[5])),
    )
    return {"success": True}


@app.delete('/api/admin/pricelist/{price_id}')
async def api_delete_price(price_id: int, current_username: str = Depends(get_current_username)):
    delete_price(price_id)
    return {"success": True}


@app.post('/api/admin/pricelist/clear')
async def api_clear_pricelist(current_username: str = Depends(get_current_username)):
    clear_price_list()
    return {"success": True}


@app.get('/api/admin/analytics')
async def api_admin_analytics(
    period: str = Query('month', pattern='^(day|week|month)$'),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    daily_batch_limit: int = Query(3, ge=1, le=24),
    current_username: str = Depends(get_current_username),
):
    await create_tables()
    parsed_from = parse_date_or_none(date_from)
    parsed_to = parse_date_or_none(date_to)
    if parsed_from is None and parsed_to is None:
        parsed_from, parsed_to = default_analytics_range()
    summary = get_profit_summary(parsed_from, parsed_to, period)
    summary['batch_analytics'] = get_batch_analytics(parsed_from, parsed_to, daily_batch_limit)
    return summary


@app.get('/api/admin/expenses')
async def api_admin_expenses(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    current_username: str = Depends(get_current_username),
):
    await create_tables()
    return list_expense_entries(parse_date_or_none(date_from), parse_date_or_none(date_to))


@app.post('/api/admin/expenses')
async def api_add_expense(
    expense_data: dict,
    current_username: str = Depends(get_current_username),
):
    await create_tables()
    expense_date = parse_date_or_none(expense_data.get('expense_date'))
    if expense_date is None:
        raise HTTPException(status_code=400, detail='expense_date is required')

    goods_total = expense_data.get('goods_total')
    weight_kg = float(expense_data.get('weight_kg', 0) or 0)
    price_per_kg = float(expense_data.get('price_per_kg', 0) or 0)
    if goods_total in (None, ''):
        goods_total = weight_kg * price_per_kg

    expense_id = add_expense_entry(
        expense_date,
        expense_data.get('item_name', ''),
        weight_kg,
        price_per_kg,
        float(goods_total or 0),
        float(expense_data.get('delivery_cost', 0) or 0),
        float(expense_data.get('carsharing_cost', 0) or 0),
        expense_data.get('note'),
    )
    return {'success': True, 'id': expense_id}


@app.delete('/api/admin/expenses/{expense_id}')
async def api_delete_expense(
    expense_id: int,
    current_username: str = Depends(get_current_username),
):
    delete_expense_entry(expense_id)
    return {'success': True}


@app.get('/api/admin/production-batches')
async def api_admin_production_batches(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    current_username: str = Depends(get_current_username),
):
    await create_tables()
    return list_production_batches(parse_date_or_none(date_from), parse_date_or_none(date_to))


@app.get('/api/admin/production-profiles')
async def api_admin_production_profiles(current_username: str = Depends(get_current_username)):
    await create_tables()
    return list_production_profiles()


@app.post('/api/admin/production-profiles')
async def api_upsert_production_profile(
    profile_data: dict,
    current_username: str = Depends(get_current_username),
):
    await create_tables()
    oil_name = (profile_data.get('oil_name') or '').strip()
    if not oil_name:
        raise HTTPException(status_code=400, detail='oil_name is required')

    def optional_float(key):
        value = profile_data.get(key)
        return None if value in (None, '') else float(value)

    upsert_production_profile(
        oil_name,
        float(profile_data.get('batch_seed_weight_kg', 0) or 0),
        float(profile_data.get('yield_percent', 0) or 0),
        int(profile_data.get('daily_batch_limit', 3) or 3),
        profile_data.get('note'),
        optional_float('seed_price_per_kg'),
        optional_float('labor_per_batch'),
    )
    return {'success': True}


@app.delete('/api/admin/production-profiles/{profile_id}')
async def api_delete_production_profile(
    profile_id: int,
    current_username: str = Depends(get_current_username),
):
    delete_production_profile(profile_id)
    return {'success': True}


@app.post('/api/admin/production-batches')
async def api_add_production_batch(
    batch_data: dict,
    current_username: str = Depends(get_current_username),
):
    await create_tables()
    batch_date = parse_date_or_none(batch_data.get('batch_date'))
    if batch_date is None:
        raise HTTPException(status_code=400, detail='batch_date is required')

    seed_weight_kg = float(batch_data.get('seed_weight_kg', 0) or 0)
    yield_percent = float(batch_data.get('yield_percent', 0) or 0)
    output_volume_ml = batch_data.get('output_volume_ml')
    if output_volume_ml in (None, ''):
        output_volume_ml = seed_weight_kg * yield_percent * 10

    batch_id = add_production_batch(
        batch_date,
        batch_data.get('oil_name', ''),
        seed_weight_kg,
        float(batch_data.get('seed_price_per_kg', 0) or 0),
        yield_percent,
        float(output_volume_ml or 0),
        float(batch_data.get('labor_cost', 0) or 0),
        float(batch_data.get('packaging_cost', 0) or 0),
        float(batch_data.get('other_cost', 0) or 0),
        batch_data.get('note'),
    )
    return {'success': True, 'id': batch_id}


@app.delete('/api/admin/production-batches/{batch_id}')
async def api_delete_production_batch(
    batch_id: int,
    current_username: str = Depends(get_current_username),
):
    delete_production_batch(batch_id)
    return {'success': True}


@app.post('/api/admin/price-image-preview')
async def preview_price_image(request: Request, user: dict = Depends(auth.require_admin)):
    from starlette.concurrency import run_in_threadpool
    from price_image import preview
    from subprocess import SubprocessError
    async with request.form() as form:
        file = form.get('pdf_file')
        if not hasattr(file, 'read'):
            raise HTTPException(400, 'Выберите снимок таблицы')
        data = await file.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, 'Максимальный размер изображения — 8 МБ')
    try:
        rows = await run_in_threadpool(preview, data)
    except (ValueError, OSError, SubprocessError):
        raise HTTPException(400, 'Не удалось распознать изображение. Нужна ровная таблица PNG/JPG с сеткой.')
    return {'rows': rows}


@app.post('/api/admin/price-image-confirm')
def confirm_price_image(rows: list = Body(...), user: dict = Depends(auth.require_admin)):
    if not 0 < len(rows) <= 2000:
        raise HTTPException(400, 'Нужна хотя бы одна строка (до 2000)')
    seen = set()
    with UseDatabase(config) as cursor:
        cursor.execute("SELECT id,oil_name,volume FROM price_list FOR UPDATE")
        existing = {}
        for i, name, ml in cursor.fetchall():
            existing.setdefault((crm._norm_name(name),ml), []).append(i)
        for row in rows:
            try:
                name = crm._norm_name(row['oil_name'])
                ml, price = int(str(row['volume'])), int(str(row['price']))
            except (ValueError, KeyError, TypeError):
                raise HTTPException(400, 'Проверьте название, объём и цену каждой позиции')
            if not name or len(name)>100 or not 0<ml<=100000 or not 0<price<=10000000 or (name,ml) in seen:
                raise HTTPException(400, 'Пустая, повторяющаяся или неверная позиция')
            seen.add((name,ml))
            ids = existing.get((name,ml))
            if ids:
                cursor.executemany("UPDATE price_list SET price=%s WHERE id=%s", [(price,i) for i in ids])
            else:
                cursor.execute("INSERT INTO price_list(oil_name,volume,price) VALUES (%s,%s,%s)", (name,ml,price))
    shop._catalog_cache.clear()
    return {'message': f'Обновлено позиций: {len(rows)}'}


@app.post('/api/admin/upload-pricelist')
async def api_upload_pricelist(request: Request, current_username: str = Depends(get_current_username)):
    try:
        form_data = await request.form()
        pdf_file = form_data.get('pdf_file')

        if pdf_file and pdf_file.filename:
            file_contents = await pdf_file.read()
            filename = Path(pdf_file.filename).name.replace(' ', '_')
            with open('tmp/' + filename, 'wb') as temp_file:
                temp_file.write(file_contents)

            loaded_count = load_pricelist_from_pdf('tmp/' + filename)
            return {"success": True, "message": f"Прайс-лист загружен: {loaded_count} позиций"}

        raise HTTPException(status_code=400, detail="Файл не выбран")
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@app.delete('/api/order/{order_id}')
async def api_delete_order(order_id: int, current_username: str = Depends(get_current_username)):
    if is_id_exist(order_id):
        delete_order_dy_id(order_id)
        return {"success": True}
    raise HTTPException(status_code=404, detail="Заказ не найден")


def _asset_version(bundle: str = 'index') -> str:
    # Метка сборки в ссылке на бандл: после деплоя браузер берёт новый JS, а не кэш.
    try:
        with open(f'static/{bundle}.version', encoding='ascii') as version:
            return version.read().strip()
    except OSError:
        return 'dev'


def _is_shop_host(request: Request) -> bool:
    """Домен магазина (OIL_SHOP_HOST, можно несколько через запятую): на нём корень — витрина."""
    shop_hosts = {host.strip().lower() for host in os.getenv('OIL_SHOP_HOST', '').split(',') if host.strip()}
    host = (request.headers.get('host') or '').split(':')[0].lower()
    return host in shop_hosts


def _shop_page(request: Request):
    try:
        shop_name = crm.get_settings()['shop_name']
    except Exception:  # noqa: BLE001 — страница должна открыться и без базы
        shop_name = crm.DEFAULT_SETTINGS['shop_name']
    return templates.TemplateResponse(
        'shop.html',
        {"request": request, "asset_version": _asset_version('shop'), "shop_name": shop_name,
         "metrika_id": shop.metrika_id()},
        headers={'Cache-Control': 'no-cache'},
    )


@app.get('/shop')
@app.get('/shop/{path:path}')
def serve_shop(request: Request, path: str = ""):
    return _shop_page(request)


@app.get('/')
def frontend_root(request: Request):
    return serve_frontend(request)


@app.get('/crm-worker.js')
def crm_worker():
    return FileResponse('static/crm-worker.js', media_type='application/javascript', headers={'Cache-Control': 'no-cache'})


@app.get('/{path:path}')
def serve_frontend(request: Request, path: str = ""):
    # Все адреса интерфейса (React Router) отдают одну страницу; старые HTML-страницы
    # и /api объявлены выше и сюда не попадают.
    if path.startswith('api/') or path == 'api':
        raise HTTPException(status_code=404, detail='Not Found')
    if _is_shop_host(request):
        return _shop_page(request)
    return templates.TemplateResponse(
        'index.html',
        {"request": request, "asset_version": _asset_version()},
        headers={'Cache-Control': 'no-cache'},
    )


if __name__ == '__main__':
    import uvicorn

    uvicorn.run(app, host='0.0.0.0', port=8000)

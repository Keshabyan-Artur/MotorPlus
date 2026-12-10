"""Печатный заказ-наряд, который можно открыть локально в браузере."""

from html import escape

from motorplus import money


def render_order(order, items):
    metadata = (
        ("Дата приёма", order["received_on"]),
        ("Статус", order["status"]),
        ("Клиент", " ".join(filter(None, (order["last_name"], order["first_name"], order["middle_name"])))),
        ("Телефон", order["phone"]),
        ("Автомобиль", f'{order["make"]} {order["model"]}, {order["registration_number"]}'),
        ("Пробег", f'{order["mileage_km"]} км'),
        ("Механик", order["mechanic"] or "Не назначен"),
        ("Причина обращения", order["request_text"]),
    )
    # Значения из базы выводятся как текст HTML.
    details = "".join(f"<dt>{label}</dt><dd>{escape(str(value))}</dd>" for label, value in metadata)
    rows = "".join(
        f'<tr><td>{escape(item["name"])}</td><td>{item["quantity"]}</td>'
        f'<td>{money(item["unit_price_cents"])}</td><td>{money(item["amount_cents"])}</td></tr>'
        for item in items
    )
    total = money(order["total_cents"])
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>MotorPlus — заказ-наряд № {order["id"]}</title>
<style>
@page {{ size: A4; margin: 18mm; }}
* {{ box-sizing: border-box; }}
body {{ max-width: 760px; margin: 36px auto; padding: 0 18px; font: 15px/1.48 Arial, sans-serif; color: #162437; }}
header {{ border-bottom: 2px solid #162437; padding-bottom: 12px; }}
h1 {{ margin: 6px 0 0; font-size: 30px; }}
dl {{ display: grid; grid-template-columns: 140px 1fr; gap: 7px; }}
dt {{ font-weight: bold; }} dd {{ margin: 0; overflow-wrap: anywhere; }}
table {{ width: 100%; border-collapse: collapse; margin: 22px 0; }}
th, td {{ border: 1px solid #b9c3cf; padding: 8px; text-align: left; }}
th {{ background: #edf2f7; }} tr {{ break-inside: avoid; }}
th:not(:first-child), td:not(:first-child) {{ text-align: right; }}
tfoot {{ font-weight: bold; }}
.signatures {{ display: flex; justify-content: space-between; margin-top: 40px; gap: 20px; }}
@media print {{ body {{ margin: 0; padding: 0; max-width: none; }} }}
</style></head>
<body><header><strong>MotorPlus Auto Service</strong><h1>Заказ-наряд № {order["id"]}</h1></header>
<dl>{details}</dl>
<table><thead><tr><th>Работа</th><th>Кол-во</th><th>Цена</th><th>Сумма</th></tr></thead>
<tbody>{rows}</tbody><tfoot><tr><td colspan="3">Итого</td><td>{total}</td></tr></tfoot></table>
<div class="signatures"><span>Мастер-приёмщик __________________</span><span>Клиент __________________</span></div>
</body></html>"""

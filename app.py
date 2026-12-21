"""Buyer order service. Demo stages share buyer decisions."""
from copy import deepcopy
import json
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory, send_file, redirect

from reviews import change_review, database, load_reviews, private_response
from invoice import make_invoice

app = Flask(__name__)
app.config.update(DATABASE=Path(app.instance_path) / "reviews.sqlite3", MAX_CONTENT_LENGTH=8192)
Path(app.instance_path).mkdir(exist_ok=True)
DATA = Path(__file__).parent / "data"
SOURCE = json.loads((DATA / "order.json").read_text(encoding="utf-8"))

STEPS = ["Получена", "Подбор товаров", "Предложение", "Оплачен", "Отгружена"]
# Snapshot name, current step, payment, customer message.
STATES = {
    "received": ("Заявка получена", 0, "none", "Мы получили заявку",
                 "Проверим список и начнём подбор у поставщиков. От вас пока ничего не требуется."),
    "matching": ("Идёт подбор", 1, "unpaid", "Подбираем товары",
                 "Уточняем цену и срок отгрузки для последней позиции. Пока можно проверить подобранные товары."),
    "offer": ("Предложение готово", 2, "unpaid", "Предложение готово",
              "Проверили все 10 позиций. Тройник DN160/110 не нашли. Перед оплатой сверьте 9 товаров в счёте."),
    "paid": ("Счёт оплачен", 3, "paid", "Счёт оплачен",
             "Готовим 9 оплаченных товаров к отгрузке в указанные сроки. Тройник в поставку не входит."),
    "shipped": ("Заказ отгружен", 4, "paid", "Товары отгружены",
                "Все 9 оплаченных позиций переданы в доставку. Тройник DN160/110 в поставку не вошёл."),
}


# Demo prices per unit in whole rubles, keyed by the original order line.
PRICES = {
    1: (1890, 2190), 2: (850, 985), 3: (375, 460),
    4: (420, 495), 5: (910, 1060), 6: (240, 290),
    7: (170, 215), 8: (4590, 5240), 9: (7990, 9250),
}


def variants(item):
    base = item["supplierSku"]
    low, high = PRICES[item["id"]]
    return [
        {"sku": base, "name": item["supplierName"], "unitPriceKopecks": item["unitPriceKopecks"]},
        {"sku": base + "-A", "name": item["clientName"] + " · АкваЛайн", "unitPriceKopecks": low * 100},
        {"sku": base + "-B", "name": item["clientName"] + " · НордПласт", "unitPriceKopecks": high * 100},
    ]


def snapshot(reviews, state):
    pending = [key for key, review in reviews.items() if review["decision"] == "replace"]
    ready = bool(pending) and len(reviews) == SOURCE["processedCount"]
    choosing = ready and state == "matching" and request.args.get("view") == "replacements"
    if state in ("paid", "shipped") and pending:
        abort(409, description="Сначала согласуйте замены")
    if state not in STATES:
        abort(404)
    _, step, payment, title, note = STATES[state]
    order = deepcopy(SOURCE)
    order.update(paymentBlocked=bool(pending), replacementIds=pending,
                 choosingReplacements=choosing and step != 0, reviews=reviews if step else {})
    if step == 0:
        order["invoice"] = None
        for item in order["items"]:
            item["status"] = "pending"
            for field in ("supplierName", "supplierSku", "unitPriceKopecks",
                          "lineTotalKopecks", "shippingEta"):
                item[field] = None
    elif step >= 2:
        for item in order["items"]:
            if item["status"] == "pending":
                item["status"] = "unavailable"

    matched = [i for i in order["items"] if i["status"] == "matched"]
    original = sum(i["quantity"] * i["unitPriceKopecks"] for i in matched)
    if matched and (original != SOURCE["totalKopecks"] or any(
        i["quantity"] * i["unitPriceKopecks"] != i["lineTotalKopecks"] for i in matched
    )):
        raise ValueError("Order totals disagree with the source invoice")
    for item in matched:
        options = variants(item)
        review = reviews.get(item["id"], {})
        selected = next((v for v in options if v["sku"] == review.get("sku")), options[0])
        if selected != options[0]:
            item.update(supplierName=selected["name"], supplierSku=selected["sku"], substituted=True)
            item["unitPriceKopecks"] = selected["unitPriceKopecks"]
            item["lineTotalKopecks"] = item["quantity"] * selected["unitPriceKopecks"]
        if state == "matching" and (not choosing or item["id"] in pending):
            item["options"] = [v for v in options if v != selected] + [selected]
    if any(item.get("substituted") for item in matched):
        order["invoice"].update(number="DEMO-853933-R", filename="invoice-revised.pdf",
                                url="/materials/invoice-revised.pdf")
    if choosing and step:
        title = "Выберите замены"
        note = "Остались только товары, для которых вы запросили замену. Сравните цены и итог счёта. После выбора вернёмся к предложению."
    elif pending and state == "matching":
        note = "Откройте отмеченные позиции и выберите аналоги в карточках. До согласования оплата недоступна."
    elif ready and step:
        note = "Отметьте все товары, которые хотите заменить, и нажмите «Выбрать замены». До согласования оплата недоступна."
    elif pending and step:
        note = "Завершите проверку всех подобранных товаров. Затем покажем варианты замены. До согласования оплата недоступна."
    elif step == 2 and payment == "unpaid" and len(reviews) == len(matched):
        note = "Все 9 предложений согласованы. Тройник DN160/110 не вошёл в счёт. Можно перейти к демонстрации оплаты."
    total = sum(i["lineTotalKopecks"] for i in matched)
    order["priceChangeKopecks"] = total - original
    order.update(state=state, step=step, title=title, processingNote=note,
                 paymentStatus=payment, processedCount=len(matched),
                 totalCount=len(order["items"]), totalKopecks=total if matched else None)
    return order


@app.template_filter("rub")
def rub(value):
    if value is None:
        return "—"
    whole, part = divmod(value, 100)
    return f"{whole:,}".replace(",", "\u00a0") + (f",{part:02}" if part else "") + "\u00a0₽"


def current_order():
    with database() as db:
        return snapshot(load_reviews(db), request.args.get("state", "matching"))


@app.errorhandler(409)
def conflict(error):
    if request.endpoint == "index":
        return redirect("/?state=matching")
    return jsonify(error=error.description, redirect="/?state=matching"), 409


@app.get("/")
def index():
    order = current_order()
    if request.args.get("view") == "replacements" and not order["choosingReplacements"]:
        return redirect("/?state=matching")
    return render_template("order.html", o=order, steps=STEPS, states=STATES)


@app.get("/api/orders/853933")
def api():
    return jsonify(current_order())


@app.route("/api/orders/853933/items/<int:item_id>/review", methods=["PUT", "DELETE"])
def review(item_id):
    with database(write=True) as db:
        order = snapshot(load_reviews(db), request.args.get("state", "matching"))
        item = next((i for i in order["items"] if i["id"] == item_id), None)
        if not item:
            abort(404)
        if order["paymentStatus"] != "unpaid" or item["status"] != "matched":
            abort(409)
        if request.args.get("view") == "replacements" and not order["choosingReplacements"]:
            abort(409)
        change_review(db, order, item)
        updated = snapshot(load_reviews(db), order["state"])
    return jsonify(updated)


@app.get("/materials/invoice-revised.pdf")
def revised_invoice():
    with database() as db:
        order = snapshot(load_reviews(db), "offer")
    if order["invoice"]["url"] != request.path:
        abort(404)
    return send_file(make_invoice(order), mimetype="application/pdf", as_attachment=True,
                     download_name=order["invoice"]["filename"])


@app.get("/materials/invoice-demo.pdf")
def invoice():
    return send_from_directory(DATA, SOURCE["invoice"]["filename"], as_attachment=True)


@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    if request.endpoint in ("index", "api", "review", "revised_invoice"):
        return private_response(response)
    return response

"""Buyer order service. Each demo URL represents an independent snapshot."""
from copy import deepcopy
import json
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from reviews import change_review, load_reviews, private_response, visitor

app = Flask(__name__)
app.config.update(DATABASE=Path(app.instance_path) / "reviews.sqlite3", MAX_CONTENT_LENGTH=8192)
Path(app.instance_path).mkdir(exist_ok=True)
DATA = Path(__file__).parent / "data"
SOURCE = json.loads((DATA / "order.json").read_text(encoding="utf-8"))

STEPS = ["Получена", "Подбор товаров", "Предложение", "Отгружена"]
# Snapshot name, current step, payment, customer message.
STATES = {
    "received": ("Заявка получена", 0, "none", "Мы получили заявку",
                 "Проверим список и начнём подбор у поставщиков. От вас пока ничего не требуется."),
    "matching": ("Идёт подбор", 1, "unpaid", "Подбираем товары",
                 "Уточняем цену и срок отгрузки для последней позиции. Пока можно проверить подобранные товары."),
    "offer": ("Предложение готово", 2, "unpaid", "Предложение готово",
              "Для тройника DN160/110 нет предложения. Проверьте 9 позиций в счёте. Для отгрузки потребуется оплата."),
    "paid": ("Счёт оплачен", 2, "paid", "Готовим к отгрузке",
             "Оплата за 9 позиций получена. Передадим товары в отгрузку в указанные сроки. Тройник в поставку не входит."),
    "shipped": ("Заказ отгружен", 3, "paid", "Товары отгружены",
                "Все 9 оплаченных позиций переданы в доставку. Тройник DN160/110 в поставку не вошёл."),
}


def snapshot():
    state = request.args.get("state", "matching")
    if state not in STATES:
        abort(404)
    _, step, payment, title, note = STATES[state]
    order = deepcopy(SOURCE)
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
    total = sum(i["quantity"] * i["unitPriceKopecks"] for i in matched)
    if matched and (total != SOURCE["totalKopecks"] or any(
        i["quantity"] * i["unitPriceKopecks"] != i["lineTotalKopecks"] for i in matched
    )):
        raise ValueError("Order totals disagree with the invoice")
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


@app.get("/")
def index():
    visitor()
    return render_template("order.html", o=snapshot(), steps=STEPS, states=STATES)


@app.get("/api/orders/853933")
def api():
    order = snapshot()
    order["reviews"] = load_reviews(order["state"])
    return jsonify(order)


@app.route("/api/orders/853933/items/<int:item_id>/review", methods=["PUT", "DELETE"])
def review(item_id):
    order = snapshot()
    item = next((i for i in order["items"] if i["id"] == item_id), None)
    if not item:
        abort(404)
    if order["paymentStatus"] != "unpaid" or item["status"] != "matched":
        abort(409)
    change_review(order["state"], item_id)
    return jsonify(reviews=load_reviews(order["state"]))


@app.get("/materials/invoice-demo.pdf")
def invoice():
    return send_from_directory(DATA, SOURCE["invoice"]["filename"], as_attachment=True)


@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    if request.endpoint in ("index", "api", "review"):
        return private_response(response)
    return response

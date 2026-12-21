"""Render the confirmed order lines without including private comments."""
from io import BytesIO
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

pdfmetrics.registerFont(TTFont("Manrope", str(Path(__file__).parent / "data/Manrope.ttf")))


def make_invoice(order):
    output = BytesIO()
    page = Canvas(output, pagesize=(595, 842))
    preview = order["invoice"].get("preliminary")
    title = ("Предварительный счёт " if preview else "Учебный счёт ") + order["invoice"]["number"]
    page.setTitle(title)

    def text(x, y, value, size=10, color="#1e3048", right=False):
        page.setFont("Manrope", size)
        page.setFillColor(color)
        (page.drawRightString if right else page.drawString)(x, y, value)

    def amount(n):
        return f"{n // 100:,}".replace(",", " ") + f",{n % 100:02}"

    text(38, 783, title, 20)
    text(38, 752, ("Подбор товаров по заявке " if preview else "Обновлённое предложение по заявке ") + order["number"], 13)
    text(38, 722, "Вымышленные данные. Не предназначено для оплаты.", 11, "#ae421e")
    text(38, 679, "Поставщик    ООО Учебный поставщик")
    text(38, 660, "Покупатель    " + order["payer"]["name"])
    text(38, 641, "ИНН " + order["payer"]["inn"] + "    КПП " + order["payer"]["kpp"])
    text(38, 602, "Товар и артикул", 10)
    for x, name in [(396, "Кол-во"), (473, "Цена, руб."), (557, "Сумма, руб.")]:
        text(x, 602, name, 9, right=True)
    y = 572
    for item in order["items"]:
        if not item["supplierName"]:
            continue
        page.setStrokeColor("#dde4ec")
        page.line(38, y + 15, 557, y + 15)
        name = item["supplierName"]
        size = min(9, 305 / pdfmetrics.stringWidth(name, "Manrope", 1))
        text(38, y, name, size)
        text(38, y - 14, item["supplierSku"], 8, "#526681")
        text(396, y, f"{item['quantity']} {item['unit']}", 9, right=True)
        text(473, y, amount(item["unitPriceKopecks"]), 9, right=True)
        text(557, y, amount(item["lineTotalKopecks"]), 9, right=True)
        y -= 42
    text(557, y - 11, "Итого    " + amount(order["totalKopecks"]) + " руб.", 16, right=True)
    text(38, 121, "Тройник DN160/110 ещё в подборе. Сумма за 9 позиций может измениться." if preview
         else "Включены 9 позиций. Тройник DN160/110 в счёт не входит.")
    text(38, 99, "Сумма указана по ценам выбранных товаров. Отдельное начисление НДС не предусмотрено.", 9)
    page.save()
    output.seek(0)
    return output

"""Draw demo bill images for the bill-scan flow (needs Pillow).

Run:  python scripts/make_sample_bills.py
Writes samples/bill_valid.png (dated yesterday) and samples/bill_old.png (dated 20 days ago).
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "samples"


def font(size: int) -> ImageFont.ImageFont:
    for name in ("consola.ttf", "cour.ttf", "DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def bill(path: Path, merchant: str, area: str, when: date, number: str,
         items: list[tuple[str, int, int]]) -> None:
    img = Image.new("RGB", (620, 900), "white")
    d = ImageDraw.Draw(img)
    big, mid = font(34), font(22)
    y = 40
    d.text((310, y), merchant.upper(), font=big, fill="black", anchor="mt"); y += 50
    d.text((310, y), f"{area} | NTN 4417-22", font=mid, fill="black", anchor="mt"); y += 60
    d.text((40, y), f"Invoice #: {number}", font=mid, fill="black"); y += 34
    d.text((40, y), f"Date: {when.strftime('%d/%m/%Y')}   Time: 20:41", font=mid, fill="black"); y += 34
    d.text((40, y), "Table: 7   Server: Imran", font=mid, fill="black"); y += 40
    d.line((40, y, 580, y), fill="black", width=2); y += 20
    subtotal = 0
    for name, qty, price in items:
        line = qty * price
        subtotal += line
        d.text((40, y), f"{qty} x {name}", font=mid, fill="black")
        d.text((580, y), f"{line:,}", font=mid, fill="black", anchor="ra"); y += 34
    d.line((40, y + 6, 580, y + 6), fill="black", width=2); y += 26
    tax = round(subtotal * 0.16)
    for label, val in [("Sub Total", subtotal), ("GST 16%", tax)]:
        d.text((40, y), label, font=mid, fill="black")
        d.text((580, y), f"{val:,}", font=mid, fill="black", anchor="ra"); y += 34
    d.text((40, y + 10), "TOTAL (PKR)", font=big, fill="black")
    d.text((580, y + 10), f"{subtotal + tax:,}", font=big, fill="black", anchor="ra"); y += 80
    d.text((310, y), "Thank you! Visit again", font=mid, fill="black", anchor="mt")
    img = img.rotate(-2, expand=True, fillcolor=(235, 232, 225))  # look like a photo
    img.save(path)
    print(f"wrote {path.name}: total PKR {subtotal + tax:,}")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    today = date.today()
    items = [("Chicken Karahi (Full)", 1, 2400), ("Garlic Naan", 4, 120), ("Mint Raita", 2, 150),
             ("Cold Drink 1.5L", 1, 350)]
    bill(OUT / "bill_valid.png", "Butt Karahi", "Lahore", today - timedelta(days=1), "BK-20931", items)
    bill(OUT / "bill_old.png", "Butt Karahi", "Lahore", today - timedelta(days=20), "BK-19012", items)


if __name__ == "__main__":
    main()

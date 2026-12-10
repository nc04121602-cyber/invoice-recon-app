# ==========================================================
# App 用的輔助函式（不依賴 Streamlit，可以單獨測試）
# 對帳的計算全部沿用 main.py，這裡只負責：
#   1. 把手動輸入、CSV 匯入、照片辨識的發票整理成同一種格式
#   2. 把 main.py 算好的結果整理成畫面要顯示的樣子
# ==========================================================

import csv
import io
import re

import main as core


# ---------- 讀取系統資料（入庫、換算表、價格表、廠商） ----------
def load_system_data():
    conversion = core.load_conversion()
    prices = core.read_csv("price_table.csv")
    receipts = core.read_csv("receipts.csv")
    vendors = core.load_vendors()
    return conversion, prices, receipts, vendors


# ---------- 發票號碼與日期 ----------
def check_invoice_no(invoice_no):
    # 統一發票號碼：2 個英文大寫字母 + 8 個數字，例如 AA00000001
    return re.fullmatch(r"[A-Z]{2}\d{8}", invoice_no) is not None


def normalize_date(text):
    # 支援 2026-11-04、2026/11/4、115/11/04、115年11月4日 等寫法
    # 統一轉成 2026-11-04；認不出來就回傳 None
    m = re.search(r"(\d{2,4})\s*[年/\-.]\s*(\d{1,2})\s*[月/\-.]\s*(\d{1,2})", text)
    if m is None:
        return None
    year = int(m.group(1))
    month = int(m.group(2))
    day = int(m.group(3))
    if year < 1911:          # 民國年轉西元年
        year = year + 1911
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


# ---------- 建立一筆發票資料 ----------
def make_invoice(invoice_no, date_text, vendor, item, qty, price, amount, conversion):
    if item in conversion:
        unit = conversion[item]["計價單位"]
    else:
        unit = ""
    if amount is None or amount == 0:
        amount = round(qty * price)          # 沒填金額，就用數量 × 單價
    return {
        "發票號碼": invoice_no.strip().upper(),
        "發票日期": date_text,
        "廠商": vendor,
        "品項": item,
        "數量": int(qty),
        "計價單位": unit,
        "單價": float(price),
        "金額": float(amount),
    }


# ---------- 匯入發票 CSV ----------
REQUIRED_COLUMNS = ["發票號碼", "發票日期", "廠商", "品項", "數量", "單價"]


def decode_bytes(raw_bytes):
    # 台灣用 Excel 存的 CSV 常常是 Big5（cp950），所以兩種都試試看
    for encoding in ["utf-8-sig", "cp950"]:
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            pass
    return None


def parse_invoice_csv(raw_bytes, conversion):
    invoices = []
    errors = []
    text = decode_bytes(raw_bytes)
    if text is None:
        return invoices, ["檔案編碼無法辨識，請另存成 UTF-8 的 CSV"]

    reader = csv.DictReader(io.StringIO(text))
    columns = reader.fieldnames or []
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if len(missing) > 0:
        return invoices, ["缺少欄位：" + "、".join(missing)]

    line_no = 1
    for row in reader:
        line_no += 1
        date_text = normalize_date(row["發票日期"])
        if date_text is None:
            errors.append(f"第 {line_no} 列：日期「{row['發票日期']}」看不懂，已略過")
            continue
        try:
            qty = int(float(row["數量"].replace(",", "")))
            price = float(row["單價"].replace(",", ""))
            amount_text = row.get("金額", "") or ""
            amount = float(amount_text.replace(",", "")) if amount_text.strip() else None
        except ValueError:
            errors.append(f"第 {line_no} 列：數量、單價或金額不是數字，已略過")
            continue
        invoices.append(make_invoice(row["發票號碼"], date_text, row["廠商"],
                                     row["品項"], qty, price, amount, conversion))
    return invoices, errors


def invoice_csv_template():
    # 給使用者下載的空白範本
    return ("發票號碼,發票日期,廠商,品項,數量,單價,金額\n"
            "AA00000001,2026-11-04,好味食品,豬肉水餃,5000,3.0,15000\n").encode("utf-8-sig")


# ---------- 照片辨識：用 Tesseract 把照片轉成文字 ----------
def ocr_with_tesseract(image_bytes):
    # 回傳辨識出的文字；這台電腦（或雲端）沒有安裝 Tesseract 時回傳 None
    try:
        import pytesseract
        from PIL import Image, ImageOps
    except ImportError:
        return None
    try:
        image = Image.open(io.BytesIO(image_bytes))
        image = ImageOps.exif_transpose(image)          # 手機照片轉正
        image = ImageOps.grayscale(image)               # 轉成黑白，比較好辨識
        if image.width < 1500:                          # 圖片太小就放大兩倍
            image = image.resize((image.width * 2, image.height * 2))
        # chi_tra = 繁體中文，eng = 英文和數字
        return pytesseract.image_to_string(image, lang="chi_tra+eng")
    except Exception:
        # 沒裝 Tesseract 程式、或沒有繁體中文語言檔
        return None


# ---------- 照片辨識後的文字 → 發票欄位 ----------
def parse_ocr_text(text, known_items, known_vendors):
    # 辨識出來的文字不一定準確，這裡只「猜」出能猜的欄位，
    # 最後一定要讓使用者確認、修正後才加入對帳
    result = {"發票號碼": "", "發票日期": None, "金額": None,
              "品項": None, "廠商": None, "統一編號": "",
              "數量": None, "單價": None}
    upper = text.upper()
    compact = re.sub(r"\s", "", text)

    m = re.search(r"([A-Z]{2})[-\s]?(\d{8})", upper)
    if m:
        result["發票號碼"] = m.group(1) + m.group(2)

    result["發票日期"] = normalize_date(text)

    # 找「總計／合計／金額」後面的數字，取最後一個（通常是總金額）
    amounts = re.findall(r"(?:總計|合計|總金額|金額)[^\d]{0,6}([\d,]+)", compact)
    if len(amounts) > 0:
        try:
            result["金額"] = float(amounts[-1].replace(",", ""))
        except ValueError:
            pass

    # 8 位數字，而且不是發票號碼裡的數字 → 可能是統一編號
    for number in re.findall(r"(?<!\d)\d{8}(?!\d)", compact):
        if number not in result["發票號碼"]:
            result["統一編號"] = number
            break

    for item in known_items:
        if item in compact:
            result["品項"] = item
            break

    # 在品項那一行找「數量、單價、金額」三個數字，
    # 而且要「數量 × 單價 = 金額」對得上，才自動帶入（避免帶入錯的數字）
    result["數量"] = None
    result["單價"] = None
    if result["品項"] is not None:
        for line in text.split("\n"):
            if result["品項"] in re.sub(r"\s", "", line):
                numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", line.replace(result["品項"], ""))
                numbers = [float(n.replace(",", "")) for n in numbers]
                if len(numbers) >= 3:
                    qty, price, amount = numbers[0], numbers[1], numbers[-1]
                    if abs(qty * price - amount) <= 1:
                        result["數量"] = int(qty)
                        result["單價"] = price
                break
    for vendor in known_vendors:
        if vendor in compact:
            result["廠商"] = vendor
            break
    return result


# ---------- 把對帳結果整理成畫面要顯示的資料 ----------
STATUS_LABEL = {
    "✅ 可請款": "✅ 可請款",
    "⚠️ 有差異": "⚠️ 有差異",
    "❌ 有發票無入庫": "❌ 有發票無入庫",
    "📦 未開發票": "⏳ 待輸入發票",
}


def build_results(summary):
    rows = []
    for item in summary:
        data = summary[item]
        result, qty_diff, amount_diff, note = core.judge(data)
        if result == "✅ 可請款" or result == "📦 未開發票":
            reason = ""
        else:
            reason = core.guess_reason(data, qty_diff, amount_diff)
        rows.append({
            "品項": item,
            "廠商": data["廠商"],
            "計價單位": data["計價單位"],
            "實收數量": data["實收數量"],
            "發票數量": data["發票數量"],
            "數量差": qty_diff,
            "應付金額": data["應付金額"],
            "發票金額": data["發票金額"],
            "金額差": amount_diff,
            "結果": STATUS_LABEL.get(result, result),
            "原始結果": result,
            "可能原因": reason,
        })
    return rows


def vendor_ok_lines(summary, vendor):
    # 找出這家廠商所有「可請款」品項的發票，給請款單使用
    ok_lines = []
    for item in summary:
        data = summary[item]
        if data["廠商"] != vendor:
            continue
        result, qty_diff, amount_diff, note = core.judge(data)
        if result == "✅ 可請款":
            for v in data["發票明細"]:
                ok_lines.append([v, item, data["計價單位"]])
    return ok_lines

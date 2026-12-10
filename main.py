# ==========================================================
# 月結發票自動核對工具
# 處理單位換算、交貨日期差異與浮動價格，自動找出發票的數量與金額異常
#
# 執行方式：在專案資料夾中輸入  python main.py
# 只使用 Python 基礎語法與內建的 csv 模組
# ==========================================================

import csv

# ---------- 設定區：每個月只需要改這裡 ----------
MONTH = "2026-11"          # 要對帳的月份（格式：年-月）
EDGE_DAY = 28              # 這一天以後入庫的貨，提醒「可能下個月才開發票」
TOLERANCE = 1              # 金額差在 1 元以內視為吻合（四捨五入誤差）

DATA_FOLDER = "data/"
OUTPUT_FOLDER = "output/"

# ---------- 請款單設定 ----------
REQUEST_DATE = "2026-12-01"   # 請款日期
REQUESTER = "王小明"           # 請款人（請改成自己的名字）
TAX_RATE = 0.05               # 營業稅 5%


# ==========================================================
# 步驟 1：讀取資料
# ==========================================================
def read_csv(file_name):
    # 讀入一個 CSV，回傳「每一列是一個字典」的 list
    rows = []
    # utf-8-sig：檔案被 Excel 存過也能正確讀取
    with open(DATA_FOLDER + file_name, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows


def load_conversion():
    # 單位換算表存成字典：{品項: 換算資料}
    conversion = {}
    for row in read_csv("unit_conversion.csv"):
        conversion[row["品項"]] = {
            "叫貨單位": row["叫貨單位"],
            "計價單位": row["計價單位"],
            "換算率": int(row["換算率"]),
        }
    return conversion


def in_month(date_text):
    # "2026-11-03" 的前 7 個字是 "2026-11"，用來判斷是不是本月
    return date_text[:7] == MONTH


# ==========================================================
# 步驟 2：依日期查出當期價格
# ==========================================================
def get_price(prices, item, date_text):
    # 日期格式統一為 2026-11-03，所以可以直接用字串比大小
    for row in prices:
        if row["品項"] == item and row["生效起日"] <= date_text <= row["生效迄日"]:
            return float(row["單價"])
    return None   # 價格表裡找不到


# ==========================================================
# 步驟 3：依品項彙總整個月的入庫與發票
# ==========================================================
def new_item(vendor, unit):
    # 每個品項要累計的資料
    return {
        "廠商": vendor,
        "計價單位": unit,
        "實收數量": 0,
        "應付金額": 0.0,
        "發票數量": 0,
        "發票金額": 0.0,
        "缺貨箱數": 0,
        "月底入庫": False,
        "入庫明細": [],
        "發票明細": [],
        "提醒": [],
    }


def summarize(receipts, invoices, conversion, prices):
    summary = {}

    # --- 3-1：處理入庫紀錄 ---
    for row in receipts:
        if not in_month(row["入庫日期"]):
            continue

        item = row["品項"]
        date = row["入庫日期"]
        ordered = int(row["叫貨數量"])
        received = int(row["實收數量"])

        if item not in conversion:
            print(f"⚠️ {item} 不在單位換算表中，請先補上換算率")
            continue

        rate = conversion[item]["換算率"]
        unit = conversion[item]["計價單位"]

        if item not in summary:
            summary[item] = new_item(row["廠商"], unit)
        data = summary[item]

        qty = received * rate                  # 箱 → 計價單位
        price = get_price(prices, item, date)  # 依入庫日期查當期價格
        if price is None:
            data["提醒"].append(f"{date} 查不到當期價格，請更新價格表")
            price = 0
        amount = qty * price

        data["實收數量"] += qty
        data["應付金額"] += amount
        data["缺貨箱數"] += ordered - received
        if int(date[8:10]) >= EDGE_DAY:       # 取出「日」的部分
            data["月底入庫"] = True

        data["入庫明細"].append({
            "日期": date, "叫貨": ordered, "實收": received,
            "叫貨單位": conversion[item]["叫貨單位"],
            "數量": qty, "單價": price, "金額": amount,
        })

    # --- 3-2：處理發票 ---
    for row in invoices:
        if not in_month(row["發票日期"]):
            continue

        item = row["品項"]
        qty = int(row["數量"])
        price = float(row["單價"])
        amount = float(row["金額"])

        if item not in summary:
            summary[item] = new_item(row["廠商"], row["計價單位"])
        data = summary[item]

        data["發票數量"] += qty
        data["發票金額"] += amount
        invoice = {
            "發票號碼": row["發票號碼"], "日期": row["發票日期"],
            "數量": qty, "單價": price, "金額": amount,
            "問題": [],        # 這張發票本身的問題，報表上會標顏色
        }
        data["發票明細"].append(invoice)

        # 檢查 1：發票本身的金額有沒有算錯
        if abs(qty * price - amount) > TOLERANCE:
            data["提醒"].append(
                f"{row['發票號碼']} 金額 {amount:,.0f} ≠ {qty:,} × {price:g}")
            invoice["問題"].append(f"金額算錯，應為 {qty * price:,.0f}")

        # 檢查 2：單價和發票日當期的價格是否相同
        period_price = get_price(prices, item, row["發票日期"])
        if period_price is not None and period_price != price:
            data["提醒"].append(
                f"{row['發票號碼']} 單價 {price:g} ≠ 發票日當期價格 {period_price:g}")
            invoice["問題"].append(f"單價應為當期 {period_price:g}")

        # 檢查 3：發票單位是否和換算表一致
        if item in conversion and row["計價單位"] != conversion[item]["計價單位"]:
            data["提醒"].append(
                f"{row['發票號碼']} 計價單位為「{row['計價單位']}」，"
                f"換算表為「{conversion[item]['計價單位']}」")

    return summary


# ==========================================================
# 步驟 4：判斷每個品項的對帳結果
# ==========================================================
def judge(data):
    qty_diff = data["發票數量"] - data["實收數量"]
    amount_diff = data["發票金額"] - data["應付金額"]
    notes = []

    if data["實收數量"] == 0 and data["發票數量"] > 0:
        result = "❌ 有發票無入庫"
        notes.append("系統沒有入庫紀錄，請向倉管或廠商確認")
    elif data["發票數量"] == 0:
        result = "📦 未開發票"
        notes.append("已入庫但尚未收到發票")
    elif qty_diff == 0 and abs(amount_diff) <= TOLERANCE:
        result = "✅ 可請款"
    else:
        result = "⚠️ 有差異"
        if qty_diff > 0:
            notes.append(f"發票比實收多 {qty_diff:,} {data['計價單位']}")
        elif qty_diff < 0:
            notes.append(f"發票比實收少 {-qty_diff:,} {data['計價單位']}")
        if abs(amount_diff) > TOLERANCE:
            notes.append(f"金額差 {amount_diff:+,.0f} 元")

    # 補充說明：缺貨、月底入庫、發票錯誤
    if data["缺貨箱數"] > 0:
        notes.append(f"本月缺貨 {data['缺貨箱數']} 箱")
        if qty_diff > 0:
            notes.append("請確認廠商是否照叫貨量請款")
    if data["月底入庫"] and qty_diff < 0:
        notes.append("月底入庫的貨可能下個月才開發票")
    notes = notes + data["提醒"]

    return result, qty_diff, amount_diff, "；".join(notes)


# ==========================================================
# 步驟 5：輸出月結彙總報表
# ==========================================================
def save_summary(summary, file_name):
    header = ["廠商", "品項", "計價單位", "實收數量", "發票數量", "數量差異",
              "應付金額", "發票金額", "金額差異", "缺貨箱數", "對帳結果", "說明"]
    with open(OUTPUT_FOLDER + file_name, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for item in summary:
            data = summary[item]
            result, qty_diff, amount_diff, note = judge(data)
            writer.writerow([
                data["廠商"], item, data["計價單位"],
                data["實收數量"], data["發票數量"], qty_diff,
                round(data["應付金額"]), round(data["發票金額"]), round(amount_diff),
                data["缺貨箱數"], result, note,
            ])


# ==========================================================
# 步驟 6：查詢單一品項的請款對帳明細
# ==========================================================
def build_detail(item, data):
    result, qty_diff, amount_diff, note = judge(data)
    unit = data["計價單位"]
    lines = []
    lines.append(f"【{item}　{MONTH} 請款對帳明細】　廠商：{data['廠商']}")
    lines.append("")
    lines.append("入庫：")
    if len(data["入庫明細"]) == 0:
        lines.append("  （無入庫紀錄）")
    for r in data["入庫明細"]:
        text = (f"  {r['日期']}　{r['實收']} {r['叫貨單位']} = {r['數量']:,} {unit}"
                f" × {r['單價']:g} = {r['金額']:,.0f}")
        if r["叫貨"] > r["實收"]:
            text += f"　（叫貨 {r['叫貨']}，缺貨 {r['叫貨'] - r['實收']}）"
        lines.append(text)
    lines.append(f"  實收合計 {data['實收數量']:,} {unit}，應付 {data['應付金額']:,.0f} 元")
    lines.append("")
    lines.append("發票：")
    if len(data["發票明細"]) == 0:
        lines.append("  （尚未收到發票）")
    for v in data["發票明細"]:
        lines.append(f"  {v['發票號碼']}　{v['日期']}　{v['數量']:,} {unit}"
                     f" × {v['單價']:g} = {v['金額']:,.0f}")
    lines.append(f"  發票合計 {data['發票數量']:,} {unit}，{data['發票金額']:,.0f} 元")
    lines.append("")
    lines.append(f"結果：{result}")
    if note != "":
        lines.append(f"說明：{note}")
    return lines


def query_items(summary):
    print("\n===== 查詢單一品項明細 =====")
    print("可查詢的品項：" + "、".join(summary.keys()))
    while True:
        item = input("\n請輸入品項名稱（直接按 Enter 結束）：").strip()
        if item == "":
            break
        if item not in summary:
            print(f"找不到「{item}」，請確認品項名稱")
            continue

        lines = build_detail(item, summary[item])
        print()
        for line in lines:
            print(line)

        # 同時存成文字檔，方便請款時附上或和廠商確認
        file_name = f"detail_{MONTH}_{item}.txt"
        with open(OUTPUT_FOLDER + file_name, "w", encoding="utf-8") as f:
            for line in lines:
                f.write(line + "\n")
        print(f"\n（已存成 {OUTPUT_FOLDER}{file_name}）")


# ==========================================================
# 步驟 7：款項正確的品項，依廠商產出 HTML 請款單
# ==========================================================
def load_vendors():
    vendors = {}
    for row in read_csv("vendors.csv"):
        vendors[row["廠商"]] = row
    return vendors


def calc_tax(amount):
    # 四捨五入到元（加 0.5 再取整數，避免 Python round() 的特殊進位方式）
    return int(amount * TAX_RATE + 0.5)


def build_payment_request_html(vendor, ok_lines, info):
    # 依廠商資料和可請款的發票，組出一張 A4 請款單的 HTML
    # （命令列版和 Streamlit App 版都共用這個函式）
    # 7-2：組出發票明細的表格列，並加總金額
    rows_html = ""
    total_net = 0
    total_tax = 0
    for v, item, unit in ok_lines:
        net = round(v["金額"])
        tax = calc_tax(net)
        total_net += net
        total_tax += tax
        rows_html += (
            f"<tr><td>{v['發票號碼']}</td><td>{item}</td>"
            f"<td class='num'>{v['數量']:,} {unit}</td><td class='num'>{v['單價']:g}</td>"
            f"<td class='num'>{net:,}</td><td class='num'>{tax:,}</td>"
            f"<td class='num'>{net + tax:,}</td></tr>\n")

    # 7-3：組成完整的 HTML 頁面（版面固定為 A4 直式，簽核欄置底）
    page = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<title>請款單 {vendor} {MONTH}</title>
<style>
  /* 列印時：A4 直式，四邊留白 15mm */
  @page {{ size: A4 portrait; margin: 15mm; }}
  body {{ font-family: "Microsoft JhengHei", "PingFang TC", sans-serif; color: #222; background: #e9e9e9; margin: 0; padding: 20px 0; }}
  /* 螢幕上：模擬一張 A4 紙（寬 210mm、高 297mm，內距 15mm） */
  /* display: flex 搭配 .sign 的 margin-top: auto，讓簽核欄固定在頁面最下方 */
  .page {{ width: 210mm; min-height: 297mm; padding: 15mm; margin: 0 auto; background: #fff; box-sizing: border-box; box-shadow: 0 0 4px rgba(0,0,0,0.2); display: flex; flex-direction: column; }}
  h1 {{ text-align: center; letter-spacing: 8px; margin-top: 0; margin-bottom: 4px; }}
  .sub {{ text-align: center; color: #666; margin-top: 0; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 14px; }}
  th, td {{ border: 1px solid #999; padding: 6px 8px; }}
  th {{ background: #f0f0f0; }}
  .info td:nth-child(odd) {{ background: #f7f7f7; width: 16%; }}
  .num {{ text-align: right; }}
  .total td {{ font-weight: bold; background: #fafafa; }}
  /* 簽核欄：和上方表格同寬，固定在頁面最下方 */
  .sign {{ margin-top: auto; margin-bottom: 0; }}
  .sign td {{ height: 70px; vertical-align: top; width: 33%; }}
  .note {{ font-size: 12px; color: #888; margin: 8px 0 0; }}
  tr {{ page-break-inside: avoid; }}
  /* 列印時拿掉灰色背景與陰影；A4 扣掉上下留白 30mm，內容高度約 266mm */
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .page {{ width: auto; min-height: 266mm; padding: 0; box-shadow: none; }}
  }}
</style>
</head>
<body>
<div class="page">
<h1>請款單</h1>
<p class="sub">{MONTH} 月結</p>

<table class="info">
<tr><td>請款日期</td><td>{REQUEST_DATE}</td><td>月結天數</td><td>月結 {info['月結天數']} 天</td></tr>
<tr><td>廠商名稱</td><td>{vendor}</td><td>廠商統編</td><td>{info['統一編號']}</td></tr>
<tr><td>匯款銀行</td><td>{info['銀行']}</td><td>匯款帳號</td><td>{info['匯款帳號']}</td></tr>
<tr><td>戶名</td><td colspan="3">{info['戶名']}</td></tr>
</table>

<table>
<tr><th>發票號碼</th><th>品項</th><th>數量</th><th>單價</th><th>未稅金額</th><th>稅額</th><th>合計</th></tr>
{rows_html}<tr class="total"><td colspan="4">總計</td><td class="num">{total_net:,}</td><td class="num">{total_tax:,}</td><td class="num">{total_net + total_tax:,}</td></tr>
</table>
<p class="note">本請款單由月結發票自動核對工具產生，僅列入數量與金額核對相符的品項。</p>

<table class="sign">
<tr><th>請款人</th><th>主管簽核</th><th>會計確認</th></tr>
<tr><td>{REQUESTER}</td><td></td><td></td></tr>
</table>
</div>
</body>
</html>
"""
    return page, total_net, total_tax


def save_payment_requests(summary, vendors):
    # 7-1：依廠商分組，分成「可請款」和「本次暫緩」
    groups = {}
    for item in summary:
        data = summary[item]
        vendor = data["廠商"]
        if vendor not in groups:
            groups[vendor] = {"可請款": [], "暫緩": []}
        result, qty_diff, amount_diff, note = judge(data)
        if result == "✅ 可請款":
            for v in data["發票明細"]:
                groups[vendor]["可請款"].append([v, item, data["計價單位"]])
        else:
            groups[vendor]["暫緩"].append([item, result, note])

    files = []
    for vendor in groups:
        ok_lines = groups[vendor]["可請款"]
        hold_lines = groups[vendor]["暫緩"]

        # 暫緩的品項只顯示在系統畫面上，不放進請款單
        if len(hold_lines) > 0:
            print(f"  {vendor}　本次暫緩 {len(hold_lines)} 項（待確認後另行請款）：")
            for item, result, note in hold_lines:
                print(f"    - {item}　{result}　{note}")

        if len(ok_lines) == 0:
            print(f"  {vendor}：本月沒有可請款的品項，不產生請款單\n")
            continue
        if vendor not in vendors:
            print(f"  ⚠️ {vendor} 不在廠商資料 vendors.csv 中，無法產生請款單")
            continue
        info = vendors[vendor]

        page, total_net, total_tax = build_payment_request_html(vendor, ok_lines, info)
        file_name = f"payment_request_{MONTH}_{vendor}.html"
        with open(OUTPUT_FOLDER + file_name, "w", encoding="utf-8") as f:
            f.write(page)
        files.append(file_name)
        print(f"  {vendor}：請款單已產生，合計 {total_net + total_tax:,} 元"
              f"（未稅 {total_net:,}＋稅 {total_tax:,}）\n")
    return files


# ==========================================================
# 步驟 8：產生完整的 HTML 對帳報表
# ==========================================================
def badge(result):
    # 依對帳結果決定標籤顏色
    if result == "✅ 可請款":
        css = "ok"
    elif result == "⚠️ 有差異":
        css = "warn"
    elif result == "❌ 有發票無入庫":
        css = "bad"
    else:
        css = "wait"
    return f"<span class='badge {css}'>{result}</span>"


def guess_reason(data, qty_diff, amount_diff):
    # 依差異的情況，用白話推測「可能差在哪裡」
    reasons = []
    if data["實收數量"] == 0 and data["發票數量"] > 0:
        reasons.append("系統沒有入庫紀錄：可能倉管漏登，或廠商開錯品項")
        return "；".join(reasons)
    if qty_diff > 0 and data["缺貨箱數"] > 0:
        reasons.append(f"廠商缺貨 {data['缺貨箱數']} 箱，卻照叫貨量請款")
    elif qty_diff > 0:
        reasons.append("發票數量多於實收：可能重複請款或多請")
    if qty_diff < 0 and data["月底入庫"]:
        reasons.append("月底入庫的貨還沒開發票，可能下個月才開")
    elif qty_diff < 0:
        reasons.append("發票數量少於實收：可能漏開發票")
    for v in data["發票明細"]:
        for problem in v["問題"]:
            reasons.append(f"{v['發票號碼']} {problem}")
    if len(reasons) == 0 and abs(amount_diff) > TOLERANCE:
        reasons.append("數量相同但金額不同：請確認單價")
    return "；".join(reasons)


def save_html_report(summary, request_files):
    # 8-1：計算摘要數字，並依廠商分組
    count = {}
    vendor_data = {}
    for item in summary:
        data = summary[item]
        result, qty_diff, amount_diff, note = judge(data)
        count[result] = count.get(result, 0) + 1
        vendor = data["廠商"]
        if vendor not in vendor_data:
            vendor_data[vendor] = {"可請款": 0, "待確認": 0, "暫緩": []}
        if result == "✅ 可請款":
            vendor_data[vendor]["可請款"] += data["發票金額"]
        else:
            vendor_data[vendor]["待確認"] += data["發票金額"]
            vendor_data[vendor]["暫緩"].append([item, result, note])

    # 8-2：摘要卡片
    cards_html = f"<div class='card'><p>核對品項</p><b>{len(summary)}</b></div>\n"
    for result in ["✅ 可請款", "⚠️ 有差異", "❌ 有發票無入庫", "📦 未開發票"]:
        if result in count:
            cards_html += f"<div class='card'><p>{badge(result)}</p><b>{count[result]}</b></div>\n"

    # 8-3：各廠商金額與請款單連結
    vendor_html = ""
    for vendor in vendor_data:
        v = vendor_data[vendor]
        file_name = f"payment_request_{MONTH}_{vendor}.html"
        if file_name in request_files:
            link = f"<a href='{file_name}'>開啟請款單</a>"
        else:
            link = "<span class='muted'>本月無請款單</span>"
        vendor_html += (f"<tr><td>{vendor}</td><td class='num'>{v['可請款']:,.0f}</td>"
                        f"<td class='num'>{v['待確認']:,.0f}</td><td>{link}</td></tr>\n")

    # 8-4：對帳總表（點品項名稱跳到下方明細）
    table_html = ""
    for item in summary:
        data = summary[item]
        result, qty_diff, amount_diff, note = judge(data)
        unit = data["計價單位"]
        if abs(amount_diff) <= TOLERANCE:
            diff_text = "0"
            diff_css = "num"
        else:
            diff_text = f"{amount_diff:+,.0f}"
            diff_css = "num alert"          # 有差異：醒目的提醒色

        # 數量不同時，發票數量也標上提醒色
        if qty_diff != 0:
            qty_css = "num alert"
        else:
            qty_css = "num"

        # 有問題的整列加上淡色底，方便一眼找到
        if result == "✅ 可請款":
            row_css = ""
            reason = ""
        else:
            row_css = " class='row-warn'"
            reason = guess_reason(data, qty_diff, amount_diff)

        table_html += (
            f"<tr{row_css}><td><a href='#{item}'>{item}</a></td><td>{data['廠商']}</td>"
            f"<td class='num'>{data['實收數量']:,} {unit}</td>"
            f"<td class='{qty_css}'>{data['發票數量']:,} {unit}</td>"
            f"<td class='num'>{data['應付金額']:,.0f}</td>"
            f"<td class='num'>{data['發票金額']:,.0f}</td>"
            f"<td class='{diff_css}'>{diff_text}</td>"
            f"<td>{badge(result)}</td><td class='reason'>{reason}</td></tr>\n")

    # 8-5：本次暫緩請款（只在系統報表中顯示，不放進請款單）
    hold_html = ""
    for vendor in vendor_data:
        for item, result, note in vendor_data[vendor]["暫緩"]:
            hold_html += (f"<tr><td>{vendor}</td><td><a href='#{item}'>{item}</a></td>"
                          f"<td>{badge(result)}</td><td>{note}</td></tr>\n")
    if hold_html == "":
        hold_html = "<tr><td colspan='4' class='muted'>本月沒有暫緩的品項</td></tr>\n"

    # 8-6：每個品項的明細
    detail_html = ""
    for item in summary:
        data = summary[item]
        result, qty_diff, amount_diff, note = judge(data)
        unit = data["計價單位"]

        receipt_rows = ""
        for r in data["入庫明細"]:
            short = ""
            if r["叫貨"] > r["實收"]:
                short = f"缺貨 {r['叫貨'] - r['實收']} {r['叫貨單位']}"
            # 缺貨的那一列，實收和備註標上提醒色
            if short != "":
                got_css = "num alert"
                short_css = "alert"
            else:
                got_css = "num"
                short_css = ""
            receipt_rows += (
                f"<tr><td>{r['日期']}</td><td class='num'>{r['叫貨']} {r['叫貨單位']}</td>"
                f"<td class='{got_css}'>{r['實收']} {r['叫貨單位']}</td>"
                f"<td class='num'>{r['數量']:,} {unit}</td><td class='num'>{r['單價']:g}</td>"
                f"<td class='num'>{r['金額']:,.0f}</td><td class='{short_css}'>{short}</td></tr>\n")
        if receipt_rows == "":
            receipt_rows = "<tr><td colspan='7' class='muted'>無入庫紀錄</td></tr>\n"

        invoice_rows = ""
        for v in data["發票明細"]:
            # 單價錯的標單價格、金額算錯的標金額格
            price_css = "num"
            amount_css = "num"
            for problem in v["問題"]:
                if "單價" in problem:
                    price_css = "num alert"
                if "金額" in problem:
                    amount_css = "num alert"
            invoice_rows += (
                f"<tr><td>{v['發票號碼']}</td><td>{v['日期']}</td>"
                f"<td class='num'>{v['數量']:,} {unit}</td><td class='{price_css}'>{v['單價']:g}</td>"
                f"<td class='{amount_css}'>{v['金額']:,.0f}</td>"
                f"<td class='reason'>{'；'.join(v['問題'])}</td></tr>\n")
        if invoice_rows == "":
            invoice_rows = "<tr><td colspan='6' class='muted'>尚未收到發票</td></tr>\n"

        # 有差異的品項：用醒目的方塊說明可能差在哪裡
        note_html = ""
        if result != "✅ 可請款":
            reason = guess_reason(data, qty_diff, amount_diff)
            note_html = (f"<p class='reason-box'><b>可能差在哪裡：</b>{reason}"
                         f"<br><span class='small'>差異：數量 {qty_diff:+,} {unit}，"
                         f"金額 {amount_diff:+,.0f} 元</span></p>")
        elif note != "":
            note_html = f"<p class='note-box'>{note}</p>"

        detail_html += f"""
<section id="{item}" class="detail">
<h3>{item}　<span class="muted">{data['廠商']}</span>　{badge(result)}</h3>
<p class="label">入庫（依入庫日期查當期價格）</p>
<table>
<tr><th>入庫日期</th><th>叫貨</th><th>實收</th><th>換算數量</th><th>當期單價</th><th>應付金額</th><th>備註</th></tr>
{receipt_rows}<tr class="total"><td colspan="3">合計</td><td class="num">{data['實收數量']:,} {unit}</td><td></td><td class="num">{data['應付金額']:,.0f}</td><td></td></tr>
</table>
<p class="label">發票</p>
<table>
<tr><th>發票號碼</th><th>發票日期</th><th>數量</th><th>單價</th><th>金額</th><th>問題</th></tr>
{invoice_rows}<tr class="total"><td colspan="2">合計</td><td class="num">{data['發票數量']:,} {unit}</td><td></td><td class="num">{data['發票金額']:,.0f}</td><td></td></tr>
</table>
{note_html}
<p><a href="#top">↑ 回到總表</a></p>
</section>
"""

    # 8-7：組成完整頁面
    page = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<title>月結發票核對報表 {MONTH}</title>
<style>
  body {{ font-family: "Microsoft JhengHei", "PingFang TC", sans-serif; color: #222; background: #f4f4f4; margin: 0; }}
  .wrap {{ max-width: 1000px; margin: 0 auto; padding: 24px; }}
  header {{ display: flex; justify-content: space-between; align-items: baseline; }}
  h1 {{ margin: 0; font-size: 24px; }}
  h2 {{ font-size: 18px; margin: 32px 0 10px; border-left: 4px solid #1F5FA8; padding-left: 8px; color: #13365F; }}
  h3 {{ font-size: 16px; margin: 0 0 8px; }}
  .muted {{ color: #888; font-weight: normal; }}
  .cards {{ display: flex; gap: 12px; margin-top: 16px; }}
  .card {{ flex: 1; background: #fff; border: 1px solid #ddd; border-radius: 8px; padding: 12px 16px; }}
  .card p {{ margin: 0 0 4px; font-size: 13px; color: #666; }}
  .card b {{ font-size: 26px; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 14px; margin-bottom: 8px; }}
  th, td {{ border: 1px solid #ddd; padding: 7px 9px; text-align: left; }}
  th {{ background: #eee; }}
  .num {{ text-align: right; }}
  .total td {{ font-weight: bold; background: #fafafa; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 13px; white-space: nowrap; }}
  .ok {{ background: #e3f4e1; color: #2d6a26; }}
  .warn {{ background: #DCEAF9; color: #1F4E8C; }}
  .bad {{ background: #C9DCF3; color: #0B3A70; }}
  .wait {{ background: #e6eefb; color: #1d4f91; }}
  .warn-text {{ color: #8a5a00; }}
  .detail {{ background: #fff; border: 1px solid #ddd; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
  .detail table {{ background: #fff; }}
  .label {{ margin: 12px 0 4px; font-size: 13px; color: #666; }}
  .note-box {{ background: #f7f7f7; border-radius: 6px; padding: 8px 12px; margin: 10px 0; }}
  /* 整體藍色系；只有差異數字用淡紅底、深紅粗體字 */
  td.alert {{ background: #FAD4D0; color: #A61B1B; font-weight: bold; }}
  tr.row-warn td {{ background: #F5F9FE; }}
  tr.row-warn td.alert {{ background: #FAD4D0; }}
  .reason {{ font-size: 13px; color: #1F4E8C; }}
  .reason-box {{ background: #E8F1FB; border-left: 5px solid #1F5FA8; padding: 10px 14px; margin: 10px 0; color: #13365F; }}
  .small {{ font-size: 13px; }}
  a {{ color: #1d5fa5; }}
  @media print {{ body {{ background: #fff; }} .detail {{ page-break-inside: avoid; }} }}
</style>
</head>
<body>
<div class="wrap" id="top">
<header>
<h1>月結發票核對報表　{MONTH}</h1>
<span class="muted">產出日期 {REQUEST_DATE}</span>
</header>

<div class="cards">
{cards_html}</div>

<h2>各廠商金額與請款單</h2>
<table>
<tr><th>廠商</th><th>可請款金額（未稅）</th><th>待確認金額（未稅）</th><th>請款單</th></tr>
{vendor_html}</table>

<h2>對帳總表</h2>
<p class="muted">點品項名稱可查看該品項的明細</p>
<table>
<tr><th>品項</th><th>廠商</th><th>實收</th><th>發票</th><th>應付金額</th><th>發票金額</th><th>金額差</th><th>結果</th><th style="width:24%">可能差在哪裡</th></tr>
{table_html}</table>

<h2>本次暫緩請款</h2>
<p class="muted">以下品項待確認後另行請款，不列入本月請款單</p>
<table>
<tr><th>廠商</th><th>品項</th><th>結果</th><th>說明</th></tr>
{hold_html}</table>

<h2>品項明細</h2>
{detail_html}
</div>
</body>
</html>
"""
    file_name = f"report_{MONTH}.html"
    with open(OUTPUT_FOLDER + file_name, "w", encoding="utf-8") as f:
        f.write(page)
    return file_name


# ==========================================================
# 主程式
# ==========================================================
def main():
    print(f"===== 月結發票自動核對工具　{MONTH} =====\n")

    conversion = load_conversion()
    prices = read_csv("price_table.csv")
    receipts = read_csv("receipts.csv")
    invoices = read_csv("invoices.csv")
    print(f"讀取：入庫 {len(receipts)} 筆、發票 {len(invoices)} 筆、"
          f"換算表 {len(conversion)} 項、價格表 {len(prices)} 筆\n")

    summary = summarize(receipts, invoices, conversion, prices)

    # 依品項印出結果，同時累計各結果的數量與各廠商金額
    count = {}
    vendor_ok = {}       # 各廠商「可請款」的金額
    vendor_check = {}    # 各廠商「待確認」的發票金額
    for item in summary:
        data = summary[item]
        result, qty_diff, amount_diff, note = judge(data)
        print(f"{item:<8}{result}　{note}")

        count[result] = count.get(result, 0) + 1
        vendor = data["廠商"]
        if result == "✅ 可請款":
            vendor_ok[vendor] = vendor_ok.get(vendor, 0) + data["發票金額"]
        else:
            vendor_check[vendor] = vendor_check.get(vendor, 0) + data["發票金額"]

    save_summary(summary, f"monthly_summary_{MONTH}.csv")

    print("\n===== 對帳摘要 =====")
    for result in count:
        print(f"  {result}：{count[result]} 項")
    print("\n各廠商金額：")
    vendors = []
    for item in summary:
        if summary[item]["廠商"] not in vendors:
            vendors.append(summary[item]["廠商"])
    for vendor in vendors:
        ok = vendor_ok.get(vendor, 0)
        check = vendor_check.get(vendor, 0)
        print(f"  {vendor}：可請款 {ok:,.0f} 元，待確認 {check:,.0f} 元")
    print(f"\n彙總報表已輸出：{OUTPUT_FOLDER}monthly_summary_{MONTH}.csv")

    print("\n===== 產生請款單 =====")
    vendors = load_vendors()
    request_files = save_payment_requests(summary, vendors)

    report_file = save_html_report(summary, request_files)
    print(f"完整報表已輸出：{OUTPUT_FOLDER}{report_file}（用瀏覽器開啟）")

    query_items(summary)
    print("\n對帳結束")


# 直接執行 main.py 時才啟動；被 app.py 引用時不會自動執行
if __name__ == "__main__":
    main()

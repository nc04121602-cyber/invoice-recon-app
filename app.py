# ==========================================================
# 月結發票對帳 App（Streamlit 版）
# 執行方式：點兩下「啟動App.bat」，或輸入  python -m streamlit run app.py
#
# 對帳的計算全部沿用 main.py；這個檔案只負責「畫面」：
#   左邊：主儀表板（系統入庫資料＋對帳結果），比對正確時出現「產生請款單」
#   右邊：發票輸入（手動輸入、匯入 CSV、照片辨識）
# ==========================================================

from datetime import date

import streamlit as st
import streamlit.components.v1 as components

import main as core
import app_helpers as helpers

st.set_page_config(page_title="月結發票對帳", page_icon="🧾", layout="wide")

# ---------- 畫面樣式：藍色系；只有差異的數字用紅色 ----------
st.markdown("""
<style>
.cell { padding: 6px 4px; font-size: 15px; color: #1B2A3A; }
.num { text-align: right; }
/* 有差異的數字：淡紅底、深紅粗體字（整體藍色系中最醒目） */
.alert { background: #FAD4D0; color: #A61B1B; font-weight: bold; border-radius: 4px; padding: 6px 8px; text-align: right; }
.reason { color: #1F4E8C; font-size: 13px; }
.head { font-weight: bold; color: #1F4E8C; border-bottom: 2px solid #9DBCE0; padding-bottom: 4px; }
.reason-box { background: #E8F1FB; border-left: 5px solid #1F5FA8; padding: 10px 14px; border-radius: 4px; color: #13365F; }
</style>
""", unsafe_allow_html=True)

# ---------- 讀取系統資料 ----------
conversion, prices, receipts, vendors = helpers.load_system_data()
known_items = list(conversion.keys())
known_vendors = list(vendors.keys())

# session_state：Streamlit 每次操作都會從頭重跑程式，
# 輸入過的發票要放在 session_state 裡，才不會不見
if "invoices" not in st.session_state:
    st.session_state.invoices = []
if "request_vendor" not in st.session_state:
    st.session_state.request_vendor = None
if "ocr_fields" not in st.session_state:
    st.session_state.ocr_fields = None
    st.session_state.ocr_text = ""
if "messages" not in st.session_state:
    st.session_state.messages = []     # 重新整理畫面後要顯示的訊息


@st.cache_resource(show_spinner="第一次使用需要下載辨識模型，請稍候……")
def get_ocr_reader():
    # 文字辨識模型很大，用 cache_resource 讓它只載入一次
    import easyocr
    return easyocr.Reader(["ch_tra", "en"], gpu=False)


def refresh(messages):
    # 加入發票後重新整理畫面，左邊的對帳結果才會更新
    st.session_state.messages = messages
    st.rerun()


def add_invoice(invoice):
    # 加入一張發票；發票號碼重複就擋下來（避免重複請款）
    numbers = [v["發票號碼"] for v in st.session_state.invoices]
    if invoice["發票號碼"] in numbers:
        st.error(f"發票號碼 {invoice['發票號碼']} 已經存在，可能是重複請款，未加入")
        return False
    if not helpers.check_invoice_no(invoice["發票號碼"]):
        st.warning(f"{invoice['發票號碼']} 不是「2 個英文字母＋8 個數字」的格式，請再確認")
    st.session_state.invoices.append(invoice)
    st.session_state.request_vendor = None
    return True


# ==========================================================
# 側邊欄：篩選與範例資料
# ==========================================================
st.sidebar.header("🔍 篩選")
vendor_filter = st.sidebar.multiselect("廠商", known_vendors, default=known_vendors)
status_options = ["✅ 可請款", "⚠️ 有差異", "❌ 有發票無入庫", "⏳ 待輸入發票"]
status_filter = st.sidebar.multiselect("對帳結果", status_options, default=status_options)

st.sidebar.divider()
st.sidebar.header("🧪 示範用")
if st.sidebar.button("載入範例發票（10 張）", key="load_sample"):
    sample, errors = helpers.parse_invoice_csv(open("data/invoices.csv", "rb").read(), conversion)
    st.session_state.invoices = sample
    st.session_state.request_vendor = None
if st.sidebar.button("清空所有發票", key="clear_all"):
    st.session_state.invoices = []
    st.session_state.request_vendor = None
st.sidebar.caption("資料皆為模擬資料")

# ==========================================================
# 計算對帳結果（沿用 main.py 的 summarize）
# ==========================================================
summary = core.summarize(receipts, st.session_state.invoices, conversion, prices)
rows = helpers.build_results(summary)

left, right = st.columns([7, 3], gap="large")

# ==========================================================
# 左邊：主儀表板
# ==========================================================
with left:
    st.title("🧾 月結發票對帳")
    st.caption(f"對帳月份：{core.MONTH}　｜　系統入庫 {len(receipts)} 筆　｜　已輸入發票 {len(st.session_state.invoices)} 張")

    # --- 摘要數字 ---
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("✅ 可請款", sum(1 for r in rows if r["結果"] == "✅ 可請款"))
    m2.metric("⚠️ 有差異", sum(1 for r in rows if r["結果"] == "⚠️ 有差異"))
    m3.metric("❌ 有發票無入庫", sum(1 for r in rows if r["結果"] == "❌ 有發票無入庫"))
    m4.metric("⏳ 待輸入發票", sum(1 for r in rows if r["結果"] == "⏳ 待輸入發票"))

    # --- 對帳表格（依篩選條件顯示） ---
    st.subheader("對帳總表")
    shown = [r for r in rows if r["廠商"] in vendor_filter and r["結果"] in status_filter]
    widths = [1.3, 1.1, 1.2, 1.2, 1.1, 1.4, 2.6, 1.3]
    headers = ["品項", "廠商", "實收", "發票", "金額差", "結果", "可能差在哪裡", "動作"]
    for col, text in zip(st.columns(widths), headers):
        col.markdown(f"<div class='head'>{text}</div>", unsafe_allow_html=True)

    if len(shown) == 0:
        st.info("沒有符合篩選條件的品項")

    for r in shown:
        c = st.columns(widths)
        unit = r["計價單位"]
        c[0].markdown(f"<div class='cell'>{r['品項']}</div>", unsafe_allow_html=True)
        c[1].markdown(f"<div class='cell'>{r['廠商']}</div>", unsafe_allow_html=True)
        c[2].markdown(f"<div class='cell num'>{r['實收數量']:,} {unit}</div>", unsafe_allow_html=True)

        # 有發票、而且數量不同 → 紅色提醒
        qty_css = "alert" if (r["數量差"] != 0 and r["發票數量"] > 0) else "cell num"
        c[3].markdown(f"<div class='{qty_css}'>{r['發票數量']:,} {unit}</div>", unsafe_allow_html=True)

        if r["結果"] == "⏳ 待輸入發票":
            c[4].markdown("<div class='cell num'>—</div>", unsafe_allow_html=True)
        elif abs(r["金額差"]) > core.TOLERANCE:
            c[4].markdown(f"<div class='alert'>{r['金額差']:+,.0f}</div>", unsafe_allow_html=True)
        else:
            c[4].markdown("<div class='cell num'>0</div>", unsafe_allow_html=True)

        c[5].markdown(f"<div class='cell'>{r['結果']}</div>", unsafe_allow_html=True)
        c[6].markdown(f"<div class='reason'>{r['可能原因']}</div>", unsafe_allow_html=True)

        # 比對正確 → 最右邊出現「產生請款單」
        if r["結果"] == "✅ 可請款":
            if c[7].button("產生請款單", key=f"req_{r['品項']}", type="primary"):
                st.session_state.request_vendor = r["廠商"]

    # --- 請款單 ---
    vendor = st.session_state.request_vendor
    if vendor is not None:
        st.divider()
        ok_lines = helpers.vendor_ok_lines(summary, vendor)
        if len(ok_lines) == 0 or vendor not in vendors:
            st.warning(f"{vendor} 目前沒有可請款的品項")
        else:
            page, total_net, total_tax = core.build_payment_request_html(vendor, ok_lines, vendors[vendor])
            st.subheader(f"📄 {vendor} 請款單")
            st.caption(f"合計 {total_net + total_tax:,} 元（未稅 {total_net:,}＋稅 {total_tax:,}）"
                       "　｜　只列入這家廠商核對正確的品項")
            st.download_button("⬇️ 下載請款單（HTML，可用瀏覽器開啟後列印）", page,
                               file_name=f"請款單_{core.MONTH}_{vendor}.html", mime="text/html")
            components.html(page, height=1160, scrolling=True)

    # --- 品項明細（選了才顯示，避免一次全部攤開） ---
    st.divider()
    st.subheader("品項明細")
    item_names = [r["品項"] for r in rows]
    picked = st.selectbox("選擇要查看的品項", item_names)
    if picked:
        data = summary[picked]
        result, qty_diff, amount_diff, note = core.judge(data)
        unit = data["計價單位"]
        a, b = st.columns(2)
        with a:
            st.markdown("**入庫（依入庫日期查當期價格）**")
            st.dataframe([{
                "入庫日期": x["日期"], "叫貨": f"{x['叫貨']} {x['叫貨單位']}",
                "實收": f"{x['實收']} {x['叫貨單位']}", "換算數量": f"{x['數量']:,} {unit}",
                "當期單價": x["單價"], "應付金額": round(x["金額"]),
                "缺貨": x["叫貨"] - x["實收"],
            } for x in data["入庫明細"]], hide_index=True)
        with b:
            st.markdown("**發票**")
            st.dataframe([{
                "發票號碼": v["發票號碼"], "發票日期": v["日期"],
                "數量": f"{v['數量']:,} {unit}", "單價": v["單價"],
                "金額": round(v["金額"]), "問題": "；".join(v["問題"]),
            } for v in data["發票明細"]], hide_index=True)
        if result not in ["✅ 可請款", "📦 未開發票"]:
            reason = core.guess_reason(data, qty_diff, amount_diff)
            st.markdown(f"<div class='reason-box'><b>可能差在哪裡：</b>{reason}<br>"
                        f"差異：數量 {qty_diff:+,} {unit}，金額 {amount_diff:+,.0f} 元</div>",
                        unsafe_allow_html=True)

# ==========================================================
# 右邊：發票輸入
# ==========================================================
with right:
    st.subheader("📥 發票輸入")
    for kind, text in st.session_state.messages:
        if kind == "success":
            st.success(text)
        else:
            st.warning(text)
    st.session_state.messages = []

    tab_manual, tab_csv, tab_ocr = st.tabs(["手動輸入", "匯入 CSV", "照片辨識"])

    # --- 1. 手動輸入 ---
    with tab_manual:
        with st.form("manual_form", clear_on_submit=True):
            no = st.text_input("發票號碼", placeholder="AA00000001", key="m_no")
            d = st.date_input("發票日期", value=date(2026, 11, 1), key="m_date")
            v = st.selectbox("廠商", known_vendors, key="m_vendor")
            it = st.selectbox("品項", known_items, key="m_item")
            qty = st.number_input("數量（計價單位）", min_value=0, step=100, key="m_qty")
            price = st.number_input("單價", min_value=0.0, step=0.1, format="%.2f", key="m_price")
            amount = st.number_input("金額（留 0 會自動用數量 × 單價）", min_value=0.0,
                                     step=100.0, key="m_amount")
            if st.form_submit_button("加入比對", type="primary"):
                if no.strip() == "" or qty == 0:
                    st.error("請填寫發票號碼和數量")
                elif add_invoice(helpers.make_invoice(no, d.isoformat(), v, it, qty, price,
                                                      amount, conversion)):
                    refresh([("success", f"已加入發票 {no.strip().upper()}，對帳結果已更新")])

    # --- 2. 匯入 CSV ---
    with tab_csv:
        st.caption("必要欄位：發票號碼、發票日期、廠商、品項、數量、單價（金額可省略）")
        st.download_button("下載 CSV 範本", helpers.invoice_csv_template(),
                           file_name="發票匯入範本.csv", mime="text/csv")
        uploaded = st.file_uploader("選擇發票 CSV", type=["csv"], key="csv_upload")
        if uploaded is not None and st.button("匯入", key="csv_import"):
            new_invoices, errors = helpers.parse_invoice_csv(uploaded.getvalue(), conversion)
            existing = [x["發票號碼"] for x in st.session_state.invoices]
            added = 0
            for inv in new_invoices:
                if inv["發票號碼"] in existing:
                    errors.append(f"{inv['發票號碼']} 已經存在，可能是重複請款，未加入")
                    continue
                st.session_state.invoices.append(inv)
                existing.append(inv["發票號碼"])
                added += 1
            st.session_state.request_vendor = None
            refresh([("success", f"匯入 {added} 張發票，對帳結果已更新")]
                    + [("warning", e) for e in errors])

    # --- 3. 照片辨識 ---
    with tab_ocr:
        st.caption("上傳發票照片，系統會辨識文字並自動帶入欄位；辨識不一定準確，請確認後再加入。")
        image = st.file_uploader("選擇發票照片", type=["png", "jpg", "jpeg"], key="ocr_upload")
        if image is not None:
            st.image(image)
            if st.button("開始辨識", key="ocr_run"):
                # 先用 Tesseract（雲端版用這個）；沒有的話再試 easyocr（本機版）
                with st.spinner("辨識中……"):
                    text = helpers.ocr_with_tesseract(image.getvalue())
                if text is None:
                    try:
                        reader = get_ocr_reader()
                        with st.spinner("辨識中……"):
                            text = "\n".join(reader.readtext(image.getvalue(), detail=0))
                    except ImportError:
                        text = None
                if text is None:
                    st.error("這個環境沒有安裝文字辨識工具（Tesseract 或 easyocr），請改用手動輸入或匯入 CSV")
                else:
                    st.session_state.ocr_text = text
                    st.session_state.ocr_fields = helpers.parse_ocr_text(text, known_items, known_vendors)

        fields = st.session_state.ocr_fields
        if fields is not None:
            with st.expander("辨識出的原始文字"):
                st.text(st.session_state.ocr_text)
            if fields["統一編號"]:
                st.caption(f"辨識到的統一編號：{fields['統一編號']}")
            with st.form("ocr_form"):
                st.markdown("**請確認辨識結果**")
                no = st.text_input("發票號碼", value=fields["發票號碼"], key="o_no")
                default_date = date.fromisoformat(fields["發票日期"]) if fields["發票日期"] else date(2026, 11, 1)
                d = st.date_input("發票日期", value=default_date, key="o_date")
                v_index = known_vendors.index(fields["廠商"]) if fields["廠商"] in known_vendors else 0
                v = st.selectbox("廠商", known_vendors, index=v_index, key="o_vendor")
                i_index = known_items.index(fields["品項"]) if fields["品項"] in known_items else 0
                it = st.selectbox("品項", known_items, index=i_index, key="o_item")
                qty = st.number_input("數量（計價單位）", min_value=0, step=100,
                                      value=int(fields["數量"] or 0), key="o_qty")
                price = st.number_input("單價", min_value=0.0, step=0.1, format="%.2f",
                                        value=float(fields["單價"] or 0), key="o_price")
                amount = st.number_input("金額", min_value=0.0, step=100.0,
                                         value=float(fields["金額"] or 0), key="o_amount")
                if st.form_submit_button("確認並加入比對", type="primary"):
                    if no.strip() == "" or qty == 0:
                        st.error("請填寫發票號碼和數量")
                    elif add_invoice(helpers.make_invoice(no, d.isoformat(), v, it, qty, price,
                                                          amount, conversion)):
                        st.session_state.ocr_fields = None
                        refresh([("success", f"已加入發票 {no.strip().upper()}，對帳結果已更新")])

    # --- 已輸入的發票 ---
    st.divider()
    st.markdown(f"**已輸入的發票（{len(st.session_state.invoices)} 張）**")
    if len(st.session_state.invoices) > 0:
        st.dataframe([{
            "發票號碼": v["發票號碼"], "品項": v["品項"],
            "數量": v["數量"], "單價": v["單價"], "金額": round(v["金額"]),
        } for v in st.session_state.invoices], hide_index=True)
        if st.button("刪除最後一張", key="delete_last"):
            st.session_state.invoices.pop()
            st.session_state.request_vendor = None
            st.rerun()
    else:
        st.caption("還沒有發票。可以手動輸入、匯入 CSV、上傳照片，或在左側載入範例發票。")

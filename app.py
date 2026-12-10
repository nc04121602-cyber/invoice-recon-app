# ==========================================================
# 月結發票對帳 App（Streamlit 版）
# 執行方式：點兩下「啟動App.bat」，或輸入  python -m streamlit run app.py
#
# 對帳的計算全部沿用 main.py；這個檔案只負責「畫面」：
#   左邊：主儀表板（系統入庫資料＋對帳結果），比對正確時出現「產生請款單」
#   右邊：發票輸入（手動輸入、匯入 CSV）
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
/* ===== 對帳表格 ===== */
.cell { padding: 6px 4px; font-size: 15px; color: #1B2A3A; white-space: nowrap; }
.num { text-align: right; }
.sub { display: block; font-size: 12px; color: #6B7A8C; }           /* 品項下方的廠商小字 */
/* 有差異的數字：淡紅底、深紅粗體字（整體藍色系中最醒目） */
.alert { background: #FAD4D0; color: #A61B1B; font-weight: bold; border-radius: 4px;
         padding: 6px 8px; text-align: right; white-space: nowrap; }
.reason { color: #1F4E8C; font-size: 13px; }
.head { font-weight: bold; color: #1F4E8C; border-bottom: 2px solid #9DBCE0; padding-bottom: 4px; white-space: nowrap; }
.reason-box { background: #E8F1FB; border-left: 5px solid #1F5FA8; padding: 10px 14px; border-radius: 4px; color: #13365F; }

/* ===== Streamlit 內建元件改成藍色 =====
   這部分依賴 Streamlit 內部的命名，Streamlit 更新版本後可能需要調整 */
/* 主要按鈕：產生請款單、加入比對 */
button[kind="primary"], [data-testid="stBaseButton-primary"] {
    background-color: #1F5FA8 !important; border-color: #1F5FA8 !important; color: #FFFFFF !important; }
button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover {
    background-color: #174A84 !important; border-color: #174A84 !important; }
/* 一般按鈕：清空所有發票、刪除、下載（滑鼠移上去時變藍） */
button[kind="secondary"]:hover, [data-testid="stBaseButton-secondary"]:hover {
    border-color: #1F5FA8 !important; color: #1F5FA8 !important; }
/* 分頁：選中的文字和底線 */
.stTabs [data-baseweb="tab"][aria-selected="true"] { color: #1F5FA8 !important; }
.stTabs [data-baseweb="tab-highlight"] { background-color: #1F5FA8 !important; }
/* 輸入框點選時的外框 */
[data-baseweb="input"]:focus-within, [data-baseweb="select"] > div:focus-within {
    border-color: #1F5FA8 !important; }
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
if "messages" not in st.session_state:
    st.session_state.messages = []     # 重新整理畫面後要顯示的訊息


def refresh(messages):
    # 匯入發票後重新整理畫面，左邊的對帳結果才會更新
    st.session_state.messages = messages
    st.rerun()


def try_add(invoice):
    # 加入一張發票；發票號碼重複就擋下來（避免重複請款）
    # 回傳：是否加入成功、要顯示的訊息
    numbers = [v["發票號碼"] for v in st.session_state.invoices]
    if invoice["發票號碼"] in numbers:
        return False, [("error", f"發票號碼 {invoice['發票號碼']} 已經存在，可能是重複請款，未加入")]
    messages = []
    if not helpers.check_invoice_no(invoice["發票號碼"]):
        messages.append(("warning", f"{invoice['發票號碼']} 不是「2 個英文字母＋8 個數字」的格式，請再確認"))
    st.session_state.invoices.append(invoice)
    st.session_state.request_vendor = None
    messages.append(("success", f"已加入發票 {invoice['發票號碼']}，對帳結果已更新"))
    return True, messages


# 以下三個函式是「按鈕按下去要做的事」（on_click），
# Streamlit 會在畫面重新整理之前先執行它們，所以左邊的結果會馬上更新
def add_manual():
    s = st.session_state
    if s.m_no.strip() == "" or s.m_qty == 0 or s.m_price == 0:
        s.messages = [("error", "請填寫發票號碼、數量和單價")]
        return
    invoice = helpers.make_invoice(s.m_no, s.m_date.isoformat(), s.m_vendor, s.m_item,
                                   s.m_qty, s.m_price, s.m_amount, conversion)
    ok, s.messages = try_add(invoice)
    if ok:                      # 加入成功後清空欄位，方便輸入下一張
        s.m_no = ""
        s.m_qty = 0
        s.m_price = 0.0
        s.m_amount = 0.0


def delete_invoice(invoice_no):
    st.session_state.invoices = [v for v in st.session_state.invoices
                                 if v["發票號碼"] != invoice_no]
    st.session_state.request_vendor = None
    st.session_state.messages = [("success", f"已刪除發票 {invoice_no}")]


def clear_invoices():
    st.session_state.invoices = []
    st.session_state.request_vendor = None
    st.session_state.messages = [("success", "已清空所有發票")]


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
    st.caption(f"對帳月份：{core.MONTH}　｜　系統入庫 {len(receipts)} 筆　｜　已輸入發票 {len(st.session_state.invoices)} 張　｜　資料皆為模擬資料")

    # --- 摘要數字 ---
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("✅ 可請款", sum(1 for r in rows if r["結果"] == "✅ 可請款"))
    m2.metric("⚠️ 有差異", sum(1 for r in rows if r["結果"] == "⚠️ 有差異"))
    m3.metric("❌ 有發票無入庫", sum(1 for r in rows if r["結果"] == "❌ 有發票無入庫"))
    m4.metric("⏳ 待輸入發票", sum(1 for r in rows if r["結果"] == "⏳ 待輸入發票"))

    # --- 對帳表格 ---
    st.subheader("對帳總表")
    shown = rows
    widths = [1.3, 1.2, 1.2, 1.0, 1.5, 2.6, 1.3]
    headers = ["品項", "實收", "發票", "金額差", "結果", "可能差在哪裡", "動作"]
    for col, text in zip(st.columns(widths), headers):
        col.markdown(f"<div class='head'>{text}</div>", unsafe_allow_html=True)

    if len(shown) == 0:
        st.info("目前沒有任何品項")

    for r in shown:
        c = st.columns(widths)
        unit = r["計價單位"]
        # 品項名稱下方用小字顯示廠商（少一欄，表格比較不擠）
        c[0].markdown(f"<div class='cell'>{r['品項']}<span class='sub'>{r['廠商']}</span></div>",
                      unsafe_allow_html=True)
        c[1].markdown(f"<div class='cell num'>{r['實收數量']:,} {unit}</div>", unsafe_allow_html=True)

        # 有發票、而且數量不同 → 紅色提醒
        qty_css = "alert" if (r["數量差"] != 0 and r["發票數量"] > 0) else "cell num"
        c[2].markdown(f"<div class='{qty_css}'>{r['發票數量']:,} {unit}</div>", unsafe_allow_html=True)

        if r["結果"] == "⏳ 待輸入發票":
            c[3].markdown("<div class='cell num'>—</div>", unsafe_allow_html=True)
        elif abs(r["金額差"]) > core.TOLERANCE:
            c[3].markdown(f"<div class='alert'>{r['金額差']:+,.0f}</div>", unsafe_allow_html=True)
        else:
            c[3].markdown("<div class='cell num'>0</div>", unsafe_allow_html=True)

        c[4].markdown(f"<div class='cell'>{r['結果']}</div>", unsafe_allow_html=True)
        c[5].markdown(f"<div class='reason'>{r['可能原因']}</div>", unsafe_allow_html=True)

        # 比對正確 → 最右邊出現「產生請款單」
        if r["結果"] == "✅ 可請款":
            if c[6].button("產生請款單", key=f"req_{r['品項']}", type="primary"):
                st.session_state.request_vendor = r["廠商"]

    st.caption("💡 核對正確（✅ 可請款）的品項，最右邊會出現「產生請款單」按鈕；"
               "每個品項的入庫與發票細節，請看下方「品項明細」。")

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
        elif kind == "error":
            st.error(text)
        else:
            st.warning(text)
    st.session_state.messages = []

    # 清空所有發票（放在手動輸入的上方）
    st.button("🧹 清空所有發票", key="clear_all", on_click=clear_invoices,
              disabled=len(st.session_state.invoices) == 0)

    tab_manual, tab_csv = st.tabs(["手動輸入", "匯入 CSV"])

    # --- 1. 手動輸入（不用表單，數字會即時計算） ---
    with tab_manual:
        st.text_input("發票號碼", placeholder="AA00000001", key="m_no")
        st.date_input("發票日期", value=date(2026, 11, 1), key="m_date")
        st.selectbox("廠商", known_vendors, key="m_vendor")
        st.selectbox("品項", known_items, key="m_item")
        unit = conversion[st.session_state.m_item]["計價單位"]
        st.number_input("數量（計價單位）", min_value=0, step=100, key="m_qty")
        st.number_input("單價", min_value=0.0, step=0.1, format="%.2f", key="m_price")
        st.number_input("金額（填 0 就自動用 數量 × 單價）", min_value=0.0, step=100.0, key="m_amount")

        auto_amount = st.session_state.m_qty * st.session_state.m_price
        if st.session_state.m_amount == 0:
            st.caption(f"數量 × 單價 ＝ {st.session_state.m_qty:,} {unit} × "
                       f"{st.session_state.m_price:g} ＝ **{auto_amount:,.0f} 元**（將以此金額加入）")
        else:
            st.caption(f"數量 × 單價 ＝ {auto_amount:,.0f} 元；"
                       f"將以你填的金額 **{st.session_state.m_amount:,.0f} 元**加入")
        st.button("加入比對", type="primary", key="m_add", on_click=add_manual)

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

    # --- 已輸入的發票（每一張都可以單獨刪除） ---
    st.divider()
    st.markdown(f"**已輸入的發票（{len(st.session_state.invoices)} 張）**")
    if len(st.session_state.invoices) == 0:
        st.caption("還沒有發票。可以手動輸入或匯入 CSV。")
    for v in st.session_state.invoices:
        a, b = st.columns([5, 1])
        a.markdown(f"<div class='cell'>{v['發票號碼']}　{v['品項']}<br>"
                   f"<span style='color:#6B7A8C;font-size:13px'>{v['數量']:,} × {v['單價']:g} ＝ "
                   f"{round(v['金額']):,} 元</span></div>", unsafe_allow_html=True)
        b.button("🗑", key=f"del_{v['發票號碼']}", help="刪除這張發票",
                 on_click=delete_invoice, args=(v["發票號碼"],))

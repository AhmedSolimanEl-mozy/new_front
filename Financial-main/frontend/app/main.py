"""Streamlit Frontend — NBE Executive Financial Intelligence Portal.

National Bank of Egypt — البنك الأهلي المصري
Executive-grade Arabic-first RAG interface.
"""

from __future__ import annotations

import os
from pathlib import Path

import plotly.io as pio
import requests
import streamlit as st

from components import (
    render_chat_message,
    render_graph_triples,
    render_retrieval_strategy,
    render_sidebar_status,
    format_financial_number,
    render_auth_ui,
    fetch_sessions,
    create_session,
    fetch_session_history,
    delete_session,
)
import base64

def get_base64_of_bin_file(bin_file):
    with open(bin_file, 'rb') as f:
        data = f.read()
    return base64.b64encode(data).decode()

def get_img_with_href(local_img_path):
    img_format = local_img_path.split('.')[-1]
    binary_content = get_base64_of_bin_file(local_img_path)
    return f"data:image/{img_format};base64,{binary_content}"


# ─── Configuration ──────────────────────────────────────────────────

INGESTION_URL = os.getenv("INGESTION_URL", "http://rag-ingestion:8001")
INDEXER_URL   = os.getenv("INDEXER_URL",   "http://rag-indexer:8002")
AGENT_URL     = os.getenv("AGENT_URL",     "http://rag-agent:8003")

_APP_DIR       = Path(__file__).parent
_OFFICIAL_LOGO = _APP_DIR / "National-Bank-of-Egypt-01.png"
_WATERMARK     = _APP_DIR / "nbe_watermark.png"

# ─── Page Config ────────────────────────────────────────────────────

st.set_page_config(
    page_title="البنك الأهلي المصري | المحلل المالي الذكي",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ══════════════════════════════════════════════════════════════════════
#  GLOBAL CSS — Executive Banking Identity
# ══════════════════════════════════════════════════════════════════════

st.markdown('<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@300;400;600;700;900&family=IBM+Plex+Sans+Arabic:wght@300;400;600;700&display=swap" rel="stylesheet">', unsafe_allow_html=True)
# ─── Page Pattern Injection ──────────────────────────────────────────
if _WATERMARK.exists():
    watermark_base64 = get_img_with_href(str(_WATERMARK))
    st.markdown(f"""
    <style>
    [data-testid="stAppViewContainer"]::before {{
        content: "" !important;
        position: fixed !important;
        top: 0 !important;
        left: 0 !important;
        width: 100vw !important;
        height: 100vh !important;
        background-image: url("{watermark_base64}") !important;
        background-size: 300px !important;
        background-repeat: repeat !important;
        background-attachment: fixed !important;
        opacity: 0.08 !important; /* Increased to 8% for better visibility */
        z-index: -1 !important;
        pointer-events: none !important;
    }}
    /* Ensure the main container doesn't have an opaque background hiding the watermark */
    [data-testid="stAppViewContainer"], [data-testid="stMain"], .stApp {{
        background-color: transparent !important;
    }}
    </style>
    """, unsafe_allow_html=True)

st.markdown("""
<style>
/* ───────────────────────────────────────────────────────────
   NBE PREMIUM BRANDING — CSS VARIABLES
   ─────────────────────────────────────────────────────────── */
:root {
  --nbe-green      : #006c35;
  --nbe-green-dark : #004d26;
  --nbe-gold-base  : #f3d014;
  --nbe-gold-glow  : #ffd84d;
  --nbe-gold-dark  : #caa900;
  --nbe-metallic-gold: linear-gradient(135deg, #f3d014 0%, #ffd84d 30%, #f3d014 60%, #caa900 100%);
  --nbe-bg-soft    : #f9faf9;
  --nbe-white      : #ffffff;
  --nbe-border     : #eef2ef;
  --radius-lg      : 18px;
  --radius-md      : 12px;
  --shadow-premium : 0 10px 30px rgba(0, 108, 53, 0.08);
  --shadow-gold    : 0 4px 15px rgba(243, 208, 20, 0.25);
  --transition     : all 0.3s cubic-bezier(0.25, 0.8, 0.25, 1);
}

/* ───────────────────────────────────────────────────────────
   GLOBAL STYLES & TYPOGRAPHY
   ─────────────────────────────────────────────────────────── */
html, body, [class*="st-"], .stMarkdown, p, span, div, label, button {
    font-family : 'Cairo', 'IBM Plex Sans Arabic', sans-serif !important;
    direction   : rtl !important;
    text-align  : right !important;
}

.stApp {
    background-color: var(--nbe-bg-soft);
}

/* Hide Streamlit components */
#MainMenu, footer, header { visibility: hidden; }


/* ───────────────────────────────────────────────────────────
   STICKY PREMIUM TOPBAR
   ─────────────────────────────────────────────────────────── */
.nbe-topbar {
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    z-index: 99999;
    background: var(--nbe-green);
    height: 85px;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 5px 25px rgba(0,0,0,0.15);
    border-bottom: 4px solid var(--nbe-gold-base);
}

.nbe-topbar-title {
    font-size: 32px !important;
    font-weight: 900 !important;
    background: var(--nbe-metallic-gold);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    text-shadow: 0 3px 6px rgba(0,0,0,0.1);
    letter-spacing: -0.5px;
    margin: 0;
}

/* ───────────────────────────────────────────────────────────
   LAYOUT PADDING & SMOOTHNESS
   ─────────────────────────────────────────────────────────── */
.block-container {
    padding-top: 110px !important;
    padding-bottom: 160px !important;
    max-width: 1100px !important;
    transition: width 0.3s ease-in-out, margin-right 0.3s ease-in-out !important;
}

.main {
    transition: all 0.3s ease-in-out !important;
}

/* ───────────────────────────────────────────────────────────
   PREMIUM BUTTONS
   ─────────────────────────────────────────────────────────── */
.stButton > button {
    background: var(--nbe-metallic-gold) !important;
    color: var(--nbe-green-dark) !important;
    font-weight: 700 !important;
    border: none !important;
    border-radius: var(--radius-md) !important;
    padding: 0.75rem 2rem !important;
    box-shadow: var(--shadow-gold) !important;
    transition: var(--transition) !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

.stButton > button:hover {
    transform: translateY(-3px) !important;
    box-shadow: 0 8px 25px rgba(243, 208, 20, 0.45) !important;
    filter: brightness(1.1);
}

.stButton > button:active {
    transform: translateY(0) scale(0.98) !important;
}

/* ───────────────────────────────────────────────────────────
   CHAT UI ENHANCEMENTS
   ─────────────────────────────────────────────────────────── */
/* User message */
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
    background: #f7f6f1 !important;
    border-right: 6px solid var(--nbe-gold-base) !important;
    border-radius: var(--radius-lg) 0px var(--radius-lg) var(--radius-lg) !important;
    box-shadow: 0 4px 15px rgba(0,0,0,0.03) !important;
    margin-left: 20px !important;
}

/* AI message */
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-assistant"]) {
    background: var(--nbe-white) !important;
    border-left: 6px solid var(--nbe-green) !important;
    border-radius: 0px var(--radius-lg) var(--radius-lg) var(--radius-lg) !important;
    box-shadow: var(--shadow-premium) !important;
    margin-right: 20px !important;
}

.stChatMessageContent p {
    font-size: 1.05rem !important;
    line-height: 1.8 !important;
    color: #2c3e50 !important;
}

/* ───────────────────────────────────────────────────────────
   CENTERED RESPONSIVE CHAT INPUT
   ─────────────────────────────────────────────────────────── */
.stChatInput {
    position: fixed !important;
    bottom: 50px !important; /* Slightly higher as requested */
    width: 60% !important;
    max-width: 1000px !important;
    margin: 0 auto !important;
    left: 0 !important;
    right: 0 !important;
    z-index: 100000 !important;
    background: transparent !important;
    transition: all 0.3s ease-in-out !important;
}

/* Ensure no clipping when sidebar toggles */
[data-testid="stChatInput"] {
    display: flex !important;
    justify-content: center !important;
}

.stChatInput > div {
    background: var(--nbe-white) !important;
    border: 2px solid var(--nbe-border) !important;
    border-radius: var(--radius-lg) !important;
    box-shadow: var(--shadow-premium) !important;
    padding: 5px !important;
}

.stChatInput textarea {
    font-size: 1rem !important;
    color: var(--nbe-green-dark) !important;
}

/* ───────────────────────────────────────────────────────────
   SIDEBAR UPGRADE
   ─────────────────────────────────────────────────────────── */
section[data-testid="stSidebar"] {
    background: var(--nbe-white) !important;
    border: none !important;
    box-shadow: none !important;
    transition: width 0.3s ease-in-out !important;
}

section[data-testid="stSidebar"] * {
    border-left: none !important;
    border-right: none !important;
}

[data-testid="collapsedControl"] {
    border: none !important;
    box-shadow: none !important;
}

section[data-testid="stSidebar"][aria-expanded="false"] {
    width: 0 !important;
    min-width: 0 !important;
    border: none !important;
}

.sidebar-section-title {
    color: var(--nbe-green);
    font-size: 0.85rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 1rem;
    padding-right: 5px;
    border-right: 4px solid var(--nbe-gold-base);
}

.secure-badge {
    background: rgba(0, 108, 53, 0.05);
    color: var(--nbe-green);
    border: 1px solid rgba(0, 108, 53, 0.2);
    padding: 8px 15px;
    border-radius: 30px;
    font-size: 0.75rem;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin: 1rem auto;
}

/* ───────────────────────────────────────────────────────────
   SIDEBAR INPUTS & FILE UPLOADER
   ─────────────────────────────────────────────────────────── */
[data-testid="stSidebar"] [data-testid="stTextInput"] div[data-baseweb="input"] {
    background-color: rgba(0, 108, 53, 0.05) !important;
    border: 1px solid var(--nbe-green) !important;
    border-radius: var(--radius-md) !important;
}

[data-testid="stSidebar"] [data-testid="stTextInput"] input {
    color: var(--nbe-green-dark) !important;
}

/* Fix for the black background on inputs */
[data-testid="stSidebar"] [data-baseweb="base-input"] {
    background-color: transparent !important;
}

/* File Uploader Premium Look */
[data-testid="stFileUploader"] section {
    background-color: var(--nbe-white) !important;
    border: 2px dashed var(--nbe-green) !important;
    border-radius: var(--radius-md) !important;
    padding: 1rem !important;
    transition: var(--transition) !important;
}

[data-testid="stFileUploader"] section:hover {
    border-color: var(--nbe-gold-base) !important;
    background-color: rgba(243, 208, 20, 0.05) !important;
}

/* Make drag and drop text visible */
[data-testid="stFileUploader"] section div div div {
    color: var(--nbe-green-dark) !important;
}

[data-testid="stFileUploader"] label {
    color: var(--nbe-green) !important;
    font-weight: 700 !important;
}

/* Sidebar buttons (Login/New Chat/Sessions) */
[data-testid="stSidebar"] button, 
[data-testid="stSidebar"] button p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
    color: var(--nbe-green-dark) !important;
}

[data-testid="stSidebar"] button {
    background: var(--nbe-metallic-gold) !important;
    border: 1px solid rgba(0, 108, 53, 0.2) !important;
    font-weight: 800 !important;
}

[data-testid="stSidebar"] button:hover {
    filter: brightness(1.1) !important;
    box-shadow: 0 4px 15px rgba(243, 208, 20, 0.3) !important;
}

/* Tab Styling for Login/Register */
[data-testid="stSidebar"] .stTabs [data-baseweb="tab-list"] {
    gap: 10px !important;
    background-color: transparent !important;
}

[data-testid="stSidebar"] .stTabs [data-baseweb="tab"] {
    background-color: rgba(0, 108, 53, 0.05) !important;
    border-radius: var(--radius-md) var(--radius-md) 0 0 !important;
    padding: 8px 20px !important;
    color: var(--nbe-green) !important;
}

[data-testid="stSidebar"] .stTabs [aria-selected="true"] {
    background-color: var(--nbe-green) !important;
    color: var(--nbe-gold-base) !important;
}

/* ───────────────────────────────────────────────────────────
   TRUST BAR & FOOTER
   ─────────────────────────────────────────────────────────── */
.nbe-footer {
    padding: 3rem 1rem;
    background: transparent;
    border-top: 1px solid var(--nbe-border);
}

.nbe-trust-value {
    font-weight: 900 !important;
    font-size: 1.2rem !important;
}

</style>
""", unsafe_allow_html=True)

# ══════════════════════════════════════════════════════════════════════
#  STICKY TOP HEADER — NBE Institutional Authority Bar
# ══════════════════════════════════════════════════════════════════════

st.markdown("""
<div class="nbe-topbar">
  <div class="nbe-topbar-title">المحلل المالي الذكي</div>
</div>
""", unsafe_allow_html=True)

# ══════════════════════════════════════════════════════════════════════
#  SESSION STATE
# ══════════════════════════════════════════════════════════════════════

if "messages"           not in st.session_state: st.session_state.messages            = []
if "ingestion_status"   not in st.session_state: st.session_state.ingestion_status    = "⏳ في انتظار الملف"
if "indexing_status"    not in st.session_state: st.session_state.indexing_status     = "⏳ في انتظار البيانات"
if "doc_id"             not in st.session_state: st.session_state.doc_id              = ""
if "current_session_id" not in st.session_state: st.session_state.current_session_id  = None
if "token"             not in st.session_state: st.session_state.token               = None
if "chart_counter"      not in st.session_state: st.session_state.chart_counter       = 0

# Auto-load latest session if logged in and nothing is active
if st.session_state.token and not st.session_state.current_session_id:
    sessions = fetch_sessions()
    if sessions:
        st.session_state.current_session_id = sessions[0]["id"]
        st.session_state.messages = fetch_session_history(st.session_state.current_session_id)

# ══════════════════════════════════════════════════════════════════════
#  SIDEBAR — Logo via st.image, settings, status
# ══════════════════════════════════════════════════════════════════════

settings = render_sidebar_status(
    ingestion_status=st.session_state.ingestion_status,
    indexing_status =st.session_state.indexing_status,
    logo_path       =str(_OFFICIAL_LOGO) if _OFFICIAL_LOGO.exists() else "",
)

with st.sidebar:
    render_auth_ui()
    
    if st.session_state.token:
        st.divider()
        st.markdown('<div class="sidebar-section-title">💬 جلسات الدردشة</div>', unsafe_allow_html=True)
        if st.button("➕ محادثة جديدة", use_container_width=True):
            session_id = create_session()
            if session_id:
                st.session_state.current_session_id = session_id
                st.session_state.messages = []
                st.rerun()

        sessions = fetch_sessions()
        for s in sessions:
            s_id = s["id"]
            s_title = s.get("title", "محادثة بدون عنوان")
            is_active = (s_id == st.session_state.current_session_id)
            
            cols = st.columns([0.8, 0.2])
            with cols[0]:
                if st.button(
                    s_title,
                    key=f"btn_{s_id}",
                    use_container_width=True,
                    type="secondary" if not is_active else "primary"
                ):
                    st.session_state.current_session_id = s_id
                    st.session_state.messages = fetch_session_history(s_id)
                    st.rerun()
            with cols[1]:
                if st.button("🗑️", key=f"del_{s_id}", use_container_width=True):
                    if delete_session(s_id):
                        if st.session_state.current_session_id == s_id:
                            st.session_state.current_session_id = None
                            st.session_state.messages = []
                        st.rerun()
        st.divider()

    st.markdown('<div class="sidebar-section-title">📁 تحميل المستند</div>', unsafe_allow_html=True)

    uploaded_file = st.file_uploader(
        "ارفع ملف PDF للقوائم المالية",
        type=["pdf"],
        key="pdf_upload",
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("📤 استيعاب", use_container_width=True, disabled=not uploaded_file):
            if uploaded_file:
                with st.spinner("جاري استيعاب المستند…"):
                    try:
                        files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/pdf")}
                        resp  = requests.post(f"{INGESTION_URL}/ingest/upload", files=files, timeout=600)
                        resp.raise_for_status()
                        result = resp.json()
                        if result.get("success"):
                            st.session_state.ingestion_status = "✅ تم الاستيعاب"
                            st.session_state.parsed_document  = result.get("document")
                            st.session_state.doc_id           = result.get("doc_id", "")
                            st.success(result.get("message", "تم بنجاح!"))
                        else:
                            st.session_state.ingestion_status = "❌ فشل"
                            st.error(result.get("message", "فشل الاستيعاب"))
                    except Exception as exc:
                        st.session_state.ingestion_status = "❌ خطأ"
                        st.error(f"خطأ: {exc}")

    with col2:
        if st.button(
            "📊 فهرسة",
            use_container_width=True,
            disabled=st.session_state.ingestion_status != "✅ تم الاستيعاب",
        ):
            with st.spinner("جاري الفهرسة في قواعد البيانات الثلاث…"):
                try:
                    resp = requests.post(f"{INDEXER_URL}/index-folder", json={"doc_id": ""}, timeout=900)
                    resp.raise_for_status()
                    result = resp.json()
                    if result.get("success"):
                        st.session_state.indexing_status = "✅ تم الفهرسة"
                        st.success(result.get("message", "تم بنجاح!"))
                    else:
                        st.session_state.indexing_status = "❌ فشل"
                        st.error(result.get("message", "فشل الفهرسة"))
                except Exception as exc:
                    st.session_state.indexing_status = "❌ خطأ"
                    st.error(f"خطأ: {exc}")

    st.divider()
    st.markdown('<div class="sidebar-section-title">🔍 تحليل PDF بصري</div>', unsafe_allow_html=True)
    st.caption("يستخدم الذكاء الاصطناعي البصري لاستخراج البيانات")
    if st.button("🚀 استيعاب NBE.pdf", use_container_width=True):
        with st.spinner("جاري تحليل NBE.pdf…"):
            try:
                resp = requests.post(f"{INGESTION_URL}/ingest", params={"filename": "NBE.pdf"}, timeout=600)
                resp.raise_for_status()
                result = resp.json()
                if result.get("success"):
                    st.session_state.ingestion_status = "✅ تم الاستيعاب"
                    st.session_state.parsed_document  = result.get("document")
                    st.session_state.doc_id           = result.get("doc_id", "NBE")
                    st.success(result.get("message", "تم بنجاح!"))
                else:
                    st.session_state.ingestion_status = "❌ فشل"
                    st.error(result.get("message", "فشل الاستيعاب"))
            except Exception as exc:
                st.session_state.ingestion_status = "❌ خطأ"
                st.error(f"خطأ: {exc}")

# ══════════════════════════════════════════════════════════════════════
#  HERO SECTION — Executive Welcome Panel
# ══════════════════════════════════════════════════════════════════════

with st.container():
    st.markdown('<div class="nbe-hero">', unsafe_allow_html=True)
    hero_col_logo, hero_col_text = st.columns([1, 4])
    with hero_col_logo:
        if _OFFICIAL_LOGO.exists():
            st.image(str(_OFFICIAL_LOGO), use_container_width=True)
    with hero_col_text:
        st.markdown("""

<p style="font-size: 1.15rem; color: white; opacity: 0.95; line-height: 1.6;">
  منصة الذكاء الاصطناعي المتقدمة لتحليل القوائم المالية والتقارير المصرفية.
  استرجع البيانات بدقة مؤسسية وفهم عميق للبيانات المالية للبنك الأهلي المصري.
</p>
<div style="display: flex; gap: 1rem; margin-top: 1.5rem;">
  <span class="secure-badge" style="background: rgba(243,208,20,0.15); border-color: var(--nbe-gold-base); color: var(--nbe-gold-base);">🏛️ بنك أهل مصر — منذ ١٨٩٨</span>
  <span class="secure-badge" style="background: rgba(255,255,255,0.1); border-color: rgba(255,255,255,0.3); color: white;">🛡️ معايير أمان مصرفية</span>
</div>
""", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

# ══════════════════════════════════════════════════════════════════════
#  CHAT INTERFACE  (backend calls unchanged)
# ══════════════════════════════════════════════════════════════════════

for i, msg in enumerate(st.session_state.messages):
    render_chat_message(role=msg["role"], content=msg["content"], sources=msg.get("sources"))
    if msg.get("graph_triples"):
        render_graph_triples(msg["graph_triples"])
    # Re-render any stored chart data for this message
    if msg.get("chart_data"):
        try:
            safe_session_id = st.session_state.current_session_id or "default"
            fig = pio.from_json(msg["chart_data"])
            st.plotly_chart(fig, use_container_width=True, key=f"chart_hist_{safe_session_id}_{i}")
        except Exception:
            pass  # silently skip malformed chart data

if prompt := st.chat_input("اكتب سؤالك عن القوائم المالية للبنك الأهلي المصري…"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    render_chat_message("user", prompt)

    with st.chat_message("assistant"):
        with st.spinner("جاري التحليل والبحث في القوائم المالية…"):
            try:
                # Ensure a session exists
                if not st.session_state.current_session_id and st.session_state.token:
                    session_id = create_session(title=prompt[:30])
                    if session_id:
                        st.session_state.current_session_id = session_id

                headers = {}
                if st.session_state.token:
                    headers = {"Authorization": f"Bearer {st.session_state.token}"}

                resp = requests.post(
                    f"{AGENT_URL}/query",
                    json={
                        "query"      : prompt,
                        "session_id" : st.session_state.current_session_id,
                        "top_k"      : settings["top_k"],
                        "use_vector" : settings["use_vector"],
                        "use_graph"  : settings["use_graph"],
                        "use_keyword": settings["use_keyword"],
                    },
                    headers=headers,
                    timeout=600,
                )
                resp.raise_for_status()
                result = resp.json()

                answer        = result.get("answer",             "عذراً، لم أتمكن من العثور على إجابة.")
                sources       = result.get("sources",            [])
                graph_triples = result.get("graph_triples",      [])
                strategy      = result.get("retrieval_strategy", "")
                chart_data    = result.get("chart_data")  # Plotly JSON or None

                st.markdown(answer)

                # Render chart if returned
                if chart_data:
                    try:
                        st.session_state.chart_counter += 1
                        safe_session_id = st.session_state.current_session_id or "default"
                        fig = pio.from_json(chart_data)
                        st.plotly_chart(
                            fig,
                            use_container_width=True,
                            key=f"chart_live_{safe_session_id}_{st.session_state.chart_counter}",
                        )
                    except Exception as chart_exc:
                        st.warning(f"⚠️ تعذّر عرض الرسم البياني: {chart_exc}")

                if sources:
                    with st.expander("📋 المصادر والمراجع الوثائقية", expanded=False):
                        for i, src in enumerate(sources):
                            st.markdown(
                                f'<div class="nbe-source-item"><b>المصدر {i + 1}:</b> {src}</div>',
                                unsafe_allow_html=True,
                            )

                st.session_state.messages.append({
                    "role"              : "assistant",
                    "content"           : answer,
                    "sources"           : sources,
                    "graph_triples"     : graph_triples,
                    "retrieval_strategy": strategy,
                    "chart_data"        : chart_data,  # persist for history replay
                })

                if graph_triples:
                    render_graph_triples(graph_triples)

            except requests.ConnectionError:
                em = "❌ تعذر الاتصال بخدمة الوكيل. تأكد من أن جميع الخدمات تعمل."
                st.error(em)
                st.session_state.messages.append({"role": "assistant", "content": em})
            except Exception as exc:
                em = f"❌ خطأ: {exc}"
                st.error(em)
                st.session_state.messages.append({"role": "assistant", "content": em})

# ══════════════════════════════════════════════════════════════════════
#  FOOTER — Institutional Trust & Regulatory Disclaimer
# ══════════════════════════════════════════════════════════════════════

st.markdown("""
<div class="nbe-footer">
  <div class="nbe-trust-bar">
    <div class="nbe-trust-item">
      <span class="nbe-trust-value" style="color: var(--nbe-green);">١٨٩٨</span>
      <span class="nbe-trust-label">تاريخ التأسيس</span>
    </div>
    <div class="nbe-trust-item">
      <span class="nbe-trust-value" style="color: var(--nbe-gold-base);">AAA</span>
      <span class="nbe-trust-label">التصنيف الائتماني</span>
    </div>
    <div class="nbe-trust-item">
      <span class="nbe-trust-value" style="color: var(--nbe-green);">+١٢ م</span>
      <span class="nbe-trust-label">عميل موثوق</span>
    </div>
    <div class="nbe-trust-item">
      <span class="nbe-trust-value" style="color: var(--nbe-green);">٢٤/٧</span>
      <span class="nbe-trust-label">دعم ذكي</span>
    </div>
  </div>
  <div class="secure-badge" style="margin: 2rem auto; width: fit-content;">🔒 اتصال آمن مشفر بمعايير البنك المركزي المصري 256-bit</div>
  <p style="color: #888; font-size: 0.8rem; max-width: 800px; margin: 0 auto; line-height: 1.6;">
    <b>إخلاء مسؤولية:</b> هذا النظام هو أداة ذكاء اصطناعي للمساعدة في التحليل المالي ولا يحل محل الرأي المهني للمستشارين الماليين.
    جميع البيانات مستخرجة من التقارير السنوية الرسمية المعتمدة للبنك الأهلي المصري.
  </p>
  <div style="margin-top: 1.5rem; color: var(--nbe-green); font-weight: 700; font-size: 0.9rem;">
    © 2026 البنك الأهلي المصري — قطاع التكنولوجيا المالية
  </div>
</div>
""", unsafe_allow_html=True)

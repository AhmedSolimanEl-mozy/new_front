from __future__ import annotations
import streamlit as st
import requests
import os
import locale
from typing import Optional

try:
    locale.setlocale(locale.LC_ALL, "ar_EG.utf8")
except Exception:
    try:
        locale.setlocale(locale.LC_ALL, "ar_SA.utf8")
    except Exception:
        pass  # Fallback to system default

# ─── Configuration ──────────────────────────────────────────────────

AGENT_URL = os.getenv("AGENT_URL", "http://rag-agent:8003")


# ─── API Callers ────────────────────────────────────────────────────

def get_auth_headers() -> dict:
    """Return headers with the HTTP Bearer token if logged in."""
    token = st.session_state.get("token")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def api_login(email: str, password: str) -> bool:
    try:
        resp = requests.post(
            f"{AGENT_URL}/auth/login",
            json={"email": email, "password": password},
            timeout=10,
        )
        if resp.ok:
            data = resp.json()
            st.session_state.token = data["access_token"]
            return True
        st.error(resp.json().get("detail", "Login failed"))
    except Exception as e:
        st.error(f"Connection error: {e}")
    return False


def api_register(email: str, password: str, full_name: str) -> bool:
    try:
        resp = requests.post(
            f"{AGENT_URL}/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
            timeout=10,
        )
        if resp.ok:
            data = resp.json()
            st.session_state.token = data["access_token"]
            return True
        st.error(resp.json().get("detail", "Registration failed"))
    except Exception as e:
        st.error(f"Connection error: {e}")
    return False


def fetch_sessions() -> list:
    """Fetch the list of sessions for the logged-in user."""
    headers = get_auth_headers()
    if not headers:
        return []
    try:
        resp = requests.get(f"{AGENT_URL}/sessions/", headers=headers, timeout=10)
        if resp.ok:
            return resp.json()
    except Exception:
        pass
    return []


def create_session(title: str = "محادثة جديدة") -> str | None:
    """Create a new session."""
    headers = get_auth_headers()
    if not headers:
        return None
    try:
        resp = requests.post(
            f"{AGENT_URL}/sessions/",
            json={"title": title},
            headers=headers,
            timeout=10,
        )
        if resp.ok:
            return resp.json().get("id")
    except Exception:
        pass
    return None


def fetch_session_history(session_id: str) -> list:
    """Fetch chat history for a given session."""
    headers = get_auth_headers()
    if not headers:
        return []
    try:
        resp = requests.get(f"{AGENT_URL}/sessions/{session_id}", headers=headers, timeout=10)
        if resp.ok:
            return resp.json().get("messages", [])
    except Exception:
        pass
    return []


def delete_session(session_id: str) -> bool:
    """Delete a session."""
    headers = get_auth_headers()
    if not headers:
        return False
    try:
        resp = requests.delete(f"{AGENT_URL}/sessions/{session_id}", headers=headers, timeout=10)
        return resp.ok
    except Exception:
        return False


# ─── Authentication UI ─────────────────────────────────────────────

def render_auth_ui():
    """Render the Login / Register tabs in the sidebar."""
    if st.session_state.get("token"):
        if st.sidebar.button("تسجيل الخروج", use_container_width=True):
            st.session_state.token = None
            st.session_state.current_session_id = None
            st.session_state.messages = []
            st.rerun()
        return

    st.sidebar.markdown("### 🔐 تسجيل الدخول")
    tab1, tab2 = st.sidebar.tabs(["دخول", "حساب جديد"])

    with tab1:
        with st.form("login_form"):
            email = st.text_input("البريد الإلكتروني")
            password = st.text_input("كلمة المرور", type="password")
            if st.form_submit_button("دخول", use_container_width=True):
                if api_login(email, password):
                    st.success("تم تسجيل الدخول!")
                    st.rerun()

    with tab2:
        with st.form("register_form"):
            full_name = st.text_input("الاسم الكامل")
            email = st.text_input("البريد الإلكتروني")
            password = st.text_input("كلمة المرور", type="password")
            if st.form_submit_button("تسجيل", use_container_width=True):
                if api_register(email, password, full_name):
                    st.success("تم إنشاء الحساب!")
                    st.rerun()




# ── Chat Message ─────────────────────────────────────────────────────

def render_chat_message(role: str, content: str, sources: list | None = None) -> None:
    """Render a single chat turn with premium styling."""
    with st.chat_message(role):
        st.markdown(content)
        if sources:
             with st.expander("📋 مراجع وثائقية", expanded=False):
                for i, src in enumerate(sources):
                    st.markdown(
                        f'<div class="nbe-source-item"><b>المرجع {i + 1}:</b> {src}</div>',
                        unsafe_allow_html=True,
                    )


# ── Knowledge Graph ──────────────────────────────────────────────────

def render_graph_triples(triples: list) -> None:
    """Render graph triples as an interactive network or fallback table."""
    if not triples:
        return

    with st.expander("🕸️ شبكة المعرفة — Knowledge Graph", expanded=False):
        try:
            import os
            import tempfile
            from pyvis.network import Network

            net = Network(
                height="420px",
                width="100%",
                bgcolor="#ffffff",
                font_color="#006c35",
                directed=True,
            )
            net.barnes_hut()

            nodes_seen: set[str] = set()
            for triple in triples:
                src = triple.get("source", "")
                tgt = triple.get("target", "")
                rel = triple.get("relation", "")

                if src and src not in nodes_seen:
                    net.add_node(src, label=src, color="#006c35", size=22, font={"color": "#ffffff"})
                    nodes_seen.add(src)
                if tgt and tgt not in nodes_seen:
                    net.add_node(tgt, label=tgt, color="#f3d014", size=18, font={"color": "#0e2f1c"})
                    nodes_seen.add(tgt)
                if src and tgt:
                    net.add_edge(src, tgt, title=rel, label=rel, color="#888888")

            with tempfile.NamedTemporaryFile(delete=False, suffix=".html", mode="w", encoding="utf-8") as f:
                net.save_graph(f.name)
                graph_html = open(f.name, "r", encoding="utf-8").read()
                st.components.v1.html(graph_html, height=440, scrolling=True)
                os.unlink(f.name)

        except ImportError:
            st.markdown("| المصدر | العلاقة | الهدف |")
            st.markdown("|---|---|---|")
            for triple in triples:
                st.markdown(
                    f"| {triple.get('source', '')} "
                    f"| {triple.get('relation', '')} "
                    f"| {triple.get('target', '')} |"
                )


# ── Retrieval Strategy ───────────────────────────────────────────────

def render_retrieval_strategy(strategy: str) -> None:
    if strategy:
        st.caption(f"🎯 استراتيجية الاسترجاع: {strategy}")


# ── Sidebar Status ───────────────────────────────────────────────────

def _status_class(text: str) -> str:
    if "✅" in text: return "status-ok"
    if "❌" in text: return "status-err"
    return "status-wait"


def render_sidebar_status(
    ingestion_status: str = "⏳ في انتظار الملف",
    indexing_status:  str = "⏳ في انتظار البيانات",
    logo_path:        str = "",
) -> dict:
    """Render full NBE-branded sidebar."""

    with st.sidebar:
        # ── Logo Only ─────────────────────────────────────
        if logo_path:
            st.image(logo_path, use_container_width=True)
            st.markdown('<div class="sidebar-gold-divider" style="margin-bottom: 20px;"></div>', unsafe_allow_html=True)

        st.divider()

        # ── Security notice ───────────────────────────────────
        st.markdown(
            '<div class="nbe-sidebar-secure">'
            '<div class="secure-badge">🔒 اتصال آمن مشفر</div>'
            '<p style="font-size: 0.65rem; color: #999; margin-top: 5px;">تشفير معتمد بمعايير البنك</p>'
            "</div>",
            unsafe_allow_html=True,
        )

        return {
            "use_vector" : True,
            "use_graph"  : True,
            "use_keyword": True,
            "top_k"      : 5,
        }


# ── Number Formatter ─────────────────────────────────────────────────

def format_financial_number(number: float) -> str:
    """Format a float as a localized Arabic monetary value (EGP)."""
    try:
        formatted = locale.format_string("%.2f", number, grouping=True)
        return f"{formatted} ج.م"
    except Exception:
        return f"{number:,.2f} ج.م"

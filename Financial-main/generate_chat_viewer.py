"""Generate a styled HTML viewer for the entire chat database.

Queries PostgreSQL for all sessions and their chat messages,
then produces an interactive single-page HTML file with the same
dark-purple aesthetic as the financial_records page.

Usage:
    # From inside Docker (agent container):
    python generate_chat_viewer.py

    # From the host (adjust host/port as needed):
    POSTGRES_HOST=localhost POSTGRES_PORT=5433 python generate_chat_viewer.py
"""

import asyncio
import html
import os
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


# ── Connection ───────────────────────────────────────────────────────
_PG_USER = os.getenv("POSTGRES_USER", "raguser")
_PG_PASS = os.getenv("POSTGRES_PASSWORD", "ragpass123")
_PG_HOST = os.getenv("POSTGRES_HOST", "postgres")
_PG_PORT = os.getenv("POSTGRES_PORT", "5432")
_PG_DB   = os.getenv("POSTGRES_DB", "ragdb")

DATABASE_URL = f"postgresql+asyncpg://{_PG_USER}:{_PG_PASS}@{_PG_HOST}:{_PG_PORT}/{_PG_DB}"


async def main():
    engine = create_async_engine(DATABASE_URL)

    async with engine.connect() as conn:
        # ── Fetch sessions ───────────────────────────────────────────
        sessions_result = await conn.execute(text("""
            SELECT s.id, s.title, s.summary, s.created_at, s.updated_at,
                   u.email, u.full_name,
                   (SELECT COUNT(*) FROM chat_messages cm WHERE cm.session_id = s.id) AS msg_count
            FROM sessions s
            LEFT JOIN users u ON s.user_id = u.id
            ORDER BY s.created_at DESC
        """))
        sessions = sessions_result.fetchall()

        # ── Fetch all messages grouped by session ────────────────────
        messages_result = await conn.execute(text("""
            SELECT session_id, role, content, created_at
            FROM chat_messages
            ORDER BY created_at ASC
        """))
        all_messages = messages_result.fetchall()

    await engine.dispose()

    # Group messages by session_id
    messages_by_session: dict[str, list] = {}
    for msg in all_messages:
        sid = str(msg[0])
        messages_by_session.setdefault(sid, []).append(msg)

    total_sessions = len(sessions)
    total_messages = len(all_messages)

    # ── Build HTML ───────────────────────────────────────────────────
    page_html = _build_html(sessions, messages_by_session, total_sessions, total_messages)

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat_database_viewer.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page_html)

    print(f"✅  Chat viewer generated → {out_path}")
    print(f"    Sessions: {total_sessions}  |  Messages: {total_messages}")


def _esc(value: str | None) -> str:
    """HTML-escape a string."""
    return html.escape(str(value)) if value else ""


def _fmt_date(dt) -> str:
    if dt is None:
        return "---"
    if isinstance(dt, datetime):
        return dt.strftime("%Y-%m-%d %H:%M")
    return str(dt)


def _build_html(sessions, messages_by_session, total_sessions, total_messages) -> str:
    # Build session rows + expandable chat panels
    session_rows = ""
    for idx, s in enumerate(sessions, 1):
        sid = str(s[0])
        title = _esc(s[1]) or "بدون عنوان"
        summary = _esc(s[2])
        created = _fmt_date(s[3])
        updated = _fmt_date(s[4])
        user_email = _esc(s[5]) or "—"
        user_name = _esc(s[6]) or ""
        msg_count = s[7] or 0

        msgs = messages_by_session.get(sid, [])
        chat_html = ""
        for m in msgs:
            role = m[1]
            content = _esc(m[2])
            msg_time = _fmt_date(m[3])
            role_class = "msg-user" if role == "user" else "msg-assistant"
            role_label = "👤 User" if role == "user" else "🤖 Assistant"
            # Preserve newlines
            content_formatted = content.replace("\n", "<br>")
            chat_html += f"""
                <div class="chat-msg {role_class}">
                    <div class="msg-header">
                        <span class="msg-role">{role_label}</span>
                        <span class="msg-time">{msg_time}</span>
                    </div>
                    <div class="msg-content">{content_formatted}</div>
                </div>"""

        session_rows += f"""
        <tr class="session-row" onclick="toggleChat('{sid}')">
            <td class="idx-col">{idx}</td>
            <td class="id-col"><span class="id-text">{sid[:8]}…</span></td>
            <td class="title-col" dir="rtl">{title}</td>
            <td class="summary-col" dir="rtl" title="{summary}">{summary}</td>
            <td class="count-col">{msg_count}</td>
            <td class="user-col">{user_name or user_email}</td>
            <td class="date-col">{created}</td>
            <td class="arrow-col"><span class="arrow" id="arrow-{sid}">▶</span></td>
        </tr>
        <tr class="chat-panel-row" id="panel-{sid}" style="display:none;">
            <td colspan="8">
                <div class="chat-container">
                    <div class="chat-header-bar">
                        <span>💬 {msg_count} messages</span>
                        <span class="session-id-full">{sid}</span>
                    </div>
                    <div class="chat-messages">
                        {chat_html if chat_html else '<div class="no-msgs">No messages in this session</div>'}
                    </div>
                </div>
            </td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="ar" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chat Database Viewer</title>
<link href="https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
/* ── Reset & Base ──────────────────────────────────────────────── */
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0b0b14;
    color: #e0e0e0;
    min-height: 100vh;
}}

/* ── Container ─────────────────────────────────────────────────── */
.container {{ max-width: 1500px; margin: 0 auto; padding: 30px 24px; }}

/* ── Header ────────────────────────────────────────────────────── */
.header {{
    text-align: center;
    margin-bottom: 32px;
}}
.header h1 {{
    font-size: 2rem;
    color: #c5a3ff;
    letter-spacing: 1px;
    margin-bottom: 8px;
    font-weight: 600;
}}
.header .subtitle {{
    color: #666;
    font-size: 14px;
}}

/* ── Stats bar ─────────────────────────────────────────────────── */
.stats-bar {{
    display: flex;
    justify-content: center;
    gap: 32px;
    margin-bottom: 28px;
}}
.stat-card {{
    background: linear-gradient(135deg, #1a1a3e, #1e1535);
    border: 1px solid #2a1a5e;
    border-radius: 12px;
    padding: 16px 28px;
    text-align: center;
    min-width: 150px;
}}
.stat-card .stat-number {{
    font-size: 28px;
    font-weight: 700;
    color: #c5a3ff;
}}
.stat-card .stat-label {{
    font-size: 12px;
    color: #888;
    margin-top: 4px;
    text-transform: uppercase;
    letter-spacing: 1px;
}}

/* ── Search / Filter ───────────────────────────────────────────── */
.search-bar {{
    display: flex;
    justify-content: center;
    margin-bottom: 24px;
}}
.search-bar input {{
    width: 500px;
    max-width: 90%;
    padding: 12px 20px;
    border-radius: 8px;
    border: 1px solid #2a2a50;
    background: #13132a;
    color: #e0e0e0;
    font-size: 14px;
    outline: none;
    transition: border-color 0.2s;
}}
.search-bar input:focus {{
    border-color: #7c3aed;
}}
.search-bar input::placeholder {{ color: #555; }}

/* ── Table ─────────────────────────────────────────────────────── */
.table-wrap {{
    border-radius: 10px;
    overflow: hidden;
    box-shadow: 0 4px 30px rgba(0,0,0,0.5);
}}
table {{
    width: 100%;
    border-collapse: collapse;
}}
thead th {{
    background: linear-gradient(135deg, #1a1a3e, #2a1a4e);
    color: #c5a3ff;
    padding: 14px 12px;
    font-size: 13px;
    font-weight: 600;
    border-bottom: 2px solid #3a2a5e;
    position: sticky;
    top: 0;
    z-index: 10;
    text-align: left;
    white-space: nowrap;
}}
tbody td {{
    padding: 12px;
    font-size: 13px;
    border-bottom: 1px solid #1a1a30;
    transition: background 0.15s;
}}
.session-row {{ cursor: pointer; }}
.session-row:nth-child(4n+1) {{ background: #111125; }}
.session-row:nth-child(4n+3) {{ background: #0e0e20; }}
.session-row:hover {{ background: #1d1d45 !important; }}

/* Column styles */
.idx-col {{ color: #555; font-size: 12px; width: 40px; text-align: center; }}
.id-col {{ width: 100px; }}
.id-text {{ color: #34d399; font-family: 'Consolas', monospace; font-size: 12px; }}
.title-col {{
    color: #fbbf24;
    font-weight: 500;
    font-family: 'Tajawal', sans-serif;
    text-align: right;
    max-width: 200px;
}}
.summary-col {{
    color: #94a3b8;
    font-family: 'Tajawal', sans-serif;
    font-size: 12px;
    text-align: right;
    max-width: 300px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}
.count-col {{
    text-align: center;
    width: 60px;
    color: #7dd3a0;
    font-family: 'Consolas', monospace;
    font-weight: 600;
}}
.user-col {{ color: #8b8ba3; font-size: 12px; width: 140px; }}
.date-col {{ color: #8b8ba3; font-size: 12px; width: 120px; text-align: center; }}
.arrow-col {{
    width: 30px;
    text-align: center;
}}
.arrow {{
    color: #7c3aed;
    font-size: 12px;
    transition: transform 0.25s ease;
    display: inline-block;
}}
.arrow.open {{ transform: rotate(90deg); }}

/* ── Chat Panel ────────────────────────────────────────────────── */
.chat-panel-row td {{
    padding: 0 !important;
    border-bottom: 2px solid #3a2a5e !important;
    background: #0d0d1a !important;
}}
.chat-container {{
    max-height: 500px;
    overflow-y: auto;
    padding: 16px 24px;
}}
.chat-container::-webkit-scrollbar {{ width: 6px; }}
.chat-container::-webkit-scrollbar-track {{ background: #0d0d1a; }}
.chat-container::-webkit-scrollbar-thumb {{ background: #3a2a5e; border-radius: 3px; }}

.chat-header-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 0 12px;
    border-bottom: 1px solid #1e1535;
    margin-bottom: 12px;
    font-size: 12px;
    color: #888;
}}
.session-id-full {{
    font-family: 'Consolas', monospace;
    color: #555;
    font-size: 11px;
}}

/* ── Chat Messages ─────────────────────────────────────────────── */
.chat-msg {{
    margin-bottom: 12px;
    padding: 12px 16px;
    border-radius: 10px;
    max-width: 85%;
    animation: fadeIn 0.2s ease;
}}
@keyframes fadeIn {{
    from {{ opacity: 0; transform: translateY(6px); }}
    to {{ opacity: 1; transform: translateY(0); }}
}}

.msg-user {{
    background: linear-gradient(135deg, #1a1a45, #1e1e50);
    border-left: 3px solid #7c3aed;
    margin-right: auto;
}}
.msg-assistant {{
    background: linear-gradient(135deg, #0f1a25, #0f2030);
    border-left: 3px solid #34d399;
    margin-left: 15%;
    margin-right: 0;
}}
.msg-header {{
    display: flex;
    justify-content: space-between;
    margin-bottom: 6px;
}}
.msg-role {{
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}}
.msg-user .msg-role {{ color: #a78bfa; }}
.msg-assistant .msg-role {{ color: #34d399; }}
.msg-time {{
    font-size: 11px;
    color: #555;
}}
.msg-content {{
    font-size: 13px;
    line-height: 1.7;
    color: #d0d0d0;
    font-family: 'Tajawal', sans-serif;
    direction: rtl;
    text-align: right;
    word-wrap: break-word;
}}
.no-msgs {{
    text-align: center;
    color: #444;
    padding: 20px;
    font-style: italic;
}}

/* ── Responsive ────────────────────────────────────────────────── */
@media (max-width: 900px) {{
    .stats-bar {{ flex-wrap: wrap; gap: 12px; }}
    .stat-card {{ min-width: 120px; padding: 12px 16px; }}
    .msg-assistant {{ margin-left: 5%; }}
    .chat-msg {{ max-width: 95%; }}
}}
</style>
</head>
<body>
<div class="container">
    <div class="header">
        <h1>📊 Chat Database Viewer</h1>
        <p class="subtitle">PostgreSQL ragdb — sessions &amp; chat_messages | Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}</p>
    </div>

    <div class="stats-bar">
        <div class="stat-card">
            <div class="stat-number">{total_sessions}</div>
            <div class="stat-label">Sessions</div>
        </div>
        <div class="stat-card">
            <div class="stat-number">{total_messages}</div>
            <div class="stat-label">Messages</div>
        </div>
        <div class="stat-card">
            <div class="stat-number">{total_messages // max(total_sessions, 1)}</div>
            <div class="stat-label">Avg / Session</div>
        </div>
    </div>

    <div class="search-bar">
        <input type="text" id="searchInput" placeholder="🔍  Search sessions by title, summary, or ID…" oninput="filterSessions()">
    </div>

    <div class="table-wrap">
        <table>
            <thead>
                <tr>
                    <th style="width:40px;text-align:center">#</th>
                    <th style="width:100px">Session ID</th>
                    <th style="text-align:right">Title</th>
                    <th style="text-align:right">Summary</th>
                    <th style="width:60px;text-align:center">Msgs</th>
                    <th style="width:140px">User</th>
                    <th style="width:120px;text-align:center">Created</th>
                    <th style="width:30px"></th>
                </tr>
            </thead>
            <tbody id="sessionsBody">
                {session_rows}
            </tbody>
        </table>
    </div>
</div>

<script>
function toggleChat(sessionId) {{
    const panel = document.getElementById('panel-' + sessionId);
    const arrow = document.getElementById('arrow-' + sessionId);
    if (panel.style.display === 'none') {{
        panel.style.display = 'table-row';
        arrow.classList.add('open');
    }} else {{
        panel.style.display = 'none';
        arrow.classList.remove('open');
    }}
}}

function filterSessions() {{
    const query = document.getElementById('searchInput').value.toLowerCase();
    const rows = document.querySelectorAll('.session-row');
    rows.forEach(row => {{
        const text = row.textContent.toLowerCase();
        const sid = row.getAttribute('onclick').match(/'([^']+)'/)[1];
        const panel = document.getElementById('panel-' + sid);
        if (text.includes(query)) {{
            row.style.display = '';
        }} else {{
            row.style.display = 'none';
            panel.style.display = 'none';
            document.getElementById('arrow-' + sid).classList.remove('open');
        }}
    }});
}}
</script>
</body>
</html>"""


if __name__ == "__main__":
    asyncio.run(main())

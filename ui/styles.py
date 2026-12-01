"""Dark cosmic theme, crisp glitter sparkles, and glassmorphic dashboard styles."""

from __future__ import annotations

import html

DARK_GLITTER_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap');

:root {
    --tp-bg: #050711;
    --tp-card: rgba(13, 19, 38, 0.78);
    --tp-border: rgba(139, 92, 246, 0.30);
    --tp-cyan: #22D3EE;
    --tp-violet: #8B5CF6;
    --tp-pink: #EC4899;
    --tp-emerald: #10B981;
    --tp-amber: #F59E0B;
    --tp-rose: #F43F5E;
}

/* Hide default Streamlit chrome & reclaim full canvas width */
#MainMenu,
footer,
[data-testid="stToolbar"],
[data-testid="stDecoration"],
[data-testid="stStatusWidget"] {
    display: none !important;
}

header[data-testid="stHeader"] {
    background: transparent !important;
    height: 0.5rem !important;
}

.block-container {
    max-width: 1460px !important;
    padding: 1.1rem 2rem 2.5rem 2rem !important;
}

/* Cosmic dark background with vivid aurora */
.stApp {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    background:
        radial-gradient(ellipse 75% 48% at 10% -5%, rgba(124, 58, 237, 0.30), transparent 60%),
        radial-gradient(ellipse 65% 45% at 92% 0%, rgba(6, 182, 212, 0.24), transparent 55%),
        radial-gradient(ellipse 70% 45% at 50% 102%, rgba(236, 72, 153, 0.18), transparent 60%),
        #050711;
    color: #F3F4F6;
}

/* Visible multi-layer animated glitter & starlight */
.stApp::before,
.stApp::after {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 0;
}

.stApp::before {
    background-image:
        radial-gradient(2.2px 2.2px at 8% 15%, rgba(255, 255, 255, 0.95), transparent),
        radial-gradient(2px 2px at 18% 42%, rgba(103, 232, 249, 0.95), transparent),
        radial-gradient(2.5px 2.5px at 31% 11%, rgba(216, 180, 254, 0.95), transparent),
        radial-gradient(1.8px 1.8px at 47% 29%, rgba(255, 255, 255, 0.9), transparent),
        radial-gradient(2.4px 2.4px at 64% 16%, rgba(244, 114, 182, 0.95), transparent),
        radial-gradient(2px 2px at 78% 38%, rgba(34, 211, 238, 0.95), transparent),
        radial-gradient(2.5px 2.5px at 92% 14%, rgba(253, 224, 71, 0.9), transparent),
        radial-gradient(2px 2px at 14% 76%, rgba(196, 181, 253, 0.9), transparent),
        radial-gradient(2.2px 2.2px at 54% 82%, rgba(255, 255, 255, 0.9), transparent),
        radial-gradient(2px 2px at 85% 74%, rgba(103, 232, 249, 0.9), transparent);
    background-size: 380px 380px;
    animation: tpTwinkleA 4.2s ease-in-out infinite alternate;
    opacity: 0.78;
}

.stApp::after {
    background-image:
        radial-gradient(2.4px 2.4px at 11% 60%, rgba(255, 255, 255, 0.85), transparent),
        radial-gradient(2px 2px at 38% 48%, rgba(34, 211, 238, 0.85), transparent),
        radial-gradient(2.2px 2.2px at 59% 63%, rgba(244, 114, 182, 0.85), transparent),
        radial-gradient(2.6px 2.6px at 73% 88%, rgba(167, 139, 250, 0.95), transparent),
        radial-gradient(1.8px 1.8px at 90% 52%, rgba(253, 224, 71, 0.85), transparent);
    background-size: 460px 460px;
    animation: tpTwinkleB 6s ease-in-out infinite alternate;
    opacity: 0.58;
}

@keyframes tpTwinkleA {
    0% { opacity: 0.42; transform: translateY(0px); }
    100% { opacity: 0.92; transform: translateY(-7px); }
}

@keyframes tpTwinkleB {
    0% { opacity: 0.78; transform: translateY(0px); }
    100% { opacity: 0.30; transform: translateY(7px); }
}

@keyframes tpShimmerBorder {
    0% { background-position: 0% 50%; }
    50% { background-position: 100% 50%; }
    100% { background-position: 0% 50%; }
}

@keyframes tpSweep {
    0% { transform: translateX(-140%) skewX(-18deg); }
    100% { transform: translateX(300%) skewX(-18deg); }
}

section.main > div {
    position: relative;
    z-index: 1;
}

/* Shimmering Hero Banner */
.tp-hero {
    position: relative;
    overflow: hidden;
    padding: 1.25rem 1.65rem;
    border-radius: 18px;
    background: linear-gradient(135deg, rgba(19, 25, 52, 0.92), rgba(9, 13, 28, 0.94));
    box-shadow:
        0 0 45px rgba(139, 92, 246, 0.24),
        0 12px 32px rgba(0, 0, 0, 0.45),
        inset 0 1px 0 rgba(255, 255, 255, 0.14);
    margin-bottom: 1rem;
}

.tp-hero::before {
    content: "";
    position: absolute;
    inset: 0;
    padding: 1.6px;
    border-radius: 18px;
    background: linear-gradient(120deg, #8B5CF6, #22D3EE, #EC4899, #F59E0B, #8B5CF6);
    background-size: 300% 300%;
    animation: tpShimmerBorder 6.5s ease infinite;
    -webkit-mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
    -webkit-mask-composite: xor;
    mask-composite: exclude;
    pointer-events: none;
}

.tp-hero::after {
    content: "";
    position: absolute;
    top: 0;
    left: 0;
    width: 28%;
    height: 100%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.11), transparent);
    animation: tpSweep 6s ease-in-out infinite;
    pointer-events: none;
}

.tp-hero-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
}

.tp-title {
    font-size: 1.72rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    background: linear-gradient(90deg, #FFFFFF 0%, #DDD6FE 42%, #67E8F9 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0;
}

.tp-subtitle {
    color: #9CA3AF;
    font-size: 0.9rem;
    margin-top: 0.22rem;
}

/* Status & Glitter Pills */
.tp-pill-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
}

.tp-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.24rem 0.68rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    border: 1px solid rgba(255, 255, 255, 0.15);
    background: rgba(15, 23, 42, 0.80);
    white-space: nowrap;
}

.tp-pill-online {
    color: #34D399;
    border-color: rgba(16, 185, 129, 0.5);
    box-shadow: 0 0 14px rgba(16, 185, 129, 0.28);
}

.tp-pill-offline {
    color: #FB7185;
    border-color: rgba(244, 63, 94, 0.5);
    box-shadow: 0 0 14px rgba(244, 63, 94, 0.28);
}

.tp-pill-violet {
    color: #DDD6FE;
    border-color: rgba(139, 92, 246, 0.5);
    box-shadow: 0 0 14px rgba(139, 92, 246, 0.22);
}

.tp-pill-cyan {
    color: #A5F3FC;
    border-color: rgba(34, 211, 238, 0.5);
    box-shadow: 0 0 14px rgba(34, 211, 238, 0.20);
}

.tp-pill-amber {
    color: #FDE68A;
    border-color: rgba(245, 158, 11, 0.5);
    box-shadow: 0 0 14px rgba(245, 158, 11, 0.20);
}

/* Glass Cards */
.tp-card {
    background: var(--tp-card);
    border: 1px solid var(--tp-border);
    border-radius: 14px;
    padding: 0.95rem 1.15rem;
    backdrop-filter: blur(12px);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.07);
    margin-bottom: 0.8rem;
}

.tp-kpi-label {
    font-size: 0.70rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #9CA3AF;
    margin-bottom: 0.22rem;
    white-space: nowrap;
}

.tp-kpi-value {
    font-size: 1.55rem;
    font-weight: 800;
    background: linear-gradient(90deg, #FFFFFF, #67E8F9);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    line-height: 1.15;
}

.tp-msg-box {
    background: rgba(8, 13, 28, 0.88);
    border-left: 3px solid #22D3EE;
    border-radius: 10px;
    padding: 0.85rem 1rem;
    color: #E5E7EB;
    line-height: 1.55;
}

.tp-reasoning-box {
    background: rgba(19, 14, 42, 0.85);
    border-left: 3px solid #A78BFA;
    border-radius: 10px;
    padding: 0.85rem 1rem;
    color: #E5E7EB;
    line-height: 1.55;
}

/* Timeline Step Cards */
.tp-timeline-step {
    position: relative;
    padding: 0.75rem 1rem;
    margin-bottom: 0.55rem;
    border-radius: 12px;
    background: rgba(13, 18, 38, 0.82);
    border: 1px solid rgba(139, 92, 246, 0.26);
    border-left: 3px solid #22D3EE;
}

/* Dark Glass Tables */
.tp-table-wrap {
    overflow-x: auto;
    border-radius: 12px;
    border: 1px solid rgba(139, 92, 246, 0.30);
    background: rgba(10, 15, 32, 0.86);
    backdrop-filter: blur(10px);
    margin-bottom: 0.9rem;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.32);
}

.tp-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.84rem;
    color: #E5E7EB;
}

.tp-table th {
    text-align: left;
    padding: 0.65rem 0.85rem;
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #67E8F9;
    background: rgba(139, 92, 246, 0.16);
    border-bottom: 1px solid rgba(139, 92, 246, 0.28);
    white-space: nowrap;
}

.tp-table td {
    padding: 0.56rem 0.85rem;
    border-bottom: 1px solid rgba(255, 255, 255, 0.06);
    vertical-align: top;
}

.tp-table tr:last-child td {
    border-bottom: none;
}

.tp-table tr:hover td {
    background: rgba(34, 211, 238, 0.08);
}

/* Native metric & expander polish */
[data-testid="stMetric"] {
    background: rgba(13, 19, 38, 0.78);
    border: 1px solid rgba(139, 92, 246, 0.26);
    border-radius: 12px;
    padding: 0.72rem 0.9rem;
}

[data-testid="stExpander"] {
    background: rgba(11, 16, 33, 0.82);
    border: 1px solid rgba(139, 92, 246, 0.25);
    border-radius: 12px;
}

/* Action & Nav Buttons */
.stButton > button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    white-space: nowrap !important;
}

.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #7C3AED 0%, #2563EB 55%, #06B6D4 100%);
    border: 1px solid rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
    box-shadow: 0 0 22px rgba(124, 58, 237, 0.45);
}

.stButton > button[kind="primary"]:hover {
    box-shadow: 0 0 32px rgba(34, 211, 238, 0.65);
    transform: translateY(-1px);
}

.stButton > button:not([kind="primary"]) {
    background: rgba(15, 22, 46, 0.88);
    border: 1px solid rgba(139, 92, 246, 0.32);
    color: #E5E7EB;
}

.stButton > button:not([kind="primary"]):hover {
    border-color: rgba(34, 211, 238, 0.65);
    color: #FFFFFF;
    box-shadow: 0 0 16px rgba(34, 211, 238, 0.22);
}

code {
    font-family: 'JetBrains Mono', monospace;
}
</style>
"""


def pill_html(text: str, tone: str = "violet") -> str:
    """Render an escaped HTML status badge."""
    tone_class = {
        "online": "tp-pill-online",
        "offline": "tp-pill-offline",
        "violet": "tp-pill-violet",
        "cyan": "tp-pill-cyan",
        "amber": "tp-pill-amber",
    }.get(tone, "tp-pill-violet")
    return f'<span class="tp-pill {tone_class}">{html.escape(text)}</span>'


def priority_tone(priority: str) -> str:
    p = priority.lower()
    if p == "critical":
        return "offline"
    if p == "high":
        return "amber"
    if p == "medium":
        return "violet"
    return "cyan"


def decision_tone(decision: str | None) -> str:
    if decision == "auto_resolve":
        return "online"
    if decision == "escalate":
        return "amber"
    return "violet"


def render_html_table(rows: list[dict[str, object]], columns: list[tuple[str, str]]) -> str:
    """Render a dark-glass HTML table without importing pandas/pyarrow."""
    if not rows:
        return ""
    header_cells = "".join(f"<th>{html.escape(label)}</th>" for _, label in columns)
    body_rows: list[str] = []
    for row in rows:
        tds = []
        for key, _ in columns:
            val = row.get(key)
            if isinstance(val, list):
                text = ", ".join(str(v) for v in val) if val else "—"
            elif val is None or val == "":
                text = "—"
            else:
                text = str(val)
            tds.append(f"<td>{html.escape(text)}</td>")
        body_rows.append(f"<tr>{''.join(tds)}</tr>")
    return (
        '<div class="tp-table-wrap"><table class="tp-table">'
        f"<thead><tr>{header_cells}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table></div>"
    )

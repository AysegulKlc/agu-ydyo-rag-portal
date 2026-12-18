"""AGU YDYO Regulation & SOP Decision Portal (Streamlit).

Çalıştırma:
    streamlit run app_agu.py
"""

from datetime import date
import html
import re

import streamlit as st

from src import agu_store, config
from src.agu_calendar import (
    FULL_DAY_HOLIDAYS,
    HALF_DAY_HOLIDAYS,
    PROCEDURES,
    add_business_days,
    check_date_status,
)
from src.agu_cite import build_label
from src.agu_cloud import list_cloud_documents
from src.agu_rag import ROLE_HINTS, answer_query, get_runtime_mode

st.set_page_config(
    page_title="AGU YDYO Regulation & SOP Decision Portal",
    page_icon="📘",
    layout="wide",
    initial_sidebar_state="collapsed",
)

ROLES = list(ROLE_HINTS.keys())

QUICK_ROW_1: list[tuple[str, str]] = [
    (
        "Attendance & Absence Limit",
        "What is the attendance requirement and absence limit in the preparatory program?",
    ),
    (
        "Medical Report SOP",
        "I received a medical report during the semester. Within how many days and where must I submit it?",
    ),
    (
        "Passing Grade & Calendar",
        "What is the passing grade in the preparatory program and when is the course withdrawal period in Fall 2026-2027?",
    ),
    (
        "Exam Grade Appeal",
        "How many days do I have to appeal an exam grade after the grades are announced?",
    ),
]

QUICK_ROW_2: list[tuple[str, str]] = [
    (
        "Curriculum (PREPPS200)",
        "What is the course code, hours, ECTS, and prerequisite for Presentation Skills (PREPPS200)?",
    ),
    (
        "14 May 2027 Deadline",
        "If an exam grade is announced on 14 May 2027, how many business days do I have to appeal and what official holidays follow in May 2027?",
    ),
    (
        "24 April 2026 Holiday Check",
        "Is 24 April 2026 an official public holiday in Turkey?",
    ),
]

_MONTHS_EN = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
_DATE_MENTION_RE = re.compile(
    r"\b(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(202[67])\b",
    re.I,
)


def _extract_mentioned_date(text: str) -> date | None:
    m = _DATE_MENTION_RE.search(text)
    if not m:
        return None
    try:
        return date(int(m.group(3)), _MONTHS_EN[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def _inject_portal_css() -> None:
    st.markdown(
        """
        <style>
        /* --- Global canvas & remove default Streamlit top header overlap --- */
        [data-testid="stHeader"],
        [data-testid="stDecoration"],
        [data-testid="stToolbar"],
        #MainMenu,
        footer {
            display: none !important;
            visibility: hidden !important;
            height: 0 !important;
        }
        [data-testid="stAppViewContainer"] {
            background-color: #F4F6F9 !important;
            color: #1E293B;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
        }
        [data-testid="stMainBlockContainer"],
        .block-container {
            max-width: 100% !important;
            padding: 0 !important;
            margin: 0 !important;
        }
        section.main > div {
            padding-top: 0 !important;
        }

        /* --- Full-bleed dark navy top banner (#0F274A) --- */
        .st-key-portal_banner {
            background-color: #0F274A;
            width: 100%;
            padding: 40px 0 30px 0 !important;
            margin: 0 0 24px 0 !important;
            border-bottom: 1px solid #0B1D38;
            box-sizing: border-box;
            overflow: visible !important;
        }
        .st-key-portal_banner > div {
            max-width: 960px;
            margin: 0 auto;
            padding: 0 24px;
        }
        .portal-title {
            font-family: Georgia, "Times New Roman", Cambria, serif;
            font-size: clamp(1.6rem, 2.6vw, 2.1rem);
            font-weight: 700;
            color: #FFFFFF;
            margin: 0 0 8px 0;
            padding-top: 2px;
            line-height: 1.28;
            letter-spacing: -0.01em;
        }
        .portal-subtitle {
            font-size: 0.96rem;
            color: #D5E0EE;
            margin: 0 0 20px 0;
            line-height: 1.4;
            font-weight: 400;
        }
        .role-label {
            color: #E5EDF7;
            font-size: 0.92rem;
            font-weight: 600;
            padding-top: 9px;
            white-space: nowrap;
        }
        .mode-pill {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            padding: 6px 12px;
            border-radius: 999px;
            font-size: 0.80rem;
            font-weight: 600;
            letter-spacing: 0.01em;
            white-space: nowrap;
        }
        .mode-pill-local {
            background: rgba(16, 185, 129, 0.16);
            border: 1px solid rgba(110, 231, 183, 0.45);
            color: #D1FAE5;
        }
        .mode-pill-cloud {
            background: rgba(56, 189, 248, 0.16);
            border: 1px solid rgba(125, 211, 252, 0.45);
            color: #E0F2FE;
        }
        .mode-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            display: inline-block;
        }
        .mode-dot-local { background: #34D399; }
        .mode-dot-cloud { background: #38BDF8; }
        .mode-pill-wrap {
            display: flex;
            justify-content: flex-end;
            padding-top: 4px;
        }
        .st-key-portal_banner [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
            background-color: #FFFFFF !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: 8px !important;
            color: #0F274A !important;
            font-weight: 500;
            min-height: 40px;
        }
        .st-key-portal_banner [data-testid="stSelectbox"] svg {
            fill: #0F274A !important;
        }

        /* --- Centered content column --- */
        .st-key-portal_main {
            max-width: 960px;
            margin: 0 auto;
            padding: 0 24px 48px 24px;
        }

        /* --- KVKK warning banner --- */
        .kvkk-banner {
            background-color: #FEF3D6;
            border: 1px solid #F2D794;
            border-left: 5px solid #B45309;
            border-radius: 8px;
            padding: 15px 18px;
            color: #1F2937;
            font-size: 0.94rem;
            margin-bottom: 16px;
        }
        .kvkk-banner strong {
            color: #111827;
            font-weight: 700;
        }

        /* --- White rounded portal cards --- */
        .st-key-nav_card,
        .st-key-assistant_card,
        .st-key-answer_card,
        .st-key-calc_card,
        .st-key-calc_result_card,
        .st-key-corpus_card {
            background-color: #FFFFFF;
            border: 1px solid #DCE3EC;
            border-radius: 10px;
            padding: 16px 20px;
            margin-bottom: 16px;
            box-shadow: 0 1px 2px rgba(15, 39, 74, 0.04);
        }
        .st-key-assistant_card,
        .st-key-answer_card,
        .st-key-calc_card,
        .st-key-calc_result_card,
        .st-key-corpus_card {
            padding: 20px 22px;
        }

        /* --- Primary dark navy buttons (active tab + Ask form submit) --- */
        .st-key-portal_main button[kind="primary"],
        .st-key-portal_main button[kind="primaryFormSubmit"],
        .st-key-portal_main [data-testid="stBaseButton-primary"],
        .st-key-portal_main [data-testid="stBaseButton-primaryFormSubmit"],
        .st-key-assistant_card [data-testid="stFormSubmitButton"] button {
            background-color: #0F274A !important;
            color: #FFFFFF !important;
            border: 1px solid #0F274A !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
            padding: 0.45rem 1.05rem !important;
            min-height: 42px;
        }
        .st-key-portal_main button[kind="primary"]:hover,
        .st-key-portal_main button[kind="primaryFormSubmit"]:hover,
        .st-key-portal_main [data-testid="stBaseButton-primary"]:hover,
        .st-key-portal_main [data-testid="stBaseButton-primaryFormSubmit"]:hover,
        .st-key-assistant_card [data-testid="stFormSubmitButton"] button:hover {
            background-color: #1B3B6F !important;
            border-color: #1B3B6F !important;
            color: #FFFFFF !important;
        }

        /* --- Secondary white buttons (inactive tabs + quick prompts) --- */
        .st-key-portal_main button[kind="secondary"] {
            background-color: #FFFFFF !important;
            color: #1E293B !important;
            border: 1px solid #D5DDE8 !important;
            border-radius: 8px !important;
            font-weight: 500 !important;
            font-size: 0.90rem !important;
            padding: 0.42rem 0.85rem !important;
            min-height: 40px;
        }
        .st-key-portal_main button[kind="secondary"]:hover {
            background-color: #F8FAFC !important;
            border-color: #0F274A !important;
            color: #0F274A !important;
        }

        /* --- Text input inside Assistant card --- */
        .st-key-assistant_card [data-testid="stTextInput"] input {
            background-color: #FFFFFF !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: 8px !important;
            padding: 0.55rem 0.85rem !important;
            font-size: 0.96rem !important;
            color: #0F172A !important;
            min-height: 42px;
        }
        .st-key-assistant_card [data-testid="stTextInput"] input:focus {
            border-color: #0F274A !important;
            box-shadow: 0 0 0 1px #0F274A !important;
        }

        .portal-footnote {
            color: #5B6B80;
            font-size: 0.84rem;
            margin-top: 8px;
            margin-bottom: 0;
        }

        /* --- Answer & badges --- */
        .answer-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 12px;
            padding-bottom: 10px;
            border-bottom: 1px solid #E8EEF5;
        }
        .answer-question {
            font-weight: 600;
            color: #0F274A;
            font-size: 1.02rem;
        }
        .role-chip {
            display: inline-block;
            background: #E8F0FA;
            color: #0F274A;
            border: 1px solid #C7D9F0;
            border-radius: 999px;
            padding: 2px 10px;
            font-size: 0.78rem;
            font-weight: 600;
        }
        .badge-active {
            display: inline-block;
            background: #DCFCE7;
            color: #166534;
            border: 1px solid #86EFAC;
            border-radius: 999px;
            padding: 2px 9px;
            font-size: 0.75rem;
            font-weight: 700;
        }
        .badge-superseded {
            display: inline-block;
            background: #FEF3C7;
            color: #92400E;
            border: 1px solid #FCD34D;
            border-radius: 999px;
            padding: 2px 9px;
            font-size: 0.75rem;
            font-weight: 700;
        }
        .det-callout {
            background: #F0F6FF;
            border: 1px solid #C5DCFA;
            border-left: 4px solid #0F274A;
            border-radius: 8px;
            padding: 12px 15px;
            margin-top: 12px;
            font-size: 0.90rem;
            color: #1E293B;
        }
        .deadline-hero {
            background: #F8FAFC;
            border: 1px solid #DCE3EC;
            border-left: 5px solid #0F274A;
            border-radius: 8px;
            padding: 16px 20px;
            margin: 12px 0 16px 0;
        }
        .deadline-label {
            font-size: 0.80rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #64748B;
            font-weight: 700;
        }
        .deadline-date {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 1.65rem;
            font-weight: 700;
            color: #0F274A;
            margin: 4px 0;
        }
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
            margin-bottom: 16px;
        }
        .kpi-box {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 8px;
            padding: 12px 14px;
        }
        .kpi-val {
            font-size: 1.45rem;
            font-weight: 700;
            color: #0F274A;
        }
        .kpi-lbl {
            font-size: 0.80rem;
            color: #64748B;
            font-weight: 600;
        }
        table.corpus-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.88rem;
        }
        table.corpus-table th {
            text-align: left;
            background: #F8FAFC;
            color: #334155;
            padding: 10px 10px;
            border-bottom: 2px solid #E2E8F0;
            font-weight: 600;
        }
        table.corpus-table td {
            padding: 10px 10px;
            border-bottom: 1px solid #EDF2F7;
            vertical-align: middle;
            color: #1E293B;
        }
        table.corpus-table tr:hover td {
            background: #FAFCFF;
        }
        .mono-file {
            font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
            font-size: 0.78rem;
            color: #64748B;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _init_state() -> None:
    st.session_state.setdefault("active_tab", "Assistant")
    st.session_state.setdefault("role", ROLES[0])
    st.session_state.setdefault("question_input", "")
    st.session_state.setdefault("pending_question", None)
    st.session_state.setdefault("last_question", None)
    st.session_state.setdefault("last_role", ROLES[0])
    st.session_state.setdefault("last_result", None)
    st.session_state.setdefault("calc_start_date", date(2027, 5, 14))


def _render_banner() -> None:
    mode, mode_label = get_runtime_mode()
    pill_cls = "mode-pill-local" if mode == "local" else "mode-pill-cloud"
    dot_cls = "mode-dot-local" if mode == "local" else "mode-dot-cloud"
    with st.container(key="portal_banner"):
        st.markdown(
            '<div class="portal-title">AGU YDYO Regulation &amp; SOP Decision Portal</div>'
            '<div class="portal-subtitle">Industrial Engineering Project — Abdullah Gül University</div>',
            unsafe_allow_html=True,
        )
        c_lbl, c_sel, c_mode = st.columns([0.55, 2.7, 6.75], vertical_alignment="center")
        with c_lbl:
            st.markdown('<div class="role-label">Role</div>', unsafe_allow_html=True)
        with c_sel:
            st.selectbox(
                "Role",
                options=ROLES,
                key="role",
                label_visibility="collapsed",
            )
        with c_mode:
            st.markdown(
                f'<div class="mode-pill-wrap">'
                f'<span class="mode-pill {pill_cls}">'
                f'<span class="mode-dot {dot_cls}"></span>'
                f"Mode: {html.escape(mode_label)}"
                f"</span></div>",
                unsafe_allow_html=True,
            )


def _render_nav_card() -> None:
    tabs = ["Assistant", "Deadline calculator", "Corpus & versions"]
    with st.container(key="nav_card"):
        c1, c2, c3, _ = st.columns([1.25, 2.0, 1.95, 4.8])
        for col, tab_name in zip((c1, c2, c3), tabs):
            with col:
                btn_type = "primary" if st.session_state.active_tab == tab_name else "secondary"
                if st.button(tab_name, key=f"nav_{tab_name}", type=btn_type, use_container_width=True):
                    st.session_state.active_tab = tab_name
                    st.rerun()


def _trigger_quick_question(q_text: str) -> None:
    st.session_state.question_input = q_text
    st.session_state.pending_question = q_text


def _render_deterministic_hint(question: str) -> None:
    d = _extract_mentioned_date(question)
    if d is None:
        return
    status = check_date_status(d)
    lines = [
        f"<strong>Deterministic Holiday Check ({d.strftime('%d %B %Y, %A')}):</strong> "
        f"{html.escape(status['kind'])} — {html.escape(status['detail'])} "
        f"<code>[{html.escape(status['citation'])}]</code>"
    ]
    if "deadline" in question.lower() or "appeal" in question.lower():
        calc = add_business_days(d, 2)
        skipped_txt = ", ".join(
            f"{s['date'].strftime('%d %b')} ({s['reason'].split(':')[0]})" for s in calc["skipped"]
        )
        lines.append(
            f"<br><strong>Exam Grade Appeal Deadline (2 business days, Madde 13):</strong> "
            f"<strong>{calc['deadline'].strftime('%A, %d %B %Y')}</strong>"
            + (f" — skipped: {html.escape(skipped_txt)}" if skipped_txt else "")
        )
    st.markdown(f'<div class="det-callout">{"".join(lines)}</div>', unsafe_allow_html=True)


def _render_assistant_tab() -> None:
    with st.container(key="assistant_card"):
        with st.form("ask_form", clear_on_submit=False, border=False):
            q_col, b_col = st.columns([8.6, 1.4], vertical_alignment="center")
            with q_col:
                q_val = st.text_input(
                    "Question",
                    key="question_input",
                    placeholder="Ask about attendance, reports, grade appeals, curriculum, or deadlines...",
                    label_visibility="collapsed",
                )
            with b_col:
                submitted = st.form_submit_button("Ask", type="primary", use_container_width=True)
            if submitted and q_val.strip():
                st.session_state.pending_question = q_val.strip()

        r1_cols = st.columns([1.35, 1.05, 1.30, 1.05])
        for col, (lbl, prompt_text) in zip(r1_cols, QUICK_ROW_1):
            with col:
                st.button(
                    lbl,
                    key=f"quick_{lbl}",
                    type="secondary",
                    use_container_width=True,
                    on_click=_trigger_quick_question,
                    args=(prompt_text,),
                )

        r2_cols = st.columns([1.20, 1.15, 1.35, 1.05])
        for col, (lbl, prompt_text) in zip(r2_cols[:3], QUICK_ROW_2):
            with col:
                st.button(
                    lbl,
                    key=f"quick_{lbl}",
                    type="secondary",
                    use_container_width=True,
                    on_click=_trigger_quick_question,
                    args=(prompt_text,),
                )

        st.markdown(
            '<p class="portal-footnote">'
            "Hybrid Rule &amp; Deterministic Holiday Engine grounded in 14 official AGU &amp; Law No. 2429 documents (2026–2027)."
            "</p>",
            unsafe_allow_html=True,
        )

    pending = st.session_state.pop("pending_question", None)
    if pending:
        role = st.session_state.role
        with st.spinner("Searching verified AGU documents..."):
            res = answer_query(pending, role=role)
        st.session_state.last_question = pending
        st.session_state.last_role = role
        st.session_state.last_result = res

    res = st.session_state.last_result
    if res is not None:
        q_shown = st.session_state.last_question or ""
        role_shown = st.session_state.last_role or ROLES[0]
        with st.container(key="answer_card"):
            st.markdown(
                f'<div class="answer-header">'
                f'<span class="answer-question">{html.escape(q_shown)}</span>'
                f'<span class="role-chip">Role: {html.escape(role_shown)}</span>'
                f"</div>",
                unsafe_allow_html=True,
            )
            if res["has_superseded"] and not res["abstained"]:
                st.info(
                    "Related text was also found in SUPERSEDED (outdated) documents. "
                    "Only ACTIVE documents are currently valid."
                )
            st.markdown(res["answer"])
            if not res.get("deterministic"):
                _render_deterministic_hint(q_shown)
            if res["invalid_citations"]:
                st.error(f"Unverified citation IDs: {', '.join(res['invalid_citations'])}")
            if res["uncited"]:
                st.warning("This answer contains no citations; verify directly against the passages below.")
            st.caption(f"Response time: {res['latency']:.1f} s")
            if res["chunks"]:
                with st.expander("Retrieved passages"):
                    for c in res["chunks"]:
                        lbl = build_label(c["status"], c["year"], c["title"], c["label"], c["page"])
                        st.markdown(f"**[{c['id']}] {lbl}** (score {c['score']:.3f})")
                        st.text(c["content"][:700])


def _render_calculator_tab() -> None:
    with st.container(key="calc_card"):
        st.subheader("Deterministic Business-Day Deadline Calculator")
        st.caption(
            "Skips weekends and official Turkish public holidays (2026–2027) grounded in Law No. 2429 "
            "and the uploaded 2026 & 2027 Holiday Lists."
        )

        proc_options = [p.label for p in PROCEDURES] + ["Custom Business Days"]
        col1, col2 = st.columns([2.2, 1.2])
        with col1:
            selected_proc = st.selectbox("Procedure / Regulation Rule", options=proc_options, key="calc_proc")
        with col2:
            start_dt = st.date_input(
                "Start Date",
                value=st.session_state.calc_start_date,
                min_value=date(2026, 1, 1),
                max_value=date(2027, 12, 31),
                key="calc_date_input",
            )
            st.session_state.calc_start_date = start_dt

        rule = next((p for p in PROCEDURES if p.label == selected_proc), None)
        if rule is not None:
            n_days = rule.business_days
            citation = rule.citation
            rule_summary = f"{rule.summary} Start date: {rule.start_hint}."
        else:
            n_days = int(st.number_input("Number of business days", min_value=1, max_value=30, value=3, step=1))
            citation = "ACTIVE · Kanun 2429 Ulusal Bayram ve Genel Tatiller + 2026/2027 Holiday Lists"
            rule_summary = f"Custom calculation for {n_days} business day(s)."

        skip_half = st.checkbox(
            "Treat half-day holiday eves (Arife, afternoon from 13:00) as non-business days",
            value=False,
            key="calc_skip_half",
        )

        p1, p2, p3, _ = st.columns([1.6, 1.5, 1.0, 2.0])
        with p1:
            if st.button("Preset: 14 May 2027", key="preset_may14", type="secondary", use_container_width=True):
                st.session_state.calc_start_date = date(2027, 5, 14)
                st.rerun()
        with p2:
            if st.button("Preset: 24 April 2026", key="preset_apr24", type="secondary", use_container_width=True):
                st.session_state.calc_start_date = date(2026, 4, 24)
                st.rerun()
        with p3:
            if st.button("Preset: 28 Oct 2026", key="preset_oct28", type="secondary", use_container_width=True):
                st.session_state.calc_start_date = date(2026, 10, 28)
                st.rerun()

    calc = add_business_days(start_dt, n_days, skip_half_days=skip_half)
    start_status = check_date_status(start_dt)

    with st.container(key="calc_result_card"):
        st.markdown(
            f'<div class="deadline-hero">'
            f'<div class="deadline-label">Calculated Submission Deadline</div>'
            f'<div class="deadline-date">{calc["deadline"].strftime("%A, %d %B %Y")}</div>'
            f"<div><strong>Rule:</strong> {html.escape(rule_summary)}</div>"
            f'<div style="margin-top:6px;"><span class="badge-active">{html.escape(citation)}</span></div>'
            f"</div>",
            unsafe_allow_html=True,
        )

        st.markdown(
            f"**Start Date Holiday Check ({start_dt.strftime('%d %B %Y, %A')}):** "
            f"`{start_status['kind']}` — {start_status['detail']}"
        )

        if calc["half_days"]:
            notes = "; ".join(f"{h['date'].strftime('%d %b %Y')}: {h['detail']}" for h in calc["half_days"])
            st.warning(f"Half-day eve inside window: {notes}")

        st.markdown("**Day-by-day calculation trace**")
        trace_rows = [
            {
                "Date": row["date"].strftime("%Y-%m-%d"),
                "Weekday": row["day_name"],
                "Status": row["action"],
                "Detail": row["reason"],
            }
            for row in calc["trace"]
        ]
        st.dataframe(trace_rows, use_container_width=True, hide_index=True)

        with st.expander("Official Turkish Public Holidays Reference (2026–2027)"):
            hol_rows = []
            for d, (name, cit) in sorted(FULL_DAY_HOLIDAYS.items()):
                hol_rows.append({"Date": d.strftime("%Y-%m-%d"), "Weekday": d.strftime("%A"), "Type": "Full Day", "Holiday": name, "Source": cit})
            for d, (name, cit) in sorted(HALF_DAY_HOLIDAYS.items()):
                hol_rows.append({"Date": d.strftime("%Y-%m-%d"), "Weekday": d.strftime("%A"), "Type": "Half Day (Eve)", "Holiday": name, "Source": cit})
            hol_rows.sort(key=lambda r: r["Date"])
            st.dataframe(hol_rows, use_container_width=True, hide_index=True)


def _load_corpus_docs() -> tuple[list[dict], str]:
    mode, _ = get_runtime_mode()
    if mode == "local" and config.DB_PATH.exists():
        conn = agu_store.connect()
        try:
            docs = agu_store.list_documents(conn)
            if docs:
                return docs, "SQLite (`db/rag.db`)"
        finally:
            conn.close()
    return list_cloud_documents(), "pre-indexed JSONL (`data/agu_chunks_preview.jsonl`)"


def _render_corpus_tab() -> None:
    docs, source_desc = _load_corpus_docs()
    n_total = len(docs)
    n_active = sum(1 for d in docs if d["status"] == "ACTIVE")
    n_sup = sum(1 for d in docs if d["status"] == "SUPERSEDED")
    n_chunks = sum(d["chunk_count"] for d in docs)

    with st.container(key="corpus_card"):
        st.subheader("Indexed Regulation Corpus & Document Versions")
        st.caption(f"Live metadata loaded from {source_desc}. Only ACTIVE documents are authoritative; UNTRUSTED sources are excluded from retrieval.")

        st.markdown(
            f'<div class="kpi-grid">'
            f'<div class="kpi-box"><div class="kpi-val">{n_total}</div><div class="kpi-lbl">Indexed PDFs</div></div>'
            f'<div class="kpi-box"><div class="kpi-val">{n_active}</div><div class="kpi-lbl">ACTIVE Versions</div></div>'
            f'<div class="kpi-box"><div class="kpi-val">{n_sup}</div><div class="kpi-lbl">SUPERSEDED Versions</div></div>'
            f'<div class="kpi-box"><div class="kpi-val">{n_chunks}</div><div class="kpi-lbl">Indexed Chunks</div></div>'
            f"</div>",
            unsafe_allow_html=True,
        )

        flt = st.radio(
            "Filter by status",
            options=["All", "ACTIVE", "SUPERSEDED"],
            horizontal=True,
            key="corpus_filter",
        )
        shown = docs if flt == "All" else [d for d in docs if d["status"] == flt]

        rows_html = []
        for d in shown:
            badge_cls = "badge-active" if d["status"] == "ACTIVE" else "badge-superseded"
            year_txt = str(d["year"]) if d["year"] else "Law (standing)"
            pages_txt = f"p.{d['min_page']}" if d["min_page"] == d["max_page"] else f"p.{d['min_page']}–{d['max_page']}"
            rows_html.append(
                f"<tr>"
                f'<td><span class="{badge_cls}">{html.escape(d["status"])}</span></td>'
                f"<td>{html.escape(year_txt)}</td>"
                f'<td><strong>{html.escape(d["doc_title"])}</strong><br>'
                f'<span class="mono-file">{html.escape(d["doc_file"])}</span></td>'
                f"<td>{html.escape(pages_txt)}</td>"
                f"<td><strong>{d['chunk_count']}</strong></td>"
                f"</tr>"
            )

        st.markdown(
            '<table class="corpus-table">'
            "<thead><tr><th>Status</th><th>Year</th><th>Document &amp; Source File</th><th>Pages</th><th>Chunks</th></tr></thead>"
            f"<tbody>{''.join(rows_html)}</tbody>"
            "</table>",
            unsafe_allow_html=True,
        )


def main() -> None:
    _init_state()
    _inject_portal_css()
    _render_banner()

    with st.container(key="portal_main"):
        st.markdown(
            '<div class="kvkk-banner">'
            "<strong>KVKK notice:</strong> do not enter student IDs, names, health details or other personal data."
            "</div>",
            unsafe_allow_html=True,
        )
        _render_nav_card()
        if st.session_state.active_tab == "Assistant":
            _render_assistant_tab()
        elif st.session_state.active_tab == "Deadline calculator":
            _render_calculator_tab()
        else:
            _render_corpus_tab()


if __name__ == "__main__":
    main()

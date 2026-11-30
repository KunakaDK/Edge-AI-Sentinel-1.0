import base64
import os
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

# Configuration
# Address of the Raspberry Pi service and the read key it expects (see .env.example).
PI_URL = os.getenv("SENTINEL_URL", "http://127.0.0.1:8002")
API_KEY = os.getenv("SENTINEL_API_KEY", "")
HEADERS = {"X-API-Key": API_KEY}

st.set_page_config(
    page_title="Sentinel · Edge-AI",
    page_icon="[S]",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Theme : MODE CLAIR UNIQUEMENT
T = dict(
    bg="#F1F5F9",
    bg2="#FFFFFF",
    bg3="#E2EAF4",
    border="#CBD5E1",
    text="#0F172A",
    muted="#475569",
    subtext="#334155",
    accent="#1D4ED8",
    accent2="#1D4ED8",
    green="#059669",
    orange="#1D4ED8",
    red="#DC2626",
    yellow="#94A3B8",
    banner_bg="rgba(30, 58, 98, 0.9)",
    kpi_bg="linear-gradient(135deg,#FFFFFF 0%,#F8FAFC 100%)",
    svc_bg="#FFFFFF",
    chart_grid="#CBD5E1",
    chart_font="#475569",
    chart_title="#0F172A",
    plot_bg="rgba(255,255,255,0)",
    stats_bg="#EFF6FF",
    divider="linear-gradient(90deg,transparent,#CBD5E1,transparent)",
    footer_color="#94A3B8",
)

C_MAIN = T["accent"]
C_MAE = "#0369A1"
C_THR = T["red"]
C_OK = T["green"]
C_G1 = "#1D4ED8"
C_G2 = "rgba(29,78,216,0.55)"
C_G3 = "rgba(29,78,216,0.25)"


# Image de fond
def load_bg_image(path):
    if os.path.exists(path):
        ext = path.rsplit(".", 1)[-1].lower()
        mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp"}.get(ext, "jpeg")
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return f"data:image/{mime};base64,{data}"
    return None


DASHBOARD_DIR = os.path.dirname(os.path.abspath(__file__))
bg_image_b64 = load_bg_image(os.path.join(DASHBOARD_DIR, "assets", "bg_light.png"))
overlay_color = "rgba(0,0,0,0)"
bg_solid = "transparent" if bg_image_b64 else T["bg"]

if bg_image_b64:
    bg_css = (
        "body, div.stApp {"
        "  background-image: url('" + bg_image_b64 + "') !important;"
        "  background-size: cover !important;"
        "  background-attachment: fixed !important;"
        "  background-position: center center !important;"
        "  background-repeat: no-repeat !important;"
        "}"
        "div[data-testid='stAppViewContainer']::before {"
        "  content: '';"
        "  position: fixed; inset: 0;"
        "  background: " + overlay_color + ";"
        "  z-index: 0; pointer-events: none;"
        "}"
        "div[data-testid='stAppViewContainer'] > * {"
        "  position: relative; z-index: 1;"
        "}"
    )
else:
    bg_css = ""

# CSS
st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=DM+Sans:wght@300;400;500;600&display=swap');

{bg_css}

html, body, [class*="css"] {{
    font-family: 'DM Sans', sans-serif;
    background-color: {bg_solid} !important;
    color: {T["text"]} !important;
}}
#MainMenu, footer, header {{ visibility: hidden; }}
.block-container {{
    padding: 1.5rem 2rem 2rem;
    max-width: 1400px;
    padding-top: 5.5rem;
}}
div[data-testid="stDecoration"] {{ display: none; }}
section[data-testid="stSidebar"],
div[data-testid="stAppViewContainer"],
div[data-testid="stVerticalBlock"],
div[data-testid="stHorizontalBlock"],
div[data-testid="column"],
div.stApp, div.main {{
    background-color: {bg_solid} !important;
}}
div[data-testid="stMarkdownContainer"] p,
div[data-testid="stMarkdownContainer"] li,
div[data-testid="stMarkdownContainer"] strong,
label, span, p {{ color: {T["text"]} !important; }}
div[data-testid="stAlert"] {{
    background-color: {T["bg2"]} !important;
    color: {T["text"]} !important;
    border-color: {T["border"]} !important;
}}
.stDataFrame, .stDataFrame th, .stDataFrame td {{
    background-color: {T["bg2"]} !important;
    color: {T["text"]} !important;
    border-color: {T["border"]} !important;
}}
iframe[data-testid="stDataFrame"] {{ background-color: {T["bg2"]} !important; }}
div[data-testid="stSpinner"] p {{ color: {T["muted"]} !important; }}

/* Banner fixe */
#sentinel-banner {{
    background: {T["banner_bg"]};
    border-bottom: 1px solid {T["border"]};
    border-top: 3px solid {T["accent"]};
    padding: 0.8rem 2rem;
    display: flex; align-items: center; justify-content: space-between;
    gap: 1.5rem; position: fixed; top: 0; left: 0; right: 0;
    z-index: 99999; box-shadow: 0 2px 12px rgba(0,0,0,0.25);
}}
.banner-title {{
    font-family: 'Space Mono', monospace;
    font-size: 1.05rem; font-weight: 700;
    color: #FFFFFF; letter-spacing: -0.02em; line-height: 1.2;
}}
.banner-sub {{
    font-size: 0.66rem; color: rgba(255,255,255,0.65);
    margin-top: 2px; letter-spacing: 0.06em; text-transform: uppercase;
}}
.banner-dot {{
    width: 8px; height: 8px; background: {T["green"]}; border-radius: 50%;
    box-shadow: 0 0 10px {T["green"]}; display: inline-block;
    margin-right: 7px; animation: pulse 2s infinite;
}}
.banner-dot-alert {{
    width: 8px; height: 8px; background: {T["red"]}; border-radius: 50%;
    box-shadow: 0 0 10px {T["red"]}; display: inline-block;
    margin-right: 7px; animation: pulse 1s infinite;
}}
@keyframes pulse {{
    0%,100% {{ opacity:1; transform:scale(1); }}
    50%      {{ opacity:.5; transform:scale(.85); }}
}}
.banner-status {{ font-family: 'Space Mono', monospace; font-size: 0.68rem; }}

.section-label {{
    font-family: 'Space Mono', monospace; font-size: 0.62rem;
    letter-spacing: 0.15em; text-transform: uppercase;
    color: {T["muted"]}; margin-bottom: 0.75rem;
    border-left: 2px solid {T["accent"]}; padding-left: 10px;
}}

.kpi-card {{
    background: linear-gradient(130deg, rgba(10,124,179,1) 0%, rgb(25,117,161,1) 20%,
                #5673c5 60%, rgba(55,84,163,0.8) 100%);
    border: 2px solid rgba(232,229,254,1);
    box-shadow: 0 5px 5px rgba(30,30,30,0.3), 0 0 0 1px rgb(232,229,254) inset;
    border-radius: 12px; padding: 1.2rem 1.4rem;
    position: relative; overflow: hidden; height: 100%;
}}
.kpi-card-alert {{
    background: linear-gradient(130deg, rgba(185,28,28,0.9) 0%,
                rgba(220,38,38,0.8) 40%, rgba(185,28,28,0.7) 100%);
    border: 2px solid rgba(254,202,202,1);
    box-shadow: 0 5px 5px rgba(30,30,30,0.3), 0 0 0 1px rgb(254,202,202) inset;
    border-radius: 12px; padding: 1.2rem 1.4rem;
    position: relative; overflow: hidden; height: 100%;
}}
.kpi-value {{
    font-family: 'Space Mono', monospace; font-size: 1.8rem; font-weight: 700;
    color: #FFFFFF; line-height: 1; margin-bottom: 2px;
}}
.kpi-unit  {{ font-family: 'Space Mono', monospace; font-size: .85rem; color: rgba(255,255,255,0.6); }}
.kpi-label {{ font-size: .72rem; color: rgba(255,255,255,0.7);
              text-transform: uppercase; letter-spacing: .08em; margin-top: 4px; }}
.kpi-alert-badge {{
    font-size: .62rem; color: rgba(255,255,255,0.9);
    background: rgba(255,255,255,0.15); border-radius: 4px;
    padding: 2px 6px; margin-top: 6px; display: inline-block;
    font-family: 'Space Mono', monospace;
}}

.stat-card {{
    background: rgba(255,255,255,0.6);
    border: 2px solid rgba(30, 58, 98, 1);
    box-shadow: 0 5px 5px rgba(30, 30, 30, 0.5),
                0 0 0 1px rgb(30, 58, 98) inset;
    border-radius: 12px; padding: 1rem 1.2rem;
}}
.stat-value {{
    font-family: 'Space Mono', monospace; font-size: 1.6rem; font-weight: 700;
    color: {T["accent"]}; line-height: 1; margin-bottom: 2px;
}}
.stat-label {{
    font-size: .7rem; color: {T["muted"]};
    text-transform: uppercase; letter-spacing: .08em; margin-top: 4px;
}}

.mae-card {{
    background: rgba(255,255,255,0.6);
    border: 2px solid rgba(30, 58, 98, 1);
    box-shadow: 0 5px 5px rgba(30, 30, 30, 0.5),
                0 0 0 1px rgb(30, 58, 98) inset;
    border-radius: 16px; padding: 1.4rem; text-align: center;
    box-shadow: 0 2px 8px rgba(0,0,0,0.06);
}}
.mae-value {{
    font-family: 'Space Mono', monospace; font-size: 2.6rem;
    font-weight: 700; line-height: 1;
}}
.mae-ok    {{ color: {T["green"]}; text-shadow: 0 0 20px {T["green"]}55; }}
.mae-alert {{ color: {T["red"]};   text-shadow: 0 0 20px {T["red"]}55; }}
.mae-label {{
    font-size: .7rem; color: {T["muted"]}; margin-top: 8px;
    letter-spacing: .1em; text-transform: uppercase;
}}

.alert-pill {{
    background: {T["red"]}0A; border: 1px solid {T["red"]}33;
    border-radius: 8px; padding: .6rem 1rem; margin-bottom: .5rem;
    font-size: .82rem; display: flex; justify-content: space-between; align-items: center;
}}
.alert-type {{ color: {T["red"]}; font-family: 'Space Mono', monospace;
               font-size: .68rem; font-weight: 700; }}
.alert-val  {{ color: {T["text"]}; font-size: .8rem; }}
.alert-time {{ color: {T["muted"]}; font-size: .68rem; font-family: 'Space Mono', monospace; }}

.normal-pill {{
    background: {T["green"]}0A; border: 1px solid {T["green"]}33;
    border-radius: 10px; padding: 1rem; text-align: center;
    color: {T["green"]}; font-size: .85rem;
}}

.fancy-divider {{ height: 1px; background: {T["divider"]}; margin: 1.5rem 0; }}

[data-testid="stElementToolbar"] svg {{
    fill: white !important; /* Utilise ton bleu accentué */
    color: white !important;
}}
</style>
""",
    unsafe_allow_html=True,
)


# Data fetchers
@st.cache_data(ttl=3)
def fetch_data(limit=200, since_id=0, anomaly_only=False):
    try:
        params = {"limit": limit, "since_id": since_id, "anomaly_only": str(anomaly_only).lower()}
        r = requests.get(f"{PI_URL}/data", params=params, headers=HEADERS, timeout=5)
        r.raise_for_status()
        payload = r.json()
        records = payload.get("data", [])
        if records:
            records.reverse()
        df = pd.DataFrame(records)
        if not df.empty and "datetime" in df.columns:
            df["datetime"] = pd.to_datetime(df["datetime"], format="mixed")
            df = df.sort_values("datetime").reset_index(drop=True)
        return df, None
    except Exception as e:
        return pd.DataFrame(), str(e)


@st.cache_data(ttl=5)
def fetch_stats():
    try:
        r = requests.get(f"{PI_URL}/stats", headers=HEADERS, timeout=5)
        r.raise_for_status()
        return r.json(), None
    except Exception as e:
        return {}, str(e)


@st.cache_data(ttl=3)
def fetch_status():
    try:
        r = requests.get(f"{PI_URL}/status", timeout=5)
        r.raise_for_status()
        return r.json(), None
    except Exception as e:
        return {}, str(e)


def measure_api_latency(n=5):
    latencies = []
    for _ in range(n):
        try:
            t0 = time.time()
            requests.get(f"{PI_URL}/status", timeout=5)
            latencies.append((time.time() - t0) * 1000)
            time.sleep(0.05)
        except Exception:
            pass
    return sum(latencies) / len(latencies) if latencies else None


# Plotly base layout
def base_layout(height=280):
    return dict(
        paper_bgcolor=T["plot_bg"],
        plot_bgcolor=T["plot_bg"],
        font=dict(family="DM Sans", color=T["chart_font"], size=11),
        margin=dict(l=0, r=10, t=30, b=0),
        hovermode="x unified",
        height=height,
        xaxis=dict(
            gridcolor=T["chart_grid"],
            showgrid=True,
            zeroline=False,
            tickfont=dict(size=10, color=T["chart_font"]),
        ),
        yaxis=dict(
            gridcolor=T["chart_grid"],
            showgrid=True,
            zeroline=False,
            tickfont=dict(size=10, color=T["chart_font"]),
        ),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=10, color=T["chart_font"])),
    )


def line_chart(df, y, title, color, unit="", threshold=None, threshold_label="", height=280):
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["datetime"],
            y=df[y].astype(float),
            mode="lines",
            line=dict(color=color, width=2),
            fill="tozeroy",
            fillcolor="rgba(0,0,0,0.3)",
            name=title,
            hovertemplate=f"<b>%{{y:.4f}} {unit}</b><br>%{{x|%H:%M:%S}}<extra></extra>",
        )
    )
    if threshold is not None:
        fig.add_hline(
            y=threshold,
            line_dash="dash",
            line_color=T["red"],
            line_width=2,
            opacity=0.85,
            annotation_text=threshold_label,
            annotation_font=dict(size=9, color=T["red"]),
        )
    fig.update_layout(
        **base_layout(height),
        title=dict(text=title, font=dict(size=12, color=T["chart_title"]), x=0),
    )
    fig.update_xaxes(tickformat="%H:%M")
    return fig


# Chargement
now_utc = datetime.now(timezone.utc)
now_str = now_utc.strftime("%Y-%m-%d  %H:%M:%S UTC")

df, err_data = fetch_data(limit=300)
stats, err_stats = fetch_stats()
status, err_status = fetch_status()
api_lat = measure_api_latency()

# Filtre 30 min pour les graphiques temps reel
if not df.empty:
    cutoff = (now_utc - timedelta(minutes=30)).replace(tzinfo=None)
    df_rt = df[df["datetime"] >= cutoff].copy()
    if df_rt.empty:
        df_rt = df.copy()
else:
    df_rt = pd.DataFrame()

# Statut systeme
model_ready = status.get("model_ready", False)
buffer_ok = status.get("buffer", "0/50") == "50/50"
api_ok = err_status is None
sys_ok = api_ok and model_ready
sys_label = (
    "SYSTEME OPERATIONNEL"
    if sys_ok
    else ("MODELE EN INITIALISATION" if api_ok else "SERVICE HORS LIGNE")
)
sys_color = T["green"] if sys_ok else (T["yellow"] if api_ok else T["red"])
dot_class = "banner-dot" if sys_ok else "banner-dot-alert"

# Anomalie recente ?
recent_anomaly = False
if not df_rt.empty:
    recent_anomaly = int(df_rt.iloc[-1].get("anomaly", 0)) == 1

anomaly_badge = (
    f'<span style="background:{T["red"]};color:white;'
    f"font-family:'Space Mono',monospace;font-size:.6rem;"
    f'padding:2px 8px;border-radius:4px;margin-left:10px">'
    f"ANOMALIE DETECTEE</span>"
    if recent_anomaly
    else ""
)

# Banner fixe
st.markdown(
    f"""
<div id="sentinel-banner">
  <div>
    <div class="banner-title">Sentinel Dashboard · Edge-AI{anomaly_badge}</div>
    <div class="banner-sub">Detection d'Anomalies Satellitaires · LSTM Autoencoder · TFLite</div>
  </div>
  <div style="flex:1"></div>
  <div style="text-align:right;flex-shrink:0">
    <div class="banner-status" style="color:{sys_color}">
      <span class="{dot_class}" style="background:{sys_color};box-shadow:0 0 10px {sys_color}"></span>
      {sys_label}
    </div>
    <div style="font-size:0.66rem;color:rgba(255,255,255,0.6);
                margin-top:3px;font-family:'Space Mono',monospace">{now_str}</div>
  </div>
</div>""",
    unsafe_allow_html=True,
)

# SECTION 01 — Etat modele & Stats globales
st.markdown(
    '<div class="section-label">01 — Etat du Modele & Statistiques Globales</div>',
    unsafe_allow_html=True,
)

col_mae, col_stats = st.columns([1, 3])

with col_mae:
    if not df_rt.empty:
        last = df_rt.iloc[-1]
        mae_cur = float(last.get("mae", 0))
        thr_cur = float(last.get("threshold", 0.05553))
        is_anom = int(last.get("anomaly", 0)) == 1
        mae_cls = "mae-alert" if is_anom else "mae-ok"
        bar_color = T["red"] if is_anom else T["green"]
        bar_w = min(mae_cur / thr_cur * 100, 100) if thr_cur > 0 else 0
        st.markdown(
            f"""
        <div class="mae-card">
          <div style="font-size:.62rem;letter-spacing:.15em;text-transform:uppercase;
                      color:{T["muted"]};margin-bottom:.8rem;font-family:'Space Mono',monospace">
            MAE Courante
          </div>
          <div class="mae-value {mae_cls}">{mae_cur:.5f}</div>
          <div style="margin-top:.8rem;background:{T["border"]};border-radius:4px;height:6px">
            <div style="width:{bar_w}%;height:6px;background:{bar_color};border-radius:4px"></div>
          </div>
          <div style="display:flex;justify-content:space-between;margin-top:4px;
                      font-size:.6rem;color:{T["muted"]};font-family:'Space Mono',monospace">
            <span>0</span>
            <span style="color:{T["red"]}">seuil {thr_cur:.4f}</span>
          </div>
          <div class="mae-label">{"ANOMALIE" if is_anom else "NORMAL"}</div>
        </div>""",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
        <div class="mae-card">
          <div class="mae-value" style="color:{T["muted"]}">—</div>
          <div class="mae-label">En attente de donnees</div>
        </div>""",
            unsafe_allow_html=True,
        )

with col_stats:
    total_inf = stats.get("total_inferences", 0)
    total_anom = stats.get("total_anomalies", 0)
    anom_rate = stats.get("anomaly_rate", 0)
    mae_avg = stats.get("mae_average", 0)
    mae_max = stats.get("mae_max", 0)
    threshold = stats.get("threshold", 0.05553)
    buf_str = status.get("buffer", "—")
    lat_str = f"{api_lat:.1f} ms" if api_lat else "—"

    stat_items = [
        (f"{total_inf:,}", "Inferences totales", False),
        (str(total_anom), "Anomalies detectees", total_anom > 0),
        (f"{anom_rate:.2f}%", "Taux d'anomalie", anom_rate > 5),
        (f"{mae_avg:.5f}", "MAE Moyenne", False),
        (f"{mae_max:.5f}", "MAE Maximum", mae_max > threshold),
        (lat_str, "Latence API (Pi)", False),
    ]

    cols6 = st.columns(6)
    for col, (val, label, is_alert) in zip(cols6, stat_items, strict=True):
        with col:
            val_color = T["red"] if is_alert else T["accent"]
            st.markdown(
                f"""
            <div class="stat-card">
              <div class="stat-value" style="color:{val_color}">{val}</div>
              <div class="stat-label">{label}</div>
            </div>""",
                unsafe_allow_html=True,
            )

    st.markdown(
        f"""
    <div style="background:{T["stats_bg"]};border:1px solid {T["border"]};border-radius:10px;
                padding:.7rem 1.2rem;margin-top:.5rem;display:flex;gap:2rem;flex-wrap:wrap;
                font-family:'Space Mono',monospace;font-size:.72rem;color:{T["muted"]}">
      <span>BUFFER : <b style="color:{T["text"]}">{buf_str}</b></span>
      <span>MODELE : <b style="color:{T["green"] if model_ready else T["red"]}">
        {"PRET" if model_ready else "INIT"}</b></span>
      <span>SEUIL : <b style="color:{T["red"]}">{threshold:.5f}</b></span>
      <span>API : <b style="color:{T["green"] if api_ok else T["red"]}">
        {"EN LIGNE" if api_ok else "HORS LIGNE"}</b></span>
      <span>DONNEES : <b style="color:{T["text"]}">{len(df)} entrees</b></span>
      <span>REFRESH : <b style="color:{T["text"]}">5s</b></span>
    </div>""",
        unsafe_allow_html=True,
    )

st.markdown('<div class="fancy-divider"></div>', unsafe_allow_html=True)

# SECTION 02 — Derniere inference (KPIs)
st.markdown(
    '<div class="section-label">02 — Derniere Inference (Valeurs Capteurs)</div>',
    unsafe_allow_html=True,
)

if not df_rt.empty:
    last = df_rt.iloc[-1]
    mae_val = float(last.get("mae", 0))
    thr_val = float(last.get("threshold", 0.05553))
    is_anom = int(last.get("anomaly", 0)) == 1
    ts_lbl = str(last.get("datetime", ""))[:19]

    kpis = [
        (
            f"{float(last.get('tension', 0)):.3f}",
            "V",
            "Tension",
            float(last.get("tension", 0)) > 5.3 or float(last.get("tension", 0)) < 3.6,
        ),
        (
            f"{float(last.get('temperature', 0)):.1f}",
            "C",
            "Temperature",
            float(last.get("temperature", 0)) > 80,
        ),
        (f"{float(last.get('gyro_x', 0)):.4f}", "deg/s", "Gyro X", False),
        (f"{float(last.get('gyro_y', 0)):.4f}", "deg/s", "Gyro Y", False),
        (f"{float(last.get('gyro_z', 0)):.4f}", "deg/s", "Gyro Z", False),
        (f"{mae_val:.5f}", "", "MAE Modele", is_anom),
    ]

    cols6 = st.columns(6)
    for col, (val, unit, label, alert) in zip(cols6, kpis, strict=True):
        with col:
            card_cls = "kpi-card-alert" if alert else "kpi-card"
            badge = '<div class="kpi-alert-badge">ANOMALIE</div>' if alert else ""
            st.markdown(
                f"""
            <div class="{card_cls}">
              <div class="kpi-value">{val}<span class="kpi-unit">{" " + unit if unit else ""}</span></div>
              <div class="kpi-label">{label}</div>{badge}
            </div>""",
                unsafe_allow_html=True,
            )

    st.markdown(
        f"""
    <div style="background:{T["stats_bg"]};border:1px solid {T["border"]};border-radius:10px;
                padding:.7rem 1.4rem;margin-top:.5rem;display:flex;gap:2rem;flex-wrap:wrap;
                font-family:'Space Mono',monospace;font-size:.72rem;color:{T["muted"]}">
      <span>TIMESTAMP : <b style="color:{T["text"]}">{ts_lbl}</b></span>
      <span>MAE : <b style="color:{T["red"] if is_anom else T["green"]}">{mae_val:.5f}</b></span>
      <span>SEUIL : <b style="color:{T["red"]}">{thr_val:.5f}</b></span>
      <span>STATUT : <b style="color:{T["red"] if is_anom else T["green"]}">
        {"ANOMALIE" if is_anom else "NORMAL"}</b></span>
      <span>ID : <b style="color:{T["text"]}">{int(last.get("id", 0))}</b></span>
    </div>""",
        unsafe_allow_html=True,
    )
else:
    st.info("En attente des premieres donnees d'inference...")

st.markdown('<div class="fancy-divider"></div>', unsafe_allow_html=True)

# SECTION 03 — Graphiques temps reel (30 min)
n_pts = len(df_rt)
st.markdown(
    f'<div class="section-label">03 — Telemetrie en Temps Reel — 30 dernieres minutes '
    f"({n_pts} inferences affichees)</div>",
    unsafe_allow_html=True,
)

if not df_rt.empty:
    df_anom = df_rt[df_rt["anomaly"] == 1]

    # MAE vs Seuil — pleine largeur
    fig_mae = go.Figure()
    fig_mae.add_trace(
        go.Scatter(
            x=df_rt["datetime"],
            y=df_rt["mae"].astype(float),
            mode="lines",
            line=dict(color=C_MAE, width=2),
            name="MAE reconstruction",
            fill="tozeroy",
            fillcolor="rgba(3,105,161,0.3)",
            hovertemplate="<b>MAE : %{y:.5f}</b><br>%{x|%H:%M:%S}<extra></extra>",
        )
    )
    if not df_anom.empty:
        fig_mae.add_trace(
            go.Scatter(
                x=df_anom["datetime"],
                y=df_anom["mae"].astype(float),
                mode="markers",
                marker=dict(color=T["red"], size=8, symbol="x-thin-open", line=dict(width=2)),
                name="Anomalie detectee",
                hovertemplate="<b>ANOMALIE : %{y:.5f}</b><br>%{x|%H:%M:%S}<extra></extra>",
            )
        )
    fig_mae.add_hline(
        y=float(df_rt["threshold"].iloc[0]),
        line_dash="dash",
        line_color=T["red"],
        line_width=2,
        opacity=0.9,
        annotation_text=f"Seuil : {float(df_rt['threshold'].iloc[0]):.5f}",
        annotation_font=dict(size=10, color=T["red"]),
    )
    fig_mae.update_layout(
        **base_layout(320),
        title=dict(
            text="MAE (Erreur de Reconstruction) vs Seuil — Indicateur Principal d'Anomalie",
            font=dict(size=12, color=T["chart_title"]),
            x=0,
        ),
    )
    fig_mae.update_xaxes(tickformat="%H:%M:%S")
    st.plotly_chart(fig_mae, width="stretch", config={"displayModeBar": False})

    # Tension | Temperature
    r1a, r1b = st.columns(2)
    with r1a:
        fig_t = line_chart(
            df_rt,
            "tension",
            "Tension (V)",
            C_MAIN,
            "V",
            threshold=5.3,
            threshold_label="Max : 5.3V",
        )
        if not df_anom.empty:
            fig_t.add_trace(
                go.Scatter(
                    x=df_anom["datetime"],
                    y=df_anom["tension"].astype(float),
                    mode="markers",
                    marker=dict(color=T["red"], size=7, symbol="x-thin-open", line=dict(width=2)),
                    name="Anomalie",
                    showlegend=False,
                    hovertemplate="<b>%{y:.3f} V</b><extra>Anomalie</extra>",
                )
            )
        st.plotly_chart(fig_t, width="stretch", config={"displayModeBar": False})
    with r1b:
        fig_tmp = line_chart(
            df_rt,
            "temperature",
            "Temperature (C)",
            C_MAIN,
            "C",
            threshold=80,
            threshold_label="Max : 80C",
        )
        if not df_anom.empty:
            fig_tmp.add_trace(
                go.Scatter(
                    x=df_anom["datetime"],
                    y=df_anom["temperature"].astype(float),
                    mode="markers",
                    marker=dict(color=T["red"], size=7, symbol="x-thin-open", line=dict(width=2)),
                    name="Anomalie",
                    showlegend=False,
                    hovertemplate="<b>%{y:.1f} C</b><extra>Anomalie</extra>",
                )
            )
        st.plotly_chart(fig_tmp, width="stretch", config={"displayModeBar": False})

    # Gyroscope 3 axes — pleine largeur
    fig_gyro = go.Figure()
    for col_name, col_color, label in [
        ("gyro_x", C_G1, "Gyro X"),
        ("gyro_y", C_G2, "Gyro Y"),
        ("gyro_z", C_G3, "Gyro Z"),
    ]:
        fig_gyro.add_trace(
            go.Scatter(
                x=df_rt["datetime"],
                y=df_rt[col_name].astype(float),
                mode="lines",
                name=label,
                line=dict(color=col_color, width=1.8),
                hovertemplate=f"<b>%{{y:.4f}} deg/s</b><extra>{label}</extra>",
            )
        )
    if not df_anom.empty:
        for _, row in df_anom.iterrows():
            fig_gyro.add_vline(
                x=row["datetime"], line_color=T["red"], line_width=1, line_dash="dot", opacity=0.5
            )
    fig_gyro.update_layout(
        **base_layout(280),
        title=dict(
            text="Gyroscope (deg/s) — 3 Axes | Lignes rouges = instants d'anomalie",
            font=dict(size=12, color=T["chart_title"]),
            x=0,
        ),
    )
    fig_gyro.update_xaxes(tickformat="%H:%M:%S")
    st.plotly_chart(fig_gyro, width="stretch", config={"displayModeBar": False})

else:
    st.info("Aucune donnee pour les 30 dernieres minutes.")

st.markdown('<div class="fancy-divider"></div>', unsafe_allow_html=True)

# SECTION 04 — Anomalies & Etat du service
st.markdown(
    '<div class="section-label">04 — Anomalies Recentes & Etat du Service</div>',
    unsafe_allow_html=True,
)

col_al, col_svc = st.columns([1.6, 1])

with col_al:
    st.markdown("**Dernieres anomalies detectees**")
    if not df.empty:
        df_anomalies = df[df["anomaly"] == 1].sort_values("datetime", ascending=False).head(10)
        if not df_anomalies.empty:
            for _, row in df_anomalies.iterrows():
                ts = str(row.get("datetime", ""))[:19]
                mae_v = float(row.get("mae", 0))
                thr_v = float(row.get("threshold", 0.05553))
                tens = float(row.get("tension", 0))
                temp = float(row.get("temperature", 0))
                ratio = mae_v / thr_v if thr_v > 0 else 0
                st.markdown(
                    f"""
                <div class="alert-pill">
                  <div>
                    <div class="alert-type">ANOMALIE · id {int(row.get("id", 0))}</div>
                    <div class="alert-val">
                      MAE = {mae_v:.5f} (x{ratio:.1f} le seuil)
                      &nbsp;|&nbsp; Tension {tens:.2f} V
                      &nbsp;|&nbsp; Temp {temp:.1f} C
                    </div>
                  </div>
                  <div class="alert-time">{ts}</div>
                </div>""",
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                """
            <div class="normal-pill">
              Aucune anomalie detectee — Telemetrie nominale
            </div>""",
                unsafe_allow_html=True,
            )
    else:
        st.info("Donnees non disponibles.")

with col_svc:
    st.markdown("**Etat du Service**")
    svcs = [
        ("API FastAPI (Pi :8002)", api_ok, f"Latence : {api_lat:.1f} ms" if api_lat else "Timeout"),
        (
            "Modele LSTM TFLite",
            model_ready,
            "Modele charge et operationnel" if model_ready else "Initialisation en cours",
        ),
        ("Buffer ESP32", buffer_ok, f"Buffer : {status.get('buffer', '—')} echantillons"),
        ("Base SQLite", not df.empty, f"{len(df)} inferences stockees" if not df.empty else "Vide"),
    ]
    for name, ok, detail in svcs:
        dot = T["green"] if ok else T["red"]
        st.markdown(
            f"""
        <div style="background: rgba(30, 58, 98, 0.7);
                    border: 2px solid rgba(30, 58, 98, 1);
                    box-shadow: 0 5px 5px rgba(30, 30, 30, 0.5),
                                0 0 0 1px rgb(30, 58, 98) inset;
                    border-radius:10px;padding:.8rem 1rem;margin-bottom:.5rem;
                    display:flex;align-items:center;gap:12px;
                    box-shadow:0 1px 4px rgba(0,0,0,0.06)">
          <div style="width:8px;height:8px;border-radius:50%;background:{dot};
                      box-shadow:0 0 8px {dot};flex-shrink:0"></div>
          <div>
            <div style="font-size:.82rem;font-weight:600;color:{T["text"]}">{name}</div>
            <div style="font-size:.7rem;color:white;margin-top:2px">{detail}</div>
          </div>
        </div>""",
            unsafe_allow_html=True,
        )

st.markdown('<div class="fancy-divider"></div>', unsafe_allow_html=True)

# SECTION 05 — Tableau donnees brutes
st.markdown(
    '<div class="section-label">05 — Donnees Brutes · 15 dernieres inferences</div>',
    unsafe_allow_html=True,
)

if not df.empty:
    show_cols = [
        c
        for c in [
            "id",
            "datetime",
            "tension",
            "temperature",
            "gyro_x",
            "gyro_y",
            "gyro_z",
            "mae",
            "threshold",
            "anomaly",
        ]
        if c in df.columns
    ]
    disp = df[show_cols].tail(15).sort_values("id", ascending=False).reset_index(drop=True)
    disp["datetime"] = disp["datetime"].astype(str).str[:19]
    if "anomaly" in disp.columns:
        disp["anomaly"] = disp["anomaly"].apply(lambda x: "ANOMALIE" if int(x) == 1 else "normal")
    st.dataframe(disp, width="stretch", hide_index=True)

# Footer
st.markdown(
    f"""
<div style="text-align:center;padding:2rem 0 .5rem;font-family:'Space Mono',monospace;
            font-size:.62rem;color:{T["footer_color"]};letter-spacing:.1em;text-transform:uppercase">
  SENTINEL DASHBOARD · EDGE-AI · ENSA TETUAN
  · LSTM AUTOENCODER · TFLITE · ACTUALISATION AUTO 5S
</div>""",
    unsafe_allow_html=True,
)

time.sleep(5)
st.rerun()

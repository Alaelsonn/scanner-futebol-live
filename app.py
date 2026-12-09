from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import time
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(
    page_title="Scanner Live — Futebol",
    page_icon="⚽",
    layout="wide",
)

# 65 ligas e torneios principais do mundo (slugs do endpoint de futebol da ESPN)
PRINCIPAIS_LIGAS = {
    # Brasil
    "bra.1": "Brasileirão Série A",
    "bra.2": "Brasileirão Série B",
    "bra.3": "Brasileirão Série C",
    "bra.4": "Brasileirão Série D",
    "bra.copa_do_brasil": "Copa do Brasil",
    "bra.paulista": "Campeonato Paulista",
    "bra.carioca": "Campeonato Carioca",
    "bra.mineiro": "Campeonato Mineiro",
    "bra.gaucho": "Campeonato Gaúcho",
    # América do Sul & América do Norte/Central
    "arg.1": "Liga Profesional (Argentina)",
    "arg.copa": "Copa Argentina",
    "col.1": "Primera A (Colômbia)",
    "chi.1": "Primera División (Chile)",
    "uru.1": "Primera División (Uruguai)",
    "per.1": "Liga 1 (Peru)",
    "ecu.1": "LigaPro (Equador)",
    "par.1": "Primera División (Paraguai)",
    "bol.1": "División Profesional (Bolívia)",
    "usa.1": "MLS (EUA)",
    "usa.open": "US Open Cup",
    "mex.1": "Liga MX (México)",
    "crc.1": "Primera División (Costa Rica)",
    "hon.1": "Liga Nacional (Honduras)",
    "gua.1": "Liga Nacional (Guatemala)",
    # Inglaterra & Reino Unido
    "eng.1": "Premier League",
    "eng.2": "Championship",
    "eng.3": "League One",
    "eng.4": "League Two",
    "eng.fa": "FA Cup",
    "eng.league_cup": "EFL Cup",
    "sco.1": "Scottish Premiership",
    "sco.2": "Scottish Championship",
    "sco.cup": "Scottish Cup",
    "wal.1": "Cymru Premier",
    "nir.1": "NIFL Premiership",
    # Principais da Europa
    "esp.1": "LaLiga",
    "esp.2": "LaLiga 2",
    "esp.copa_del_rey": "Copa del Rey",
    "ita.1": "Serie A (Itália)",
    "ita.2": "Serie B (Itália)",
    "ita.coppa_italia": "Coppa Italia",
    "ger.1": "Bundesliga",
    "ger.2": "2. Bundesliga",
    "ger.dfb_pokal": "DFB-Pokal",
    "fra.1": "Ligue 1",
    "fra.2": "Ligue 2",
    "fra.coupe_de_france": "Coupe de France",
    "por.1": "Liga Portugal",
    "por.2": "Liga Portugal 2",
    "ned.1": "Eredivisie",
    "ned.2": "Eerste Divisie",
    "bel.1": "Pro League (Bélgica)",
    "tur.1": "Süper Lig (Turquia)",
    "gre.1": "Super League (Grécia)",
    "sui.1": "Super League (Suíça)",
    "aut.1": "Bundesliga (Áustria)",
    "den.1": "Superliga (Dinamarca)",
    "nor.1": "Eliteserien (Noruega)",
    "swe.1": "Allsvenskan (Suécia)",
    "pol.1": "Ekstraklasa (Polônia)",
    "cze.1": "Chance Liga (Rep. Tcheca)",
    "rus.1": "Premier League (Rússia)",
    # Continentais & Seleções / Resto do Mundo
    "uefa.champions": "UEFA Champions League",
    "uefa.europa": "UEFA Europa League",
    "uefa.europa.conf": "UEFA Conference League",
    "conmebol.libertadores": "CONMEBOL Libertadores",
    "conmebol.sudamericana": "CONMEBOL Sudamericana",
    "concacaf.champions": "Concacaf Champions Cup",
    "caf.champions": "CAF Champions League",
    "afc.champions": "AFC Champions League",
    "fifa.world": "Copa do Mundo",
    "fifa.worldq.uefa": "Eliminatórias Europa",
    "fifa.worldq.conmebol": "Eliminatórias Sul-Americanas",
    "uefa.nations": "UEFA Nations League",
    "ksa.1": "Saudi Pro League (Arábia Saudita)",
    "jpn.1": "J1 League (Japão)",
    "kor.1": "K League 1 (Coreia do Sul)",
    "aus.1": "A-League Men (Austrália)",
}

HISTORY_FILE = "live_minute_history.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


def carregar_historico() -> dict:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def salvar_historico(historico: dict) -> None:
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(historico, f, ensure_ascii=False)
    except Exception:
        pass


def extrair_minuto_numerico(display_clock: str, period: int) -> int:
    if not display_clock:
        return 1
    numeros = [int(x) for x in re.findall(r"\d+", str(display_clock))]
    if not numeros:
        return 1
    base = numeros[0]
    acrescimo = numeros[1] if len(numeros) > 1 else 0
    if period == 1 and base >= 45:
        return 45 + min(acrescimo, 5)
    if period >= 2 and base >= 90:
        return 90 + min(acrescimo, 8)
    return max(1, base)


def parse_float(valor) -> float:
    if valor is None:
        return 0.0
    texto = str(valor).replace("%", "").strip()
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _buscar_uma_liga(slug: str, nome_liga: str) -> list[dict]:
    jogos_liga = []
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=6)
        if resp.status_code != 200:
            return []
        data = resp.json()
    except Exception:
        return []

    for event in data.get("events", []):
        status_obj = event.get("status", {})
        state = status_obj.get("type", {}).get("state")
        if state != "in":
            continue

        comp = event.get("competitions", [{}])[0]
        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
        away = next((c for c in competitors if c.get("homeAway") == "away"), None)
        if not home or not away:
            continue

        display_clock = status_obj.get("displayClock", "1'")
        period = int(status_obj.get("period", 1) or 1)
        minuto_int = extrair_minuto_numerico(display_clock, period)

        jogos_liga.append(
            {
                "event_id": str(event["id"]),
                "liga_slug": slug,
                "liga_nome": nome_liga,
                "casa": home["team"]["displayName"],
                "visitante": away["team"]["displayName"],
                "placar_casa": int(home.get("score", 0) or 0),
                "placar_fora": int(away.get("score", 0) or 0),
                "display_clock": display_clock,
                "minuto_int": minuto_int,
            }
        )
    return jogos_liga


@st.cache_data(ttl=45, show_spinner=False)
def buscar_jogos_ao_vivo() -> list[dict]:
    jogos_ativos = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        futuros = [
            pool.submit(_buscar_uma_liga, slug, nome_liga)
            for slug, nome_liga in PRINCIPAIS_LIGAS.items()
        ]
        for futuro in as_completed(futuros):
            try:
                jogos_ativos.extend(futuro.result())
            except Exception:
                continue
    return jogos_ativos


@st.cache_data(ttl=45, show_spinner=False)
def buscar_estatisticas_partida(liga_slug: str, event_id: str) -> dict:
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{liga_slug}/summary?event={event_id}"
    resp = requests.get(url, headers=HEADERS, timeout=6)
    resp.raise_for_status()
    summary = resp.json()

    teams_box = summary.get("boxscore", {}).get("teams", [])
    resultado = {"home": {}, "away": {}}

    for item in teams_box:
        lado = item.get("homeAway")
        if lado not in ("home", "away"):
            continue
        stats_map = {}
        for stat in item.get("statistics", []):
            stats_map[stat.get("name")] = parse_float(stat.get("displayValue"))
        resultado[lado] = stats_map

    return resultado


def calcular_volume_acoes(stats: dict) -> float:
    chutes_gol = stats.get("shotsOnTarget", 0.0)
    chutes_totais = stats.get("totalShots", 0.0)
    escanteios = stats.get("wonCorners", 0.0)
    faltas_sofridas = stats.get("foulsCommitted", 0.0)
    return (chutes_gol * 3.0) + (chutes_totais * 1.5) + (escanteios * 2.0) + (faltas_sofridas * 0.3)


def atualizar_registro_minuto(historico: dict, jogo: dict, stats: dict) -> dict:
    eid = jogo["event_id"]
    minuto = str(jogo["minuto_int"])

    home_s = stats.get("home", {})
    away_s = stats.get("away", {})

    chutes_salvos_casa = away_s.get("saves", 0.0)
    chutes_salvos_fora = home_s.get("saves", 0.0)

    vol_casa = calcular_volume_acoes(home_s)
    vol_fora = calcular_volume_acoes(away_s)

    if eid not in historico:
        historico[eid] = {
            "meta": {
                "casa": jogo["casa"],
                "visitante": jogo["visitante"],
                "liga": jogo["liga_nome"],
            },
            "last_snapshot": {
                "vol_casa": vol_casa,
                "vol_fora": vol_fora,
                "salvos_casa": chutes_salvos_casa,
                "salvos_fora": chutes_salvos_fora,
            },
            "minutos": {},
        }

    reg = historico[eid]
    prev = reg["last_snapshot"]

    delta_vol_casa = max(0.0, vol_casa - prev.get("vol_casa", vol_casa))
    delta_vol_fora = max(0.0, vol_fora - prev.get("vol_fora", vol_fora))

    teve_salvo_casa = (chutes_salvos_casa - prev.get("salvos_casa", chutes_salvos_casa)) >= 1.0
    teve_salvo_fora = (chutes_salvos_fora - prev.get("salvos_fora", chutes_salvos_fora)) >= 1.0

    minuto_existente = reg["minutos"].get(
        minuto,
        {"vol_casa": 0.0, "vol_fora": 0.0, "amarelo_casa": False, "amarelo_fora": False},
    )

    nova_vol_casa = minuto_existente["vol_casa"] + delta_vol_casa
    nova_vol_fora = minuto_existente["vol_fora"] + delta_vol_fora

    amarelo_c = minuto_existente["amarelo_casa"] or teve_salvo_casa
    amarelo_f = minuto_existente["amarelo_fora"] or teve_salvo_fora

    if amarelo_c and nova_vol_casa < 3.0:
        nova_vol_casa = 3.0
    if amarelo_f and nova_vol_fora < 3.0:
        nova_vol_fora = 3.0

    reg["minutos"][minuto] = {
        "vol_casa": round(nova_vol_casa, 2),
        "vol_fora": round(nova_vol_fora, 2),
        "amarelo_casa": amarelo_c,
        "amarelo_fora": amarelo_f,
    }

    reg["last_snapshot"] = {
        "vol_casa": vol_casa,
        "vol_fora": vol_fora,
        "salvos_casa": chutes_salvos_casa,
        "salvos_fora": chutes_salvos_fora,
    }
    return reg


def criar_grafico_espelhado(reg_jogo: dict, minuto_atual: int, nome_casa: str, nome_fora: str) -> go.Figure:
    max_minuto = max(minuto_atual, 1)
    eixo_x = list(range(1, max_minuto + 1))

    y_casa = []
    cores_casa = []
    y_fora = []
    cores_fora = []

    minutos_dict = reg_jogo.get("minutos", {})

    for m in eixo_x:
        dado = minutos_dict.get(str(m), {})
        vc = dado.get("vol_casa", 0.0)
        vf = dado.get("vol_fora", 0.0)
        ac = dado.get("amarelo_casa", False)
        af = dado.get("amarelo_fora", False)

        y_casa.append(vc if vc > 0 else 0.35)
        cores_casa.append("#FFD600" if ac else "#2ECC71")

        y_fora.append(-(vf if vf > 0 else 0.35))
        cores_fora.append("#FFD600" if af else "#3498DB")

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            x=eixo_x,
            y=y_casa,
            name=f"{nome_casa} (Casa)",
            marker_color=cores_casa,
            hovertemplate="Min %{x}'<br>Casa: %{y:.1f}<extra></extra>",
        )
    )

    fig.add_trace(
        go.Bar(
            x=eixo_x,
            y=y_fora,
            name=f"{nome_fora} (Visitante)",
            marker_color=cores_fora,
            customdata=[abs(v) for v in y_fora],
            hovertemplate="Min %{x}'<br>Visitante: %{customdata:.1f}<extra></extra>",
        )
    )

    fig.add_hline(y=0, line_width=1.2, line_color="#888888")

    fig.update_layout(
        barmode="overlay",
        bargap=0.18,
        height=340,
        margin=dict(l=10, r=10, t=35, b=25),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(255,255,255,0.03)",
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        xaxis=dict(
            title="Minuto da Partida",
            tickmode="linear",
            dtick=5,
            range=[0.5, max(45, max_minuto + 1)],
            showgrid=True,
            gridcolor="rgba(128,128,128,0.15)",
        ),
        yaxis=dict(
            title="Visitante ⬇ | ⬆ Casa",
            showticklabels=False,
            zeroline=True,
            showgrid=False,
        ),
    )
    return fig


st.title("⚽ Scanner de Futebol ao Vivo")

col_top1, col_top2 = st.columns([2, 1])
with col_top1:
    st.caption(
        f"Atualização automática a cada 60s • {len(PRINCIPAIS_LIGAS)} ligas monitoradas • "
        f"Última leitura: **{datetime.now().strftime('%H:%M:%S')}** • "
        "🟨 Barra amarela = Chute no gol salvo naquele minuto"
    )
with col_top2:
    auto_refresh = st.toggle("Atualizar a cada 1 min", value=True)

jogos = buscar_jogos_ao_vivo()

if not jogos:
    st.info(f"Nenhum jogo ao vivo nas {len(PRINCIPAIS_LIGAS)} ligas monitoradas neste momento.")
else:
    historico = carregar_historico()

    stats_por_jogo = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futuros_stats = {
            pool.submit(buscar_estatisticas_partida, j["liga_slug"], j["event_id"]): j
            for j in jogos
        }
        for futuro in as_completed(futuros_stats):
            j = futuros_stats[futuro]
            try:
                stats_por_jogo[j["event_id"]] = futuro.result()
            except Exception:
                stats_por_jogo[j["event_id"]] = {"home": {}, "away": {}}

    for j in jogos:
        atualizar_registro_minuto(historico, j, stats_por_jogo.get(j["event_id"], {"home": {}, "away": {}}))

    salvar_historico(historico)

    linhas_tabela = []
    for j in jogos:
        st_j = stats_por_jogo.get(j["event_id"], {"home": {}, "away": {}})
        h, a = st_j["home"], st_j["away"]
        linhas_tabela.append(
            {
                "Liga": j["liga_nome"],
                "Min": j["display_clock"],
                "Partida": f"{j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['visitante']}",
                "Chutes Gol": f"{int(h.get('shotsOnTarget', 0))} - {int(a.get('shotsOnTarget', 0))}",
                "Finalizações": f"{int(h.get('totalShots', 0))} - {int(a.get('totalShots', 0))}",
                "Defesas Goleiro": f"{int(h.get('saves', 0))} - {int(a.get('saves', 0))}",
                "Escanteios": f"{int(h.get('wonCorners', 0))} - {int(a.get('wonCorners', 0))}",
            }
        )

    st.subheader(f"Jogos ao Vivo ({len(jogos)} encontrados em {len(PRINCIPAIS_LIGAS)} ligas)")
    st.dataframe(pd.DataFrame(linhas_tabela), use_container_width=True, hide_index=True)

    opcoes = {
        f"[{j['display_clock']}] {j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['visitante']} ({j['liga_nome']})": j
        for j in jogos
    }
    escolha = st.selectbox("Selecione o jogo para acompanhar o gráfico minuto a minuto:", list(opcoes.keys()))
    jogo_sel = opcoes[escolha]
    eid_sel = jogo_sel["event_id"]

    st.markdown(
        f"### {jogo_sel['casa']} **{jogo_sel['placar_casa']} - {jogo_sel['placar_fora']}** {jogo_sel['visitante']} "
        f"(`{jogo_sel['display_clock']}`)"
    )

    reg_atual = historico.get(eid_sel, {"minutos": {}})
    fig = criar_grafico_espelhado(
        reg_atual,
        jogo_sel["minuto_int"],
        jogo_sel["casa"],
        jogo_sel["visitante"],
    )
    st.plotly_chart(fig, use_container_width=True)

    st_sel = stats_por_jogo.get(eid_sel, {"home": {}, "away": {}})
    h_sel, a_sel = st_sel["home"], st_sel["away"]

    metricas_detalhe = pd.DataFrame(
        [
            {"Casa": int(h_sel.get("shotsOnTarget", 0)), "Estatística": "Chutes no Gol", "Visitante": int(a_sel.get("shotsOnTarget", 0))},
            {"Casa": int(h_sel.get("totalShots", 0)), "Estatística": "Finalizações Totais", "Visitante": int(a_sel.get("totalShots", 0))},
            {"Casa": int(h_sel.get("saves", 0)), "Estatística": "Defesas do Goleiro", "Visitante": int(a_sel.get("saves", 0))},
            {"Casa": int(h_sel.get("wonCorners", 0)), "Estatística": "Escanteios", "Visitante": int(a_sel.get("wonCorners", 0))},
            {"Casa": f"{int(h_sel.get('possessionPct', 0))}%", "Estatística": "Posse de Bola", "Visitante": f"{int(a_sel.get('possessionPct', 0))}%"},
            {"Casa": int(h_sel.get("foulsCommitted", 0)), "Estatística": "Faltas", "Visitante": int(a_sel.get("foulsCommitted", 0))},
        ]
    )
    st.dataframe(metricas_detalhe, use_container_width=True, hide_index=True)

if auto_refresh:
    time.sleep(60)
    st.rerun()

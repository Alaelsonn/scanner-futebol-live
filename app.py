from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import time

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(
    page_title="Scanner Live — Futebol",
    page_icon="⚽",
    layout="wide",
)

PRINCIPAIS_LIGAS = {
    "bra.1": "Brasileirão Série A",
    "bra.2": "Brasileirão Série B",
    "bra.3": "Brasileirão Série C",
    "bra.4": "Brasileirão Série D",
    "bra.copa_do_brasil": "Copa do Brasil",
    "bra.paulista": "Campeonato Paulista",
    "bra.carioca": "Campeonato Carioca",
    "bra.mineiro": "Campeonato Mineiro",
    "bra.gaucho": "Campeonato Gaúcho",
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


def extrair_minuto_numerico(display_clock: str, period: int = 1) -> int:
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
        if status_obj.get("type", {}).get("state") != "in":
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
                "home_id": str(home.get("team", {}).get("id", "")),
                "away_id": str(away.get("team", {}).get("id", "")),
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


def _peso_lance(texto: str, tipo_texto: str) -> float:
    desc = f"{tipo_texto} {texto}".lower()
    if any(k in desc for k in ["goal", "gol", "penalty goal", "own goal", "gol contra"]):
        return 6.0
    if any(k in desc for k in ["shot on target", "saved", "chute no gol", "defesa", "woodwork", "trave"]):
        return 3.5
    if any(k in desc for k in ["corner", "escanteio"]):
        return 2.0
    if any(k in desc for k in ["shot", "attempt", "finalização", "chute"]):
        return 1.5
    if any(k in desc for k in ["foul", "falta", "card", "cartão", "offside", "impedimento"]):
        return 0.4
    return 0.0


def _extrair_de_lances(summary: dict, home_id: str, away_id: str) -> tuple[dict, dict]:
    por_minuto = {"home": {}, "away": {}}
    contagens = {
        "home": {"shots": 0, "on_target": 0, "inside_box": 0, "blocked": 0, "saves": 0, "corners": 0},
        "away": {"shots": 0, "on_target": 0, "inside_box": 0, "blocked": 0, "saves": 0, "corners": 0},
    }

    lances = summary.get("plays") or summary.get("keyEvents") or []
    if not isinstance(lances, list):
        return por_minuto, contagens

    for lance in lances:
        if not isinstance(lance, dict):
            continue
        clock = (lance.get("clock") or {}).get("displayValue") or lance.get("displayClock") or ""
        period = int((lance.get("period") or {}).get("number") or 1)
        minuto = extrair_minuto_numerico(clock, period)

        team_id = str((lance.get("team") or {}).get("id") or "")
        lado = "home" if home_id and team_id == home_id else ("away" if away_id and team_id == away_id else None)
        if not lado:
            continue

        texto = str(lance.get("text") or "")
        tipo_texto = str((lance.get("type") or {}).get("text") or "")
        desc = f"{tipo_texto} {texto}".lower()

        peso = _peso_lance(texto, tipo_texto)
        if peso > 0:
            key_m = str(minuto)
            por_minuto[lado][key_m] = round(por_minuto[lado].get(key_m, 0.0) + peso, 2)

        if any(k in desc for k in ["shot", "attempt", "goal", "gol"]):
            contagens[lado]["shots"] += 1
        if any(k in desc for k in ["shot on target", "on goal", "goal", "gol"]):
            contagens[lado]["on_target"] += 1
        if any(k in desc for k in ["inside the box", "six-yard", "penalty area", "grande área", "pequena área"]):
            contagens[lado]["inside_box"] += 1
        if any(k in desc for k in ["blocked", "bloqueado"]):
            contagens[lado]["blocked"] += 1
        if any(k in desc for k in ["saved", "save", "defesa", "defendido"]):
            contagens[lado]["saves"] += 1
        if any(k in desc for k in ["corner", "escanteio"]):
            contagens[lado]["corners"] += 1

    return por_minuto, contagens


def _pegar_estatistica(stats_map: dict, chaves: list[str], padrao: int = 0) -> int:
    for chave in chaves:
        if chave in stats_map and stats_map[chave] is not None:
            return int(round(parse_float(stats_map[chave])))
    return padrao


def _montar_resumo_estatisticas(stats_map: dict, fallback_lances: dict) -> dict:
    finalizacoes = _pegar_estatistica(
        stats_map,
        ["totalShots", "shotsTotal", "fieldGoalsAttempted"],
        fallback_lances.get("shots", 0),
    )
    chutes_gol = _pegar_estatistica(
        stats_map,
        ["shotsOnTarget", "shotsOnGoal"],
        fallback_lances.get("on_target", 0),
    )
    chutes_area = _pegar_estatistica(
        stats_map,
        ["shotsInsideBox", "shotsInsidePenaltyArea"],
        fallback_lances.get("inside_box", 0),
    )
    chutes_bloqueados = _pegar_estatistica(
        stats_map,
        ["blockedShots", "shotsBlocked"],
        fallback_lances.get("blocked", 0),
    )
    chutes_salvos = _pegar_estatistica(
        stats_map,
        ["saves", "goalieSaves", "keeperSaves"],
        fallback_lances.get("saves", 0),
    )
    escanteios = _pegar_estatistica(
        stats_map,
        ["wonCorners", "corners"],
        fallback_lances.get("corners", 0),
    )
    ataques_perigosos = _pegar_estatistica(
        stats_map,
        ["dangerousAttacks", "attacks"],
        chutes_area * 2 + escanteios * 2 + chutes_gol,
    )

    return {
        "ataques_perigosos": ataques_perigosos,
        "finalizacoes": finalizacoes,
        "chutes_gol": chutes_gol,
        "chutes_area": chutes_area,
        "chutes_bloqueados": chutes_bloqueados,
        "chutes_salvos": chutes_salvos,
    }


@st.cache_data(ttl=45, show_spinner=False)
def buscar_estatisticas_partida(liga_slug: str, event_id: str, home_id: str = "", away_id: str = "") -> dict:
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{liga_slug}/summary?event={event_id}"
    resp = requests.get(url, headers=HEADERS, timeout=6)
    resp.raise_for_status()
    summary = resp.json()

    teams_box = summary.get("boxscore", {}).get("teams", [])
    raw_stats = {"home": {}, "away": {}}

    for item in teams_box:
        lado = item.get("homeAway")
        if lado not in ("home", "away"):
            continue
        stats_map = {}
        for stat in item.get("statistics", []):
            stats_map[stat.get("name")] = parse_float(stat.get("displayValue"))
        raw_stats[lado] = stats_map

    plays_min, contagens_lances = _extrair_de_lances(summary, home_id, away_id)

    return {
        "home": raw_stats["home"],
        "away": raw_stats["away"],
        "plays_minuto": plays_min,
        "resumo": {
            "home": _montar_resumo_estatisticas(raw_stats["home"], contagens_lances["home"]),
            "away": _montar_resumo_estatisticas(raw_stats["away"], contagens_lances["away"]),
        },
    }


def calcular_volume_acoes(stats: dict) -> float:
    chutes_gol = stats.get("shotsOnTarget", 0.0)
    chutes_totais = stats.get("totalShots", 0.0)
    escanteios = stats.get("wonCorners", 0.0)
    faltas_sofridas = stats.get("foulsCommitted", 0.0)
    return (chutes_gol * 3.0) + (chutes_totais * 1.5) + (escanteios * 2.0) + (faltas_sofridas * 0.3)


def calcular_pressao_recente(reg_jogo: dict, minuto_atual: int, janela: int = 8) -> float:
    minutos_dict = reg_jogo.get("minutos", {})
    inicio = max(1, minuto_atual - janela + 1)
    total = 0.0
    for m in range(inicio, minuto_atual + 1):
        dado = minutos_dict.get(str(m), {})
        total += float(dado.get("vol_casa", 0.0)) + float(dado.get("vol_fora", 0.0))
    return round(total, 1)


def atualizar_registro_minuto(historico: dict, jogo: dict, stats: dict) -> dict:
    eid = jogo["event_id"]
    minuto = str(jogo["minuto_int"])

    home_s = stats.get("home", {})
    away_s = stats.get("away", {})
    plays_min = stats.get("plays_minuto", {"home": {}, "away": {}})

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

    if delta_vol_casa == 0.0 and plays_min.get("home"):
        delta_vol_casa = float(plays_min["home"].get(minuto, 0.0))
    if delta_vol_fora == 0.0 and plays_min.get("away"):
        delta_vol_fora = float(plays_min["away"].get(minuto, 0.0))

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
        vc = float(dado.get("vol_casa", 0.0))
        vf = float(dado.get("vol_fora", 0.0))
        ac = bool(dado.get("amarelo_casa", False))
        af = bool(dado.get("amarelo_fora", False))

        y_casa.append(vc if vc > 0 else 0.0)
        cores_casa.append("#FFD600" if ac else "#2ECC71")

        y_fora.append(-vf if vf > 0 else 0.0)
        cores_fora.append("#FFD600" if af else "#3498DB")

    maior_pico = max([abs(v) for v in (y_casa + y_fora)] + [8.0])
    limite_y = maior_pico * 1.15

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
        bargap=0.22,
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
            range=[-limite_y, limite_y],
            showticklabels=False,
            zeroline=True,
            showgrid=False,
        ),
    )
    return fig


def renderizar_estatisticas_abaixo(res_home: dict, res_away: dict, nome_casa: str, nome_fora: str) -> None:
    itens = [
        ("ataques_perigosos", "Ataques perigosos"),
        ("finalizacoes", "Total de finalizações"),
        ("chutes_gol", "Total de chutes no gol"),
        ("chutes_area", "Total de chutes dentro da área"),
        ("chutes_bloqueados", "Total de chutes bloqueados"),
        ("chutes_salvos", "Total de chutes salvo"),
    ]

    linhas_html = []
    for chave, rotulo in itens:
        vh = res_home.get(chave, 0)
        va = res_away.get(chave, 0)

        try:
            num_h = float(vh)
            num_a = float(va)
        except (TypeError, ValueError):
            num_h, num_a = 0.0, 0.0

        total = num_h + num_a
        pct_h = (num_h / total * 100.0) if total > 0 else 0.0
        pct_a = (num_a / total * 100.0) if total > 0 else 0.0

        destaque_h = "background: rgba(46, 204, 113, 0.28); font-weight: 700;" if num_h > num_a else ""
        destaque_a = "background: rgba(52, 152, 219, 0.28); font-weight: 700;" if num_a > num_h else ""

        linha = f"""
        <div style="
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 8px 10px;
            margin-bottom: 6px;
            border-radius: 6px;
            background: rgba(128, 128, 128, 0.08);
            font-size: 14px;
            gap: 8px;
        ">
            <div style="
                min-width: 34px;
                padding: 2px 7px;
                border-radius: 4px;
                text-align: center;
                {destaque_h}
            ">{vh}</div>
            <div style="
                flex: 1;
                text-align: center;
                position: relative;
                padding: 4px 6px;
                overflow: hidden;
                border-radius: 4px;
            ">
                <div style="
                    position: absolute;
                    left: 0;
                    top: 0;
                    bottom: 0;
                    width: {pct_h:.1f}%;
                    background: rgba(46, 204, 113, 0.16);
                "></div>
                <div style="
                    position: absolute;
                    right: 0;
                    top: 0;
                    bottom: 0;
                    width: {pct_a:.1f}%;
                    background: rgba(52, 152, 219, 0.16);
                "></div>
                <span style="position: relative; z-index: 1;">{rotulo}</span>
            </div>
            <div style="
                min-width: 34px;
                padding: 2px 7px;
                border-radius: 4px;
                text-align: center;
                {destaque_a}
            ">{va}</div>
        </div>
        """
        linhas_html.append(linha)

    cabecalho = f"""
    <div style="
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 4px 10px 8px 10px;
        font-size: 13px;
        font-weight: 700;
        opacity: 0.85;
    ">
        <span>{nome_casa}</span>
        <span>Estatísticas</span>
        <span>{nome_fora}</span>
    </div>
    """

    st.markdown(cabecalho + "".join(linhas_html), unsafe_allow_html=True)


st.title("⚽ Scanner Live")

col1, col2, col3 = st.columns([1.2, 1.3, 1.5])
with col1:
    auto_refresh = st.toggle("Auto 1 min", value=True)
with col2:
    apenas_pressao_alta = st.toggle("Pressão alta", value=False)
with col3:
    min_pressao = st.slider("Limite pressão", min_value=1.0, max_value=30.0, value=6.0, step=0.5)

jogos = buscar_jogos_ao_vivo()

if not jogos:
    st.info("Sem jogos ao vivo no momento.")
else:
    historico = carregar_historico()

    stats_por_jogo = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futuros_stats = {
            pool.submit(
                buscar_estatisticas_partida,
                j["liga_slug"],
                j["event_id"],
                j.get("home_id", ""),
                j.get("away_id", ""),
            ): j
            for j in jogos
        }
        for futuro in as_completed(futuros_stats):
            j = futuros_stats[futuro]
            try:
                stats_por_jogo[j["event_id"]] = futuro.result()
            except Exception:
                stats_por_jogo[j["event_id"]] = {
                    "home": {},
                    "away": {},
                    "plays_minuto": {"home": {}, "away": {}},
                    "resumo": {"home": {}, "away": {}},
                }

    for j in jogos:
        atualizar_registro_minuto(historico, j, stats_por_jogo.get(j["event_id"], {}))
        j["pressao"] = calcular_pressao_recente(historico.get(j["event_id"], {}), j["minuto_int"])

    salvar_historico(historico)

    if apenas_pressao_alta:
        jogos_filtrados = [j for j in jogos if j["pressao"] >= min_pressao]
    else:
        jogos_filtrados = jogos

    jogos_filtrados = sorted(jogos_filtrados, key=lambda x: x["pressao"], reverse=True)

    if not jogos_filtrados:
        st.info("Nenhum jogo acima do limite de pressão.")
    else:
        linhas_tabela = []
        for j in jogos_filtrados:
            st_j = stats_por_jogo.get(j["event_id"], {})
            res_h = st_j.get("resumo", {}).get("home", {})
            res_a = st_j.get("resumo", {}).get("away", {})
            linhas_tabela.append(
                {
                    "Pressão": j["pressao"],
                    "Min": j["display_clock"],
                    "Partida": f"{j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['visitante']}",
                    "Liga": j["liga_nome"],
                    "Chutes Gol": f"{res_h.get('chutes_gol', 0)} - {res_a.get('chutes_gol', 0)}",
                    "Finalizações": f"{res_h.get('finalizacoes', 0)} - {res_a.get('finalizacoes', 0)}",
                }
            )

        st.dataframe(pd.DataFrame(linhas_tabela), use_container_width=True, hide_index=True)

        opcoes = {
            f"[{j['pressao']}] [{j['display_clock']}] {j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['visitante']}": j
            for j in jogos_filtrados
        }
        escolha = st.selectbox("Jogo", list(opcoes.keys()), label_visibility="collapsed")
        jogo_sel = opcoes[escolha]
        eid_sel = jogo_sel["event_id"]

        reg_atual = historico.get(eid_sel, {"minutos": {}})
        fig = criar_grafico_espelhado(
            reg_atual,
            jogo_sel["minuto_int"],
            jogo_sel["casa"],
            jogo_sel["visitante"],
        )
        st.plotly_chart(fig, use_container_width=True)

        res_sel = stats_por_jogo.get(eid_sel, {}).get("resumo", {})
        renderizar_estatisticas_abaixo(
            res_sel.get("home", {}),
            res_sel.get("away", {}),
            jogo_sel["casa"],
            jogo_sel["visitante"],
        )

if auto_refresh:
    time.sleep(60)
    st.rerun()

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import time

import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components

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


def _fmt_odd(val) -> str:
    if val is None:
        return "—"
    try:
        num = float(val)
        return f"{num:.2f}" if num > 0 else "—"
    except (TypeError, ValueError):
        return "—"


def _extrair_odds_de_item(odd_obj: dict) -> dict:
    if not isinstance(odd_obj, dict):
        return {"casa": "—", "empate": "—", "fora": "—", "over25": "—"}

    casa_odd = None
    empate_odd = None
    fora_odd = None
    over25_odd = None

    # Formato comum em moneyline / homeAwayOdds
    ml = odd_obj.get("moneyline") or {}
    if isinstance(ml, dict):
        casa_odd = (ml.get("home") or {}).get("close", {}).get("odds") or (ml.get("home") or {}).get("odds")
        fora_odd = (ml.get("away") or {}).get("close", {}).get("odds") or (ml.get("away") or {}).get("odds")
        empate_odd = (ml.get("draw") or {}).get("close", {}).get("odds") or (ml.get("draw") or {}).get("odds")

    hao = odd_obj.get("homeAwayOdds") or {}
    if isinstance(hao, dict):
        if casa_odd is None:
            casa_odd = (hao.get("home") or {}).get("value") or (hao.get("home") or {}).get("odds")
        if fora_odd is None:
            fora_odd = (hao.get("away") or {}).get("value") or (hao.get("away") or {}).get("odds")

    if empate_odd is None:
        empate_odd = (odd_obj.get("drawOdds") or {}).get("value") or (odd_obj.get("drawOdds") or {}).get("odds") or odd_obj.get("draw")

    if casa_odd is None:
        casa_odd = (odd_obj.get("homeTeamOdds") or {}).get("moneyLine") or odd_obj.get("homeOdds")
    if fora_odd is None:
        fora_odd = (odd_obj.get("awayTeamOdds") or {}).get("moneyLine") or odd_obj.get("awayOdds")

    # Over 2.5
    total_val = odd_obj.get("total")
    over_val = (odd_obj.get("overOdds") if isinstance(odd_obj.get("overOdds"), (int, float, str)) else None) or (
        (odd_obj.get("overOdds") or {}).get("value") if isinstance(odd_obj.get("overOdds"), dict) else None
    ) or (
        (odd_obj.get("totalOdds") or {}).get("over", {}).get("value")
        if isinstance(odd_obj.get("totalOdds"), dict)
        else None
    )
    if over_val is not None and (total_val is None or abs(parse_float(total_val) - 2.5) < 0.05):
        over25_odd = over_val
    elif over_val is not None:
        over25_odd = over_val

    return {
        "casa": _fmt_odd(casa_odd),
        "empate": _fmt_odd(empate_odd),
        "fora": _fmt_odd(fora_odd),
        "over25": _fmt_odd(over25_odd),
    }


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

        odds_lista = comp.get("odds") or []
        odds_parsed = _extrair_odds_de_item(odds_lista[0] if odds_lista else {})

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
                "odds": odds_parsed,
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


def _classificar_lance(texto: str, tipo_texto: str) -> tuple[float, bool, bool]:
    """Retorna (peso_variavel, eh_gol, eh_lance_chave)."""
    desc = f"{tipo_texto} {texto}".lower()
    if any(k in desc for k in ["goal", "gol", "penalty goal", "own goal", "gol contra"]):
        return 6.5, True, True
    if any(k in desc for k in ["shot on target", "on goal", "chute no gol", "woodwork", "trave"]):
        return 4.2, False, True
    if any(k in desc for k in ["saved", "save", "defesa", "defendido"]):
        return 3.6, False, True
    if any(k in desc for k in ["corner", "escanteio"]):
        return 2.4, False, True
    if any(k in desc for k in ["inside the box", "grande área", "pequena área"]):
        return 2.1, False, False
    if any(k in desc for k in ["shot", "attempt", "finalização", "chute"]):
        return 1.7, False, False
    if any(k in desc for k in ["dangerous", "ataque perigoso", "big chance", "grande chance"]):
        return 1.4, False, False
    if any(k in desc for k in ["attack", "ataque", "cross", "cruzamento", "free kick"]):
        return 0.7, False, False
    return 0.0, False, False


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

        peso, eh_gol, eh_chave = _classificar_lance(texto, tipo_texto)
        if peso > 0:
            key_m = str(minuto)
            atual = por_minuto[lado].get(key_m, {"peso": 0.0, "gol": False, "chave": False})
            atual["peso"] = round(atual["peso"] + peso, 2)
            atual["gol"] = atual["gol"] or eh_gol
            atual["chave"] = atual["chave"] or eh_chave
            por_minuto[lado][key_m] = atual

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


def _montar_resumo_estatisticas(stats_map: dict, fallback_lances: dict, posse_padrao: int = 50) -> dict:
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
    posse = _pegar_estatistica(
        stats_map,
        ["possessionPct", "possession", "ballPossession"],
        posse_padrao,
    )

    return {
        "ataques_perigosos": ataques_perigosos,
        "finalizacoes": finalizacoes,
        "chutes_gol": chutes_gol,
        "chutes_area": chutes_area,
        "chutes_bloqueados": chutes_bloqueados,
        "chutes_salvos": chutes_salvos,
        "posse": posse,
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

    res_home = _montar_resumo_estatisticas(raw_stats["home"], contagens_lances["home"], 50)
    res_away = _montar_resumo_estatisticas(raw_stats["away"], contagens_lances["away"], 50)

    if "possessionPct" not in raw_stats["home"] and "possessionPct" not in raw_stats["away"]:
        peso_h = res_home["ataques_perigosos"] + res_home["finalizacoes"] * 2
        peso_a = res_away["ataques_perigosos"] + res_away["finalizacoes"] * 2
        if peso_h + peso_a > 0:
            res_home["posse"] = int(round(peso_h / (peso_h + peso_a) * 100))
            res_away["posse"] = 100 - res_home["posse"]

    odds_summary = None
    pickcenter = summary.get("pickcenter") or []
    if pickcenter and isinstance(pickcenter, list):
        odds_summary = _extrair_odds_de_item(pickcenter[0])

    return {
        "home": raw_stats["home"],
        "away": raw_stats["away"],
        "plays_minuto": plays_min,
        "odds_summary": odds_summary,
        "resumo": {
            "home": res_home,
            "away": res_away,
        },
    }


def calcular_volume_acoes(stats: dict) -> float:
    chutes_gol = stats.get("shotsOnTarget", 0.0)
    chutes_area = stats.get("shotsInsideBox", 0.0)
    chutes_totais = stats.get("totalShots", 0.0)
    escanteios = stats.get("wonCorners", 0.0)
    ataques_perig = stats.get("dangerousAttacks", 0.0)
    ataques = stats.get("attacks", 0.0)
    return (
        (chutes_gol * 3.8)
        + (chutes_area * 2.2)
        + (chutes_totais * 1.4)
        + (escanteios * 2.3)
        + (ataques_perig * 0.85)
        + (ataques * 0.3)
    )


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
    minuto_num = jogo["minuto_int"]
    minuto = str(minuto_num)

    home_s = stats.get("home", {})
    away_s = stats.get("away", {})
    plays_min = stats.get("plays_minuto", {"home": {}, "away": {}})
    resumo = stats.get("resumo", {"home": {}, "away": {}})

    chutes_salvos_casa = away_s.get("saves", 0.0)
    chutes_salvos_fora = home_s.get("saves", 0.0)

    vol_casa = calcular_volume_acoes(home_s)
    vol_fora = calcular_volume_acoes(away_s)

    placar_c = int(jogo.get("placar_casa", 0))
    placar_f = int(jogo.get("placar_fora", 0))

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
                "placar_casa": placar_c,
                "placar_fora": placar_f,
                "minuto": minuto_num,
            },
            "minutos": {},
        }

    reg = historico[eid]
    prev = reg["last_snapshot"]

    delta_vol_casa = max(0.0, vol_casa - prev.get("vol_casa", vol_casa))
    delta_vol_fora = max(0.0, vol_fora - prev.get("vol_fora", vol_fora))

    lance_c = plays_min.get("home", {}).get(minuto, {})
    lance_f = plays_min.get("away", {}).get(minuto, {})

    if delta_vol_casa == 0.0 and lance_c:
        delta_vol_casa = float(lance_c.get("peso", 0.0))
    if delta_vol_fora == 0.0 and lance_f:
        delta_vol_fora = float(lance_f.get("peso", 0.0))

    posse_c = float(resumo.get("home", {}).get("posse",

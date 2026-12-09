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
    jogos_

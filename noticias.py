"""Lector de noticias de bolsa: lee >=10 medios (RSS) y Google Noticias por cada valor seguido.
Solo librería estándar. Escribe noticias.json y añade una línea a noticias_historico.csv
(para medir más adelante si el tono de las noticias se adelanta a los precios).
Uso: python noticias.py   (lo lanza .github/workflows/noticias.yml cada hora en horario de mercado)"""
import json, re, csv, os, html, time, unicodedata, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "Mozilla/5.0 (robot-datos-inversion; lector RSS)"}
HORAS = 24

MEDIOS = [  # (nombre, idioma, url)
    ("Expansión", "es", "https://e00-expansion.uecdn.es/rss/mercados.xml"),
    ("Cinco Días", "es", "https://feeds.elpais.com/mrss-s/pages/ep/site/cincodias.elpais.com/portada"),
    ("elEconomista (vía Google)", "es", "https://news.google.com/rss/search?q=site:eleconomista.es+bolsa+when:1d&hl=es&gl=ES&ceid=ES:es"),
    ("El Confidencial", "es", "https://rss.elconfidencial.com/mercados/"),
    ("Bolsamanía (vía Google)", "es", "https://news.google.com/rss/search?q=site:bolsamania.com+bolsa+when:1d&hl=es&gl=ES&ceid=ES:es"),
    ("Investing España", "es", "https://es.investing.com/rss/news.rss"),
    ("Europa Press Economía", "es", "https://www.europapress.es/rss/rss.aspx?ch=00136"),
    ("CNBC", "en", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
    ("MarketWatch", "en", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("WSJ Mercados", "en", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
    ("Reuters (vía Google)", "en", "https://news.google.com/rss/search?q=site:reuters.com+markets+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Bloomberg (vía Google)", "en", "https://news.google.com/rss/search?q=site:bloomberg.com+markets+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Financial Times", "en", "https://www.ft.com/markets?format=rss"),
    ("New York Times Economía", "en", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ("BBC Economía", "en", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("The Guardian Economía", "en", "https://www.theguardian.com/business/rss"),
    ("Investing.com", "en", "https://www.investing.com/rss/news_25.rss"),
    ("Seeking Alpha", "en", "https://seekingalpha.com/market_currents.xml"),
    ("Les Echos (vía Google)", "fr", "https://news.google.com/rss/search?q=site:lesechos.fr+bourse+when:1d&hl=fr&gl=FR&ceid=FR:fr"),
    ("BCE (comunicados)", "en", "https://www.ecb.europa.eu/rss/press.html"),
    ("Reserva Federal (comunicados)", "en", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("Google Noticias: bolsa", "es", "https://news.google.com/rss/search?q=bolsa+mercados+when:1d&hl=es&gl=ES&ceid=ES:es"),
    ("Google News: stock market", "en", "https://news.google.com/rss/search?q=stock+market+when:1d&hl=en-US&gl=US&ceid=US:en"),
]

# Diccionario de tono (inspirado en Loughran-McDonald, el estándar en finanzas), en raíces sin tildes
POS = """sube subid alza alcist record maximo gana ganancia beneficio mejora mejor supera bate repunt dispar
impuls crece crecimiento optimis compra eleva elevan recupera rebot fuerte solido acuerdo logra acelera convence
rally surge soar jump gain gains beat beats record high upgrade upgraded raises raised strong growth rebound
outperform bullish optimism profit profits boost tops recovery deal approval approved hausse progresse
breakthrough buyback recompra rise rises rising rose resiste conquista ganador""".split()
NEG = """baja bajad cae caida desplom hund pierde perdida perdidas recorta recorte rebaja rebajan peor bajist
minimo alerta riesgo crisis temor miedo incertidumbre guerra arancel sancion multa investigacion fraude
dimite despid quiebra impago recesion inflacion desacelera debil volatil tension conflicto
fall falls fell drop drops plunge plunges slump tumble tumbles loss losses miss misses cut cuts downgrade
downgraded warning warns weak fear fears risk risks crisis recession inflation tariff tariffs war sanction
probe lawsuit fraud default layoffs bearish selloff sell-off slowdown baisse chute recul
descien desciend retroced deterior frena amenaz congel restriccion correccion correction slid slump lag sacud ciberataq curb tighten perdedor slip slips slipped""".split()
# 8-dic: raices cortas en ingles que daban falsos aciertos (war-ner, high-er, miss-ion, deal-er, bate-rias...):
# solo cuentan como palabra entera o con terminaciones normales
CORTAS = {"war", "cut", "cuts", "miss", "deal", "high", "gain", "gains", "beat", "beats", "fall", "drop", "loss", "risk",
          "fear", "weak", "jump", "slip", "soar", "tops", "bate", "slid", "probe", "rally", "surge", "boost", "lag", "curb", "rise", "rose"}
SUFIJOS = ("", "s", "es", "ed", "ing", "n", "en", "ped", "ping", "ting", "ning", "est", "ged", "ging")
# frases que cambian el sentido de sus palabras sueltas: se puntuan como frase y se quitan antes de mirar palabras
FRASES = {"weight loss": 0, "weight-loss": 0, "perdida de peso": 0, "rate hike": -1, "rate hikes": -1, "subida de tipos": -1,
          "subiendo tipos": -1, "sube los tipos": -1, "suben los tipos": -1, "higher interest rates": -1, "higher rates": -1,
          "dividend hike": 1, "sube su dividendo": 1, "eleva su dividendo": 1, "sube el dividendo": 1, "al alza": 1,
          "a la baja": -1, "pone en alerta": -1, "en alerta": -1,
          # 15-dic: "gestión de riesgos" es un producto, no un riesgo; las alianzas son buena noticia
          "gestion de riesgos": 0, "gestion del riesgo": 0, "risk management": 0, "risk-management": 0,
          "alianza con": 1, "se alia con": 1, "partnership with": 1, "partners with": 1,
          # 20-dic (revisión semanal de titulares): "high school" no es un máximo; buenas/malas noticias
          "high school": 0, "great news": 1, "good news": 1, "buenas noticias": 1, "bad news": -1, "malas noticias": -1}
HISTORICO = "noticias_historico_v2.csv"
NEGACION = {"no", "sin", "not", "no.", "never", "nunca"}

# Hechos que pueden romper la tesis de una empresa (pesan el triple)
ALARMAS = ["profit warning", "rebaja sus previsiones", "rebaja previsiones", "recorta previsiones", "recorta sus previsiones",
           "cuts guidance", "lowers guidance", "cuts outlook", "lowers outlook", "guidance cut", "investigacion", "investigation",
           "probe", "fraude", "fraud", "lawsuit", "multa", "fined", "dimite", "resigns", "steps down",
           "despidos", "layoffs", "recall", "retirada", "downgrade", "rebaja la recomendacion", "rebaja su recomendacion",
           "suspende el dividendo", "suspends dividend", "cuts dividend", "recorta el dividendo", "short seller", "ensayo fallido", "trial failed", "fda rejects", "rechaza la fda"]

TEMAS = {
    "Bancos centrales y tipos": ["bce", "ecb", "fed ", "reserva federal", "federal reserve", "tipos de interes", "interest rate",
                                 "rate cut", "rate hike", "bajada de tipos", "subida de tipos", "lagarde", "powell", "euribor"],
    "Inflación": ["inflacion", "inflation", "ipc", "cpi", "precios al consumo"],
    "Empleo y crecimiento": ["empleo", "paro", "payroll", "nominas", "jobs report", "pib", "gdp", "recesion", "recession", "pmi"],
    "Aranceles y comercio": ["arancel", "tariff", "guerra comercial", "trade war", "aduana", "export controls"],
    "Geopolítica y guerras": ["guerra", "war ", "ucrania", "ukraine", "rusia", "russia", "israel", "iran", "taiwan", "china",
                              "otan", "nato", "sanciones", "sanctions", "ataque", "attack"],
    "Petróleo y energía": ["petroleo", "oil", "brent", "opep", "opec", "gas natural", "energia", "energy"],
    "Inteligencia artificial y chips": ["inteligencia artificial", " ia ", "artificial intelligence", " ai ", "nvidia", "chip",
                                        "semiconductor", "openai", "data center", "centros de datos"],
    "Resultados empresariales": ["resultados", "earnings", "beneficio trimestral", "quarterly", "facturacion", "revenue", "ventas"],
    "Divisas (euro/dólar)": [" euro ", " dolar", " dollar", "eur/usd", "divisa", "currency", "yen"],
    "Pánico y volatilidad": ["vix", "volatilidad", "volatility", "panico", "panic", "selloff", "sell-off", "desplome", "crash", "correccion"],
}

# alias de búsqueda por valor (además del nombre de config.json)
ALIAS = {"itx": ["inditex", "zara"], "v": ["visa inc", "visa "], "ai": ["air liquide"], "asml": ["asml"],
         "unp": ["union pacific"], "novo": ["novo nordisk", "wegovy", "ozempic"], "tte": ["totalenergies"],
         "lly": ["eli lilly", "lilly", "zepbound", "mounjaro"], "vwce": [], "emim": [], "eqqq": [], "iwda": []}
BUSQUEDA = {"itx": "Inditex", "v": "Visa Inc", "ai": "Air Liquide", "asml": "ASML", "unp": "Union Pacific",
            "novo": "Novo Nordisk", "tte": "TotalEnergies", "lly": "Eli Lilly"}


BASURA = re.compile(r"\b(call|put) \(|Stock Price, News, Quote|Interactive Stock Chart|Mejores Cuotas|Listado de noticias para la categor|Composition Indices|Stock Price & Latest News|Historique Actions|Acciones e informaci|Options Chain|[A-Z]{1,5}\d{6}[CP]\d{8}")
# nombres que también son palabras corrientes: el titular debe nombrarlos y no hablar de otra cosa (11-dic: "visa" de inmigración)
REQUIERE = {"v": re.compile(r"(?i)\bvisa\b"),
            # 20-dic: la búsqueda de Google traía baloncesto de instituto (Burlington) y fútbol africano patrocinado por TotalEnergies
            "unp": re.compile(r"(?i)union pacific|\bunp\b|\brail|railroad|ferrocarril|norfolk southern|bnsf|\bcsx\b"),
            "tte": re.compile(r"(?i)total ?energies|\btte\b|\btotal\b|eacop|hoima|mozambique lng"),
            "lly": re.compile(r"(?i)lilly|zepbound|mounjaro|orforglipron|retatrutide|\blly\b")}
EXCLUIR = {"v": re.compile(r"(?i)visa (rules|requirements|applications?|holders?|policy|policies|fees?|ban|waiver|free|on arrival|system|scheme|route|sponsor)|\bvisas\b|passport|immigra|inmigra|schengen|golden visa|visado|work visa|student visa|h-1b|travel ban|asylum"),
           "unp": re.compile(r"(?i)basketball|baloncesto|football|high school|soccer|volleyball"),
           "tte": re.compile(r"(?i)\bCAF\b|confederation cup|champions league|afcon|copa africana|football|soccer|f[uú]tbol"),
           "lly": re.compile(r"(?!x)x")}


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return " " + "".join(c for c in s if not unicodedata.combining(c)) + " "


def _casa(w, r):
    if r in CORTAS:
        return w.startswith(r) and w[len(r):] in SUFIJOS
    return w.startswith(r)


def tono(titulo):
    t = norm(titulo)
    p = n = 0
    for fr, v in FRASES.items():
        if " " + fr in t:
            if v > 0: p += 1
            elif v < 0: n += 1
            t = t.replace(fr, " ")
    pal = re.findall(r"[a-z\-]+", t)
    for i, w in enumerate(pal):
        neg_prev = i > 0 and pal[i - 1] in NEGACION
        if any(_casa(w, r) for r in POS):
            n, p = (n + 1, p) if neg_prev else (n, p + 1)
        elif any(_casa(w, r) for r in NEG):
            p, n = (p + 1, n) if neg_prev else (p, n + 1)
    if p + n == 0:
        return 0.0
    return round((p - n) / (p + n), 2)


def leer(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        datos = r.read()
    raiz = ET.fromstring(datos)
    items = []
    for it in raiz.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = lambda name: next((c for c in it if c.tag.split("}")[-1] == name), None)
        t = get("title"); l = get("link"); f = get("pubDate") or get("published") or get("updated") or get("date")
        s = get("source")
        titulo = html.unescape((t.text or "").strip()) if t is not None else ""
        enlace = (l.text or l.get("href") or "").strip() if l is not None else ""
        fecha = None
        if f is not None and f.text:
            try:
                fecha = parsedate_to_datetime(f.text.strip())
            except Exception:
                try:
                    fecha = datetime.fromisoformat(f.text.strip().replace("Z", "+00:00"))
                except Exception:
                    fecha = None
            if fecha is not None and fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
        medio = (s.text or "").strip() if s is not None else None
        if titulo and medio and titulo.endswith(" - " + medio):
            titulo = titulo[: -len(medio) - 3]
        if titulo and not BASURA.search(titulo):
            items.append({"titulo": titulo, "url": enlace, "fecha": fecha, "medio_origen": medio})
    return items


def clave(titulo):
    pal = [w for w in re.findall(r"[a-z0-9]+", norm(titulo)) if len(w) > 3]
    return set(pal)


def main():
    ahora = datetime.now(timezone.utc)
    limite = ahora - timedelta(hours=HORAS)
    cfg = json.load(open("config.json"))
    valores = {v["id"]: v for v in cfg["valores"]}
    fuentes, todos = [], []

    def anadir(nombre, idioma, url, valor=None):
        try:
            items = leer(url)
            n = 0
            for x in items:
                if x["fecha"] is not None and x["fecha"] < limite:
                    continue
                medio = x["medio_origen"] if nombre.startswith("Google") or valor else nombre
                todos.append({"titulo": x["titulo"], "url": x["url"], "medio": medio or nombre, "via": nombre,
                              "fecha": x["fecha"].isoformat(timespec="minutes") if x["fecha"] else None,
                              "tono": tono(x["titulo"]), "busqueda": valor})
                n += 1
            fuentes.append({"nombre": nombre, "ok": True, "titulares_24h": n})
        except Exception as e:
            fuentes.append({"nombre": nombre, "ok": False, "error": str(e)[:80]})
        time.sleep(2.5 if "news.google" in url else 0.5)  # Google corta (429) si se le pide muy deprisa

    for nombre, idioma, url in MEDIOS:
        anadir(nombre, idioma, url)
    for vid, q in BUSQUEDA.items():
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": f'"{q}" when:1d', "hl": "es", "gl": "ES", "ceid": "ES:es"})
        anadir("Google Noticias: " + q, "es", url, valor=vid)
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": f'"{q}" when:1d', "hl": "en-US", "gl": "US", "ceid": "US:en"})
        anadir("Google News: " + q, "en", url, valor=vid)

    # quitar repetidos (mismo titular por dos vías)
    vistos, unicos = set(), []
    for x in todos:
        k = norm(x["titulo"]).strip()[:90]
        if k in vistos:
            continue
        vistos.add(k); unicos.append(x)

    # agrupar historias parecidas: cuantos más medios la cuentan, más importa
    grupos = []
    for x in unicos:
        kx = clave(x["titulo"])
        for g in grupos:
            if kx and len(kx & g["clave"]) / max(1, len(kx | g["clave"])) >= 0.3:
                g["items"].append(x); g["clave"] |= kx; break
        else:
            grupos.append({"clave": set(kx), "items": [x]})

    def es_alarma(t):
        n = norm(t)
        return [a for a in ALARMAS if (" " + a) in n]

    # por valor
    por_valor = {}
    for vid, v in valores.items():
        if v.get("grupo") == "fondos":
            continue
        alias = [norm(a).strip() for a in ALIAS.get(vid, [])] + [norm(v["nombre"]).strip()]
        sel = [x for x in unicos if x["busqueda"] == vid or any((" " + a) in norm(x["titulo"]) for a in alias if a)]
        if vid in REQUIERE:
            sel = [x for x in sel if REQUIERE[vid].search(x["titulo"]) and not EXCLUIR[vid].search(x["titulo"])]
        medios = sorted({x["medio"] for x in sel})
        alarmas = [{"titulo": x["titulo"], "medio": x["medio"], "url": x["url"], "fecha": x["fecha"], "motivo": es_alarma(x["titulo"])}
                   for x in sel if es_alarma(x["titulo"]) and x["tono"] <= 0]
        tonos = [x["tono"] for x in sel]
        media = round(sum(tonos) / len(tonos), 2) if tonos else None
        por_valor[vid] = {
            "nombre": v["nombre"], "grupo": v.get("grupo"), "titulares": len(sel), "medios": len(medios),
            "tono": media,
            "lectura": "aviso de un solo medio: comprobar" if alarmas and len({a["medio"] for a in alarmas}) < 2 else lectura(media, len(sel), alarmas),
            "alarma_confirmada": len({a["medio"] for a in alarmas}) >= 2,
            "alarmas": alarmas[:5],
            "ejemplos": [{"titulo": x["titulo"], "medio": x["medio"], "tono": x["tono"], "url": x["url"]}
                         for x in sorted(sel, key=lambda x: -abs(x["tono"]))[:4]],
        }

    # temas
    temas = []
    generales = [x for x in unicos if not x["busqueda"]]
    for tema, claves in TEMAS.items():
        sel = [x for x in generales if any(c in norm(x["titulo"]) for c in claves)]
        if not sel:
            continue
        ts = [x["tono"] for x in sel]
        temas.append({"tema": tema, "titulares": len(sel), "medios": len({x["medio"] for x in sel}),
                      "tono": round(sum(ts) / len(ts), 2),
                      "ejemplos": [{"titulo": x["titulo"], "medio": x["medio"], "tono": x["tono"]} for x in sel[:3]]})
    temas.sort(key=lambda t: -(t["medios"] * 2 + t["titulares"]))

    # historias más importantes
    top = []
    for g in grupos:
        medios = sorted({x["medio"] for x in g["items"]})
        al = any(es_alarma(x["titulo"]) for x in g["items"])
        ts = [x["tono"] for x in g["items"]]
        peso = len(medios) * 2 + len(g["items"]) + (3 if al else 0) + (2 if any(x["busqueda"] for x in g["items"]) else 0)
        top.append({"titulo": g["items"][0]["titulo"], "medios": medios[:8], "n_medios": len(medios),
                    "tono": round(sum(ts) / len(ts), 2), "alarma": al, "importancia": peso, "url": g["items"][0]["url"]})
    top.sort(key=lambda x: -x["importancia"])

    ts = [x["tono"] for x in generales]
    tono_mercado = round(sum(ts) / len(ts), 3) if ts else None
    # comparar entre medios: tono medio de cada medio (para ver si coinciden o discrepan)
    por_medio = {}
    for x in generales:
        por_medio.setdefault(x["via"], []).append(x["tono"])
    tonos_medio = {m: round(sum(v) / len(v), 2) for m, v in por_medio.items() if len(v) >= 3}
    acuerdo = None
    if len(tonos_medio) >= 4:
        signos = [1 if t > 0.05 else -1 if t < -0.05 else 0 for t in tonos_medio.values()]
        acuerdo = round(abs(sum(signos)) / len(signos), 2)

    res = {
        "generado_utc": ahora.isoformat(timespec="minutes"),
        "ventana_horas": HORAS,
        "fuentes_ok": sum(1 for f in fuentes if f["ok"]),
        "medios_distintos": len({x["medio"] for x in unicos}),
        "titulares": len(unicos),
        "tono_mercado": tono_mercado,
        "tono_mercado_lectura": lectura(tono_mercado, len(generales), []),
        "acuerdo_entre_medios": acuerdo,
        "tono_por_medio": tonos_medio,
        "temas": temas,
        "valores": por_valor,
        "importantes": top[:15],
        "fuentes": fuentes,
        "aviso": "Tono automático de titulares (-1 muy negativo, +1 muy positivo) con diccionario financiero. Es un termómetro, no una orden: la interpretación la hace el informe.",
    }
    json.dump(res, open("noticias.json", "w"), ensure_ascii=False, indent=1)

    # histórico para comprobar más adelante si el tono se adelanta al precio
    # v2 desde 8-dic-2026: diccionario de tono corregido y Union Pacific en lugar de Iberdrola (no mezclar con el v1)
    nuevo = not os.path.exists(HISTORICO)
    with open(HISTORICO, "a", newline="") as f:
        w = csv.writer(f)
        ids = [k for k in por_valor]
        if nuevo:
            w.writerow(["fecha_utc", "tono_mercado", "titulares", "medios"] + [f"{k}_tono" for k in ids] + [f"{k}_n" for k in ids] + [f"{k}_alarmas" for k in ids])
        w.writerow([res["generado_utc"], tono_mercado, len(unicos), res["medios_distintos"]] +
                   [por_valor[k]["tono"] for k in ids] + [por_valor[k]["titulares"] for k in ids] + [len(por_valor[k]["alarmas"]) for k in ids])
    print(f"fuentes ok {res['fuentes_ok']}/{len(fuentes)}, medios {res['medios_distintos']}, titulares {len(unicos)}, tono {tono_mercado}")


def lectura(t, n, alarmas):
    if alarmas:
        return "ALARMA: revisar la tesis"
    if t is None or n < 3:
        return "pocas noticias"
    if t >= 0.25: return "muy positivo"
    if t >= 0.08: return "positivo"
    if t > -0.08: return "neutro"
    if t > -0.25: return "negativo"
    return "muy negativo"


if __name__ == "__main__":
    main()

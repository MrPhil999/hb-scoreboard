#!/usr/bin/env python3
"""Legge da federhandball.it classifiche e gare di tutti i gironi dell'area e scrive figh.json.
Nel file finiscono solo squadre, punteggi, date, campi e link: nessun nome di persona.
Solo libreria standard. Le pagine dei gironi con errore restano in pagine/."""
import datetime, html, json, os, re, sys, time, urllib.request
from html.parser import HTMLParser

COL = ["pt", "g", "v", "n", "p", "gf", "gs", "dr", "pen"]
REFERTO = "https://campionati.mps-service.it/camp3/stampa_referto_pubblico/"
PAUSA = 2  # secondi tra una pagina e l'altra


def pulito(s):
    return " ".join(str(s or "").split())


class Tabelle(HTMLParser):
    """Righe di tutte le tabelle: ogni cella e' la lista dei suoi pezzi di testo."""
    def __init__(self):
        super().__init__()
        self.righe, self.cella = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.righe.append([])
        elif tag in ("td", "th") and self.righe:
            self.cella = []
            self.righe[-1].append(self.cella)

    def handle_endtag(self, tag):
        if tag in ("td", "th", "tr", "table"):
            self.cella = None

    def handle_data(self, data):
        if self.cella is not None and data.strip():
            self.cella.append(pulito(data))


def classifica(pagina):
    t = Tabelle()
    t.feed(pagina)
    out = []
    for r in t.righe:
        if len(r) != 12 or not "".join(r[0]).isdigit():
            continue
        try:
            val = [float("".join(c).replace(",", ".")) for c in r[2:11]]  # la 12a cella e' ANDAMENTO
        except ValueError:
            continue
        riga = {"squadra": max(r[1], key=len, default="")}
        riga.update({k: v if k == "pt" else int(v) for k, v in zip(COL, val)})
        if riga["v"] + riga["n"] + riga["p"] != riga["g"] or riga["gf"] - riga["gs"] != riga["dr"]:
            raise ValueError("riga di classifica incoerente: %s" % riga)
        out.append(riga)
    return out


def gare(pagina):
    """Le gare stanno nella pagina del calendario come oggetto 'const calendario = {...}'."""
    m = re.search(r"const calendario\s*=\s*", pagina)
    if not m:
        raise ValueError("dati del calendario non trovati")
    giornate = json.JSONDecoder().raw_decode(pagina, m.end())[0].get("giornate") or {}
    gruppi = giornate.items() if isinstance(giornate, dict) else enumerate(giornate)
    out = []
    for nome, lista in gruppi:
        for g in lista:
            if g.get("type") != "match":
                continue
            d = re.match(r"(\d\d)/(\d\d)/(\d{4})$", g.get("date") or "")
            x = {"id": str(g["id"]), "n": pulito(g.get("ng")), "giornata": pulito(g.get("day") or nome),
                 "data": "-".join(d.groups()[::-1]) if d else "", "ora": pulito(g.get("time")).replace(".", ":"),
                 "campo": pulito(g.get("deno_campo")), "localita": pulito(g.get("localita")),
                 "casa": pulito((g.get("team1") or {}).get("title")),
                 "ospite": pulito((g.get("team2") or {}).get("title")),
                 "giocata": bool(g.get("played"))}
            if x["giocata"]:
                x["gol"] = [int(g["team1-setwin"]), int(g["team2-setwin"])]
                x["parziali"] = [[int(a), int(b)] for a, b in zip(g.get("pt_a") or [], g.get("pt_b") or [])]
                if str(g.get("sp_a") or "") or str(g.get("sp_b") or ""):
                    x["rigori"] = [g.get("sp_a"), g.get("sp_b")]
            if str(g.get("referto_pubblico")) == "1":
                x["referto"] = REFERTO + x["id"]
            out.append(x)
    return out


def gironi(pagina):
    """Dal menu del sito: {url del girone: nome}."""
    trovati = re.findall(r'href="(https://www\.federhandball\.it/campionati-territoriali/[^"/]+/girone/[^"/]+/)'
                         r'calendario-e-risultati"[^>]*?data-girone-title="([^"]*)"', pagina)
    return {u: pulito(html.unescape(n)) for u, n in trovati}


def scarica(url):
    time.sleep(PAUSA)
    req = urllib.request.Request(url, headers={"User-Agent": "hb-scoreboard (uso personale, 1 lettura al giorno)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def salva(nome, testo):
    os.makedirs("pagine", exist_ok=True)
    with open(os.path.join("pagine", nome), "w", encoding="utf-8") as f:
        f.write(testo)


def main():
    with open("campionati.json", encoding="utf-8") as f:
        semi = json.load(f)
    vecchio = []
    if os.path.exists("figh.json"):
        with open("figh.json", encoding="utf-8") as f:
            vecchio = json.load(f).get("campionati", [])
    prima = {c.get("url"): c for c in vecchio}

    # shortcut: l'elenco dei gironi parte dai link di campionati.json; a nuova stagione vanno aggiornati li'
    elenco = {c["url"].rstrip("/") + "/": c["nome"] for c in semi}
    for url in list(elenco):
        area = url.split("/girone/")[0] + "/girone/"
        try:
            elenco.update({u: n for u, n in gironi(scarica(url + "calendario-e-risultati")).items()
                           if u.startswith(area)})
        except Exception as e:
            print("::warning::elenco gironi non letto da %s: %s" % (url, e))

    dati, errori = [], 0
    for i, (url, nome) in enumerate(sorted(elenco.items(), key=lambda x: x[1])):
        pagine, old = {}, prima.get(url, {})
        try:
            for p in ("calendario-e-risultati", "classifica"):
                pagine[p] = scarica(url + p)
            g, cl = gare(pagine["calendario-e-risultati"]), classifica(pagine["classifica"])
            if (old.get("gare") and not g) or (old.get("classifica") and not cl):
                raise ValueError("gare o classifica sparite rispetto all'ultima lettura")
            dati.append({"nome": nome, "url": url, "classifica": cl, "gare": g})
            print("%s: %d squadre, %d gare, %d giocate, %d referti" % (
                nome, len(cl), len(g), sum(x["giocata"] for x in g), sum("referto" in x for x in g)))
        except Exception as e:
            errori += 1
            print("::warning::%s: %s" % (nome, e))
            for p, testo in pagine.items():
                salva("%d-%s.html" % (i, p), testo)
            dati.append(dict(old or {"nome": nome, "url": url, "classifica": [], "gare": []}, errore=str(e)))
    if errori == len(dati):
        sys.exit("ERRORE: nessun girone letto, figh.json non modificato")
    if dati == vecchio:
        print("Nessuna novita'.")
        return
    with open("figh.json", "w", encoding="utf-8") as f:
        json.dump({"aggiornato": datetime.date.today().isoformat(), "campionati": dati}, f,
                  ensure_ascii=False, separators=(",", ":"))
    print("figh.json scritto: %d gironi, %d con errore." % (len(dati), errori))


def selftest():
    riga = "<tr><td>1</td><td><img><span>MOLTENO A</span><span>14A</span></td>" + "".join(
        "<td>%s</td>" % x for x in "29.0 6 6 0 0 276 66 210 0".split()) + "<td><svg></svg></td></tr>"
    r = classifica("<table>" + riga + "</table>")
    assert r == [{"squadra": "MOLTENO A", "pt": 29.0, "g": 6, "v": 6, "n": 0, "p": 0,
                  "gf": 276, "gs": 66, "dr": 210, "pen": 0}], r
    cal = {"giornate": {"Giornata 1": [{"type": "match", "id": "27964", "ng": "1305", "date": "25/10/2026",
           "time": "09.30", "played": True, "team1-setwin": 11, "team2-setwin": 42, "pt_a": [1, 5, 5],
           "pt_b": [11, 17, 14], "1referee": "Nome Arbitro", "team1": {"title": "A  "}, "team2": {"title": "B"},
           "referto_pubblico": "1"}]}}
    g = gare("<script>const calendario = " + json.dumps(cal) + ";</script>")[0]
    assert (g["data"], g["ora"], g["casa"], g["gol"], g["parziali"][0]) == ("2026-10-25", "09:30", "A", [11, 42], [1, 11]), g
    assert g["referto"].endswith("/27964") and "Arbitro" not in json.dumps(g)
    u = "https://www.federhandball.it/campionati-territoriali/area-2/girone/x/"
    assert gironi('<a href="%scalendario-e-risultati" data-girone-slug="x" data-girone-title="X  - A">' % u) == {u: "X - A"}
    print("selftest ok")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()

#!/usr/bin/env python3
"""Prova: legge classifica e link dei referti di un girone FIGH e scrive figh.json.
Salva anche le pagine scaricate in pagine/, per controllarle. Solo libreria standard."""
import datetime, json, os, re, sys, urllib.request
from html.parser import HTMLParser

COL = ["pt", "g", "v", "n", "p", "gf", "gs", "dr", "pen"]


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
            self.cella.append(" ".join(data.split()))


def classifica(html):
    t = Tabelle()
    t.feed(html)
    out = []
    for r in t.righe:
        if len(r) != 12 or not "".join(r[0]).isdigit():
            continue
        try:
            val = [float("".join(c).replace(",", ".")) for c in r[2:11]]  # la 12a cella e' ANDAMENTO (solo icone)
        except ValueError:
            continue
        riga = {"squadra": max(r[1], key=len, default="")}
        riga.update({k: v if k == "pt" else int(v) for k, v in zip(COL, val)})
        if riga["v"] + riga["n"] + riga["p"] != riga["g"] or riga["gf"] - riga["gs"] != riga["dr"]:
            raise ValueError("riga incoerente: %s" % riga)
        out.append(riga)
    return out


def referti(html):
    return sorted(set(re.findall(r"https?://[^\"'\s<>]+/stampa_referto_pubblico/\d+", html)))


def scarica(url, nome):
    req = urllib.request.Request(url, headers={"User-Agent": "hb-scoreboard (uso personale, 1 lettura al giorno)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        testo = r.read().decode("utf-8", "replace")
    os.makedirs("pagine", exist_ok=True)
    with open(os.path.join("pagine", nome), "w", encoding="utf-8") as f:
        f.write(testo)
    return testo


def main():
    with open("campionati.json", encoding="utf-8") as f:
        campionati = json.load(f)
    dati, errori = [], []
    for i, c in enumerate(campionati):
        base = c["url"].rstrip("/") + "/"
        try:
            cl = classifica(scarica(base + "classifica", "%d-classifica.html" % i))
            pag = scarica(base + "calendario-e-risultati", "%d-calendario.html" % i)
            ref = referti(pag)
            print("%s: %d squadre, %d referti" % (c["nome"], len(cl), len(ref)))
            if not cl:
                raise ValueError("classifica non trovata nella pagina")
            dati.append({"nome": c["nome"], "classifica": cl, "referti": ref})
        except Exception as e:
            errori.append("%s: %s" % (c["nome"], e))
    if errori:  # il figh.json precedente resta com'e'
        sys.exit("ERRORE\n" + "\n".join(errori))
    if os.path.exists("figh.json"):
        with open("figh.json", encoding="utf-8") as f:
            if json.load(f).get("campionati") == dati:
                print("Nessuna novita'.")
                return
    with open("figh.json", "w", encoding="utf-8") as f:
        json.dump({"aggiornato": datetime.date.today().isoformat(), "campionati": dati}, f, ensure_ascii=False, indent=1)
    print("figh.json scritto.")


def selftest():
    riga = "<tr><td>1</td><td><img><span>MOLTENO A</span><span>14A</span></td>" + "".join(
        "<td>%s</td>" % x for x in "29.0 6 6 0 0 276 66 210 0".split()) + "<td><svg></svg></td></tr>"
    r = classifica("<table><tr><th>POS</th></tr>" + riga + "</table>")
    assert r == [{"squadra": "MOLTENO A", "pt": 29.0, "g": 6, "v": 6, "n": 0, "p": 0,
                  "gf": 276, "gs": 66, "dr": 210, "pen": 0}], r
    u = "https://campionati.mps-service.it/camp3/stampa_referto_pubblico/27964"
    assert referti('<a href="%s">x</a><a href="%s">y</a>' % (u, u)) == [u]
    print("selftest ok")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()

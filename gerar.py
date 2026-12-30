"""Gera docs/index.html com as probabilidades dos próximos jogos (modelo de Poisson)."""
import html, json, math, os, time, urllib.request
from datetime import datetime, timedelta, timezone

LIGAS = {"PPL": "Liga Portugal", "BSA": "Brasileirão", "PL": "Premier League",
         "PD": "La Liga", "SA": "Serie A", "BL1": "Bundesliga", "FL1": "Ligue 1",
         "DED": "Eredivisie", "ELC": "Championship", "CL": "Champions League",
         "EC": "Europeu", "WC": "Mundial"}
NEUTRAS = {"EC", "WC"}   # campo neutro: sem vantagem de casa
DIAS = 7                 # quantos dias à frente mostrar
PESO = 5                 # "jogos médios" somados a cada equipa (trava exageros)
MINIMO = 4               # jogos mínimos de cada equipa para mostrar palpite

def buscar(liga, chave):
    req = urllib.request.Request(
        f"https://api.football-data.org/v4/competitions/{liga}/matches",
        headers={"X-Auth-Token": chave})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["matches"]

def golos(m):
    s = m["score"]
    r = s.get("regularTime") or s["fullTime"]  # ignora prolongamento e penáltis
    return r["home"], r["away"]

def treinar(jogos, neutro):
    n = len(jogos)
    mc = (sum(golos(m)[0] for m in jogos) + 1.45 * 10) / (n + 10)
    mf = (sum(golos(m)[1] for m in jogos) + 1.15 * 10) / (n + 10)
    if neutro:
        mc = mf = (mc + mf) / 2
    media = (mc + mf) / 2
    eq = {}
    for m in jogos:
        gc, gf = golos(m)
        for lado, pro, contra in (("homeTeam", gc, gf), ("awayTeam", gf, gc)):
            e = eq.setdefault(m[lado]["id"], [0, 0, 0])
            e[0] += 1; e[1] += pro; e[2] += contra
    return mc, mf, media, eq

def prever(modelo, casa, fora):
    mc, mf, media, eq = modelo
    a, b = eq.get(casa), eq.get(fora)
    if not a or not b or min(a[0], b[0]) < MINIMO:
        return None
    forca = lambda e, i: (e[i] + PESO * media) / ((e[0] + PESO) * media)
    lc = mc * forca(a, 1) * forca(b, 2)
    lf = mf * forca(b, 1) * forca(a, 2)
    pois = lambda k, l: math.exp(-l) * l ** k / math.factorial(k)
    p = {(i, j): pois(i, lc) * pois(j, lf) for i in range(11) for j in range(11)}
    t = sum(p.values())
    soma = lambda f: sum(v for (i, j), v in p.items() if f(i, j)) / t
    return {"1": soma(lambda i, j: i > j), "X": soma(lambda i, j: i == j),
            "2": soma(lambda i, j: i < j), "mais25": soma(lambda i, j: i + j > 2),
            "ambas": soma(lambda i, j: i > 0 and j > 0), "placar": max(p, key=p.get)}

def testar(jogos, neutro):
    """Prevê cada jogo passado usando apenas jogos anteriores a ele."""
    certos = total = 0
    jogos = sorted(jogos, key=lambda m: m["utcDate"])
    for m in jogos:
        antes = [x for x in jogos if x["utcDate"][:10] < m["utcDate"][:10]]
        r = prever(treinar(antes, neutro), m["homeTeam"]["id"], m["awayTeam"]["id"])
        if r:
            gc, gf = golos(m)
            real = "1" if gc > gf else "2" if gf > gc else "X"
            certos += max("1X2", key=r.get) == real
            total += 1
    return certos, total

def cartao(m, r):
    casa, fora = (html.escape(m[k].get("shortName") or m[k]["name"]) for k in ("homeTeam", "awayTeam"))
    quando = f'<time datetime="{m["utcDate"]}">{m["utcDate"][:10]}</time>'
    if not r:
        return f"<article>{quando}<h3>{casa} x {fora}</h3><p>Ainda há poucos jogos para calcular.</p></article>"
    pc = lambda k: f"{r[k]:.0%}"
    barra = "".join(f'<span class="s{k}" style="width:{r[k]*100:.1f}%"></span>' for k in "1X2")
    return (f"<article>{quando}<h3>{casa} x {fora}</h3><div class=barra>{barra}</div>"
            f"<p class=tres><b>Casa {pc('1')}</b><b>Empate {pc('X')}</b><b>Fora {pc('2')}</b></p>"
            f"<p>Mais de 2,5 golos: {pc('mais25')}<br>Ambas marcam: {pc('ambas')}<br>"
            f"Resultado mais provável: {r['placar'][0]}-{r['placar'][1]}</p></article>")

PAGINA = """<!doctype html><html lang="pt"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Palpites do dia</title>
<style>
:root{color-scheme:light dark;--f:#eef3ef;--c:#fff;--t:#10261c;--a:#0b7a4b;--e:#c9a227;--v:#3457a6}
@media(prefers-color-scheme:dark){:root{--f:#0e1a14;--c:#17271f;--t:#e6f0ea;--a:#35c486;--v:#7d9ce8}}
body{margin:0 auto;max-width:36rem;padding:1rem;background:var(--f);color:var(--t);font:16px/1.5 system-ui,sans-serif}
article{background:var(--c);border-radius:6px;padding:1rem;margin:.75rem 0}
h3{margin:.2rem 0 .6rem}.barra{display:flex;height:14px}
.s1{background:var(--a)}.sX{background:var(--e)}.s2{background:var(--v)}
.tres{display:flex;justify-content:space-between}
</style><h1>Palpites do dia</h1>
<p>Atualizado em AGORA (UTC). São estimativas, não garantias. Aposta só o que podes perder. +18.</p>
CORPO
<script>for(const t of document.querySelectorAll("time"))t.textContent=new Date(t.dateTime).toLocaleString("pt",{weekday:"short",day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"})</script>
</html>"""

def secao(codigo, nome, jogos, agora):
    feitos = [m for m in jogos if m["status"] == "FINISHED" and golos(m)[0] is not None]
    limite = agora + timedelta(days=DIAS)
    futuros = sorted((m for m in jogos if m["status"] in ("SCHEDULED", "TIMED")
        and m["homeTeam"].get("id") and m["awayTeam"].get("id")
        and agora <= datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")) <= limite),
        key=lambda m: m["utcDate"])
    if not futuros:
        return ""
    neutro = codigo in NEUTRAS
    modelo = treinar(feitos, neutro)
    certos, total = testar(feitos, neutro)
    teste = f"<p>Teste nesta época: acertou {certos} de {total} ({certos/total:.0%}).</p>" if total else ""
    return f"<h2>{nome}</h2>{teste}" + "".join(
        cartao(m, prever(modelo, m["homeTeam"]["id"], m["awayTeam"]["id"])) for m in futuros)

def main():
    chave = os.environ["FOOTBALL_KEY"]
    agora = datetime.now(timezone.utc)
    partes, falhas = [], 0
    for codigo, nome in LIGAS.items():
        try:
            partes.append(secao(codigo, nome, buscar(codigo, chave), agora))
        except Exception as erro:
            falhas += 1
            print(f"{nome}: {erro}")
        time.sleep(7)  # respeita o limite de 10 pedidos por minuto
    if falhas == len(LIGAS):
        raise SystemExit("Nenhuma liga carregou. Confirma a chave.")
    corpo = "".join(partes) or "<p>Sem jogos nos próximos dias.</p>"
    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(PAGINA.replace("AGORA", agora.strftime("%d/%m/%Y %H:%M")).replace("CORPO", corpo))

if __name__ == "__main__":
    main()

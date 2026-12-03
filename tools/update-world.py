"""世界地図（ヒートマップ）用のデータ world.json を作り直す道具。

使い方（world-price フォルダで実行）:
    python tools/update-world.py

使うデータ（どれも無料で公開されているもの）:
  - IMF World Economic Outlook（DataMapper API）の 2026 年の値
      NGDPDPC   1人あたりGDP（米ドル）
      PPPPC     1人あたりGDP（購買力平価）
      NGDP_RPCH 実質GDP成長率（%）
      LP        人口（百万人）
    物価   = NGDPDPC ÷ PPPPC を日本＝1 で比べたもの（国全体の物価水準）
    豊かさ = PPPPC を日本＝1 で比べたもの
  - The Economist ビッグマック指数（GitHub 公開データ）の最新回の値段（米ドル換算）
  - 飛行時間 = 東京から首都までの最短距離 ÷ 時速830km ＋ 離着陸の0.5時間（直行便の目安）
  - 地域名・首都の位置は世界銀行の国一覧、地図の形との対応は ISO 国コード表を使う
"""
import csv, io, json, math, os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEAR = "2026"


def get(url, raw=False):
    # IMF のサーバーは Python 標準の通信を断るため、curl で取りに行く
    data = subprocess.run(["curl", "-sSfL", "--max-time", "120", url], capture_output=True, check=True).stdout
    return data.decode("utf-8") if raw else json.loads(data)


def imf(code):
    vals = get(f"https://www.imf.org/external/datamapper/api/v1/{code}?periods={YEAR}")["values"][code]
    return {k: v[YEAR] for k, v in vals.items() if YEAR in v and v[YEAR] is not None}


usd, ppp, grow, pop = imf("NGDPDPC"), imf("PPPPC"), imf("NGDP_RPCH"), imf("LP")
names = {k: v["label"].strip() for k, v in get("https://www.imf.org/external/datamapper/api/v1/countries")["countries"].items() if v.get("label")}
names.update({  # IMF の正式表記を、ふだん目にする英語名に
    "GMB": "Gambia", "SSD": "South Sudan", "COG": "Congo", "TWN": "Taiwan", "TUR": "Türkiye", "CHN": "China",
    "COD": "DR Congo", "MAC": "Macao", "CZE": "Czechia", "KOR": "South Korea", "HKG": "Hong Kong", "BHS": "Bahamas",
    "FSM": "Micronesia", "KGZ": "Kyrgyzstan", "SVK": "Slovakia"})

codes = get("https://cdn.jsdelivr.net/npm/i18n-iso-countries@7.14.0/codes.json")
a2_of = {row[1]: row[0] for row in codes}   # 3文字 → 2文字
num_of = {row[1]: row[2] for row in codes}  # 3文字 → 数字（地図の形のID）
FIX = {"UVK": ("XK", None, "XKX")}           # IMF独自コード（コソボ）

_, meta = get("https://api.worldbank.org/v2/country?format=json&per_page=500")
region_of = {m["id"]: m["region"]["value"].strip() for m in meta if m["region"]["value"] != "Aggregates"}
region_of["TWN"] = "East Asia & Pacific"
cap_of = {m["id"]: (m["capitalCity"], float(m["latitude"]), float(m["longitude"])) for m in meta if m.get("latitude")}
cap_of["TWN"] = ("Taipei", 25.03, 121.56)
TOKYO = (35.6, 139.8)


def fly_hours(lat, lon):
    p1, p2, dl = math.radians(TOKYO[0]), math.radians(lat), math.radians(lon - TOKYO[1])
    km = 6371 * math.acos(min(1, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)))
    return round((km / 830 + 0.5) * 2) / 2

# ビッグマック（最新回）。ユーロ圏も国ごとの値段がある source-data を使う
bm_rows = list(csv.DictReader(io.StringIO(get(
    "https://raw.githubusercontent.com/TheEconomist/big-mac-data/master/source-data/big-mac-source-data-v2.csv", raw=True))))
bm_date = max(r["date"] for r in bm_rows)
bigmac = {}
for r in bm_rows:
    if r["date"] == bm_date and r["local_price"] and r["dollar_ex"]:
        bigmac[r["iso_a3"]] = float(r["local_price"]) / float(r["dollar_ex"])

jp_level = usd["JPN"] / ppp["JPN"]
out = []
for a3 in sorted(set(usd) & set(ppp)):
    a2, num, a3x = (FIX[a3] if a3 in FIX else (a2_of.get(a3), num_of.get(a3), a3))
    if not a2 or a3x not in region_of:   # 地域のまとまり（EU・世界など）は除く
        continue
    out.append({
        "iso3": a3x, "iso2": a2, "num": num, "en": names.get(a3, a3), "region": region_of[a3x],
        "price": round(usd[a3] / ppp[a3] / jp_level, 3),
        "rich": round(ppp[a3] / ppp["JPN"], 3),
        "grow": round(grow[a3], 1) if a3 in grow else None,
        "bigmacUsd": round(bigmac[a3], 2) if a3 in bigmac else None,
        "pop": round(pop[a3], 3) if a3 in pop else None,
        "cap": cap_of[a3x][0] if a3x in cap_of else None,
        "fly": fly_hours(*cap_of[a3x][1:]) if a3x in cap_of and a3x != "JPN" else None,
    })

out.sort(key=lambda x: x["price"])
data = {
    "year": YEAR,
    "bigmacDate": bm_date,
    "bigmacJpUsd": round(bigmac["JPN"], 3),
    "source": "IMF World Economic Outlook (2026 estimates); The Economist Big Mac index; World Bank country list",
    "countries": out,
}
with open(os.path.join(ROOT, "world.json"), "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
print(f"{len(out)} countries ({YEAR}), Big Mac {bm_date}: {sum(1 for c in out if c['bigmacUsd'])} countries")

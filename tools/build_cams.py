#!/usr/bin/env python3
"""從 snolio.ski 的繁中鏡頭頁抓日本雪場鏡頭，合併 STEEP 舊清單，輸出 cams.js。

用法：python3 tools/build_cams.py
只用標準函式庫。各頁快取在 tools/.cache/，重抓請刪除該資料夾。
"""
import html, json, os, re, sys, time, urllib.request
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tools", ".cache")
BASE = "https://snolio.ski"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) snow-video-viewer"

# 區域頁 → 網站上的大區分組
GROUPS = [
    ("北海道", ["hokkaido/sapporo", "hokkaido/niseko", "hokkaido/doo", "hokkaido/asahikawa", "hokkaido/tokachi"]),
    ("東北", ["tohoku/aomori", "tohoku/iwate", "tohoku/akita", "tohoku/miyagi", "tohoku/yamagata", "tohoku/aizu"]),
    ("群馬・栃木", ["kanto/minakami", "kanto/kusatsu", "kanto/tochigi"]),
    ("白馬", ["hakuba"]),
    ("長野", ["koshinetsu/shiga", "koshinetsu/nagano", "koshinetsu/saku", "koshinetsu/matsumoto", "koshinetsu/suwa"]),
    ("新潟", ["koshinetsu/yuzawa", "koshinetsu/myoko", "koshinetsu/niigata"]),
    ("山梨・北陸・東海", ["koshinetsu/yamanashi", "hokuriku/toyama", "hokuriku/fukui", "tokai/gifu", "tokai/shizuoka", "tokai/aichi", "tokai/mie"]),
    ("關西・中國・九州", ["kansai/shiga", "kansai/tajima", "kansai/kobe", "chugoku-shikoku/tottori", "chugoku-shikoku/shimane", "chugoku-shikoku/hiroshima", "kyushu/oita"]),
]


# snolio 沒收錄、但 STEEP（steep.jp/en/livecam）有的 YouTube 直播
EXTRA = [
    ("北海道", "札幌・小樽", "札幌國際滑雪場", "山麓基地", "CwctgpN64hc"),
    ("北海道", "札幌・小樽", "札幌國際滑雪場", "降雪觀測", "4SIMlMa3Cvo"),
    ("北海道", "札幌・小樽", "札幌手稻滑雪場", "Highland 山頂", "E1HhzY5UYAc"),
    ("北海道", "二世谷・留壽都", "新雪谷東急 Grand HIRAFU", "遠眺安努普利山", "rohRIUyUQHU"),
    ("北海道", "二世谷・留壽都", "新雪谷藻岩滑雪場", "鏡頭 1", "SxplboqEXb4"),
    ("北海道", "二世谷・留壽都", "新雪谷藻岩滑雪場", "鏡頭 2", "nZ0cCQpWPqk"),
    ("東北", "岩手", "安比高原滑雪場", "安比纜車山頂站", "G5w7mPr5ATg"),
    ("長野", "志賀・北志賀・野澤", "龍王滑雪公園", "滑雪場", "prhO6TI0MIc"),
    ("白馬", "白馬", "白馬岩岳山地度假村", "雪場", "ocZ1JFpZuaE"),
    ("白馬", "白馬", "白馬五龍滑雪場", "第 2 停車場", "SOUN3HgDiSU"),
    ("白馬", "白馬", "白馬五龍滑雪場", "Escal Plaza 入口", "A9Ppm0hZ9js"),
    ("白馬", "白馬", "白馬五龍滑雪場", "纜車登美站", "Bvd_ywu_GXo"),
    ("白馬", "白馬", "白馬47冬季運動公園", "滑雪場", "Qhwsztk9vVM"),
    ("新潟", "妙高・上越・糸魚川", "夏爾曼火打滑雪場", "中心小屋", "DqfAm-bWy7g"),
    ("新潟", "湯澤・南魚沼・魚沼", "八海山滑雪場", "纜車山頂站", "WMU0BXqXjuE"),
    ("山梨・北陸・東海", "岐阜", "高鷲雪上公園", "滑雪場", "Vf2IRm5JEWg"),
    ("山梨・北陸・東海", "岐阜", "Dynaland 滑雪場", "山麓", "QWE3L8TqpqA"),
    ("山梨・北陸・東海", "岐阜", "Dynaland 滑雪場", "下滑賽道", "ikfqLX7pPUc"),
    ("山梨・北陸・東海", "岐阜", "鷲岳滑雪場", "滑雪場", "FHA6fb8yGoI"),
]

# 檢查後確認失效、要排除的 YouTube 影片 / 頻道 id（由 tools/check_live.py 更新）
DEAD_FILE = os.path.join(ROOT, "tools", "dead.txt")


def get(path):
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, path.strip("/").replace("/", "_") + ".html")
    if os.path.exists(f):
        return open(f, encoding="utf-8").read()
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA, "Accept-Language": "zh-TW"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8")
    except Exception as e:  # 某些區域可能沒有頁面
        print(f"  ! {path}: {e}", file=sys.stderr)
        return ""
    open(f, "w", encoding="utf-8").write(body)
    time.sleep(0.5)
    return body


class Parser(HTMLParser):
    """擷取 <h1>、section.rc（雪場）、li.rc-tile（鏡頭）。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.h1 = ""
        self.cams = []
        self.resort = None
        self.tile = None
        self.cap = None  # 目前收集文字的欄位
        self.depth = 0
        self.tile_depth = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag not in ("img", "source", "br", "input", "meta", "link"):
            self.depth += 1
        if tag == "h1" and not self.h1:
            self.cap = "h1"
        if tag == "section" and "rc" in cls:
            self.resort = {"slug": a.get("id", ""), "name": ""}
        if self.resort is not None and tag == "a" and self.cap is None and not self.resort["name"] and self._in_h2:
            self.cap = "resort"
        if tag == "h2" and "rc-h" in cls:
            self._in_h2 = True
        if tag == "li" and "rc-tile" in cls and self.resort is not None:
            self.tile = {"slug": self.resort["slug"], "resort": self.resort["name"], "name": "", "embed": None, "img": None, "link": None}
            self.tile_depth = self.depth
        if self.tile is not None:
            if "data-embed" in a and not self.tile["embed"]:
                self.tile["embed"] = a["data-embed"]
            if tag == "img" and not self.tile["img"]:
                self.tile["img"] = a.get("src")
            if tag == "a" and (a.get("href") or "").startswith("http") and not self.tile["link"]:
                self.tile["link"] = a["href"]
            if tag == "p" and "rc-n" in cls:
                self.cap = "cam"

    _in_h2 = False

    def handle_endtag(self, tag):
        if tag == "h1" and self.cap == "h1":
            self.cap = None
        if tag == "a" and self.cap == "resort":
            self.cap = None
        if tag == "h2":
            self._in_h2 = False
        if tag == "p" and self.cap == "cam":
            self.cap = None
        if tag == "li" and self.tile is not None and self.depth == self.tile_depth:
            self.cams.append(self.tile)
            self.tile = None
        if tag not in ("img", "source", "br", "input", "meta", "link"):
            self.depth -= 1

    def handle_data(self, d):
        if self.cap == "h1":
            self.h1 += d
        elif self.cap == "resort":
            self.resort["name"] += d
        elif self.cap == "cam" and self.tile is not None:
            self.tile["name"] += d


def classify(t):
    """回傳網站用的欄位：t = yt / ch / frame / img"""
    e = t["embed"]
    if e:
        m = re.search(r"/embed/([A-Za-z0-9_-]{11})(?:[?&]|$)", e)
        if m and m.group(1) != "live_stream":
            return {"t": "yt", "id": m.group(1)}
        m = re.search(r"[?&]channel=(UC[A-Za-z0-9_-]{22})", e)
        if m:
            return {"t": "ch", "id": m.group(1)}
        return {"t": "frame", "u": e}
    if t["img"] and t["img"].startswith("http"):
        # 這兩種照片網址有防盜連（要對方網站的 Referer），網頁裡顯示不了，改成外部連結
        if "/app/show.php" in t["img"] or "/images/latest" in t["img"]:
            return {"t": "link", "u": t["link"] or t["img"]}
        return {"t": "img", "u": t["img"], "link": t["link"]}
    if t["link"]:
        return {"t": "link", "u": t["link"]}
    return None


def main():
    out, seen = [], set()
    for group, paths in GROUPS:
        for p in paths:
            body = get(f"/zh-hant/livecam/{p}/")
            if not body:
                continue
            ps = Parser()
            ps.feed(body)
            area = re.sub(r"的即時影像.*$", "", ps.h1.strip())
            n = 0
            for t in ps.cams:
                c = classify(t)
                if not c:
                    continue
                key = c.get("id") or c.get("u")
                if (t["slug"], key) in seen:
                    continue
                seen.add((t["slug"], key))
                row = {"g": group, "r": area, "s": t["resort"].strip(), "n": " ".join(t["name"].split()) or "鏡頭"}
                row.update({k: v for k, v in c.items() if v})
                out.append(row)
                n += 1
            print(f"{group:10} {area:16} {n}")

    # 合併 STEEP 額外鏡頭，插到同雪場的最後一支之後
    for g, r, s, n, vid in EXTRA:
        if any(x.get("id") == vid for x in out):
            continue
        row = {"g": g, "r": r, "s": s, "n": n, "t": "yt", "id": vid}
        idx = max([i for i, x in enumerate(out) if x["s"] == s] or [i for i, x in enumerate(out) if x["r"] == r] or [len(out) - 1])
        out.insert(idx + 1, row)

    repl_file = os.path.join(ROOT, "tools", "replace.json")
    if os.path.exists(repl_file):
        repl = json.load(open(repl_file))
        for x in out:
            if x.get("t") == "yt" and x["id"] in repl:
                x["id"] = repl[x["id"]]

    dead = set()
    if os.path.exists(DEAD_FILE):
        dead = {l.split()[0] for l in open(DEAD_FILE, encoding="utf-8") if l.strip() and not l.startswith("#")}
    before = len(out)
    out = [x for x in out if (x.get("id") or x.get("u")) not in dead]
    if dead:
        print(f"removed {before - len(out)} dead streams listed in tools/dead.txt")

    target = os.path.join(ROOT, "cams.js")
    if os.path.exists(target):
        prev = sum(1 for l in open(target, encoding="utf-8") if l.strip().startswith("{"))
        if prev and len(out) < prev * 0.7:
            print(f"ABORT: only {len(out)} cams vs {prev} before (< 70%); cams.js not changed (SNOLIO fetch failed?)")
            sys.exit(2)

    rows = ["  " + json.dumps(r, ensure_ascii=False) + "," for r in out]
    old_rows = [l for l in open(target, encoding="utf-8").read().splitlines() if l.startswith("  {")] if os.path.exists(target) else []
    if rows == old_rows:
        print(f"no change ({len(out)} cams); cams.js left as is")
        return
    today = time.strftime("%Y-%m-%d")
    js = ["// 日本滑雪場即時影像清單（由 tools/build_cams.py 產生）",
          f"// 來源：snolio.ski 繁中鏡頭頁 + steep.jp（{today} 擷取）",
          "// 欄位：g 大區、r 地區、s 雪場、n 鏡頭",
          "// t 類型：yt=YouTube 影片 id、ch=YouTube 頻道（播放頻道目前的直播）、frame=其他直播平台網址 u、img=定時更新照片網址 u（link 為官網）、link=外部連結 u",
          f'window.CAMS_UPDATED = "{today}";',
          "window.CAMS = ["]
    js += rows
    js.append("];")
    open(target, "w", encoding="utf-8").write("\n".join(js) + "\n")
    kinds = {}
    for r in out:
        kinds[r["t"]] = kinds.get(r["t"], 0) + 1
    print(f"total {len(out)} cams, {len({(r['s']) for r in out})} resorts, {kinds}")


if __name__ == "__main__":
    main()

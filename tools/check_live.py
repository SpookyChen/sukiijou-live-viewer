#!/usr/bin/env python3
"""檢查 cams.js 每支鏡頭目前能不能看，並幫失效的 YouTube 直播找替代。

用法：python3 tools/check_live.py && python3 tools/build_cams.py

- yt：影片頁 playabilityStatus 不是 OK 就算失效。失效時從影片頁找出頻道，
  若頻道 /live 目前有直播、且那支還沒在清單裡，就記成替代（tools/replace.json）。
  OK 但沒在直播的保留（多半是季節性停播）。
- ch：頻道 /live 頁沒有任何影片就算失效。
- frame / img：HTTP 狀態不是 2xx 就算失效。
- 被限流（429）、逾時這類暫時性錯誤不算失效，只在畫面上標「?」。

結果寫進 tools/dead.txt（失效）與 tools/replace.json（替代），build_cams.py 會讀取。
"""
import json, os, re, sys, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEAD = os.path.join(ROOT, "tools", "dead.txt")
REPL = os.path.join(ROOT, "tools", "replace.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131 Safari/537.36"
GAP = 1.2  # 兩次 YouTube 請求之間的秒數，避免被限流


class Transient(Exception):
    pass


def fetch(url, n=None):
    for wait in (0, 20, 60):
        time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.status, r.read(n).decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                continue
            return e.code, ""
        except Exception as e:
            last = e
            continue
    raise Transient("rate limited / timeout")


BOT_CHECK = re.compile(r"confirm you.{0,20}not a bot|unusual traffic|consent\.youtube\.com", re.I)
# 單次新增失效超過這個比例（或數量）就視為檢查環境出問題（例如被 YouTube 當成機器人），整批不寫入
MAX_NEW_DEAD_RATIO = 0.15
MAX_NEW_DEAD = 25


def yt_page(path):
    time.sleep(GAP)
    h = fetch("https://www.youtube.com/" + path)[1]
    if BOT_CHECK.search(h):
        raise Transient("YouTube bot check / consent page")
    return h


def load():
    src = open(os.path.join(ROOT, "cams.js"), encoding="utf-8").read()
    return [json.loads(l.strip().rstrip(",")) for l in src.splitlines() if l.strip().startswith("{")]


def main():
    cams = load()
    known = {c.get("id") for c in cams}
    old_dead = open(DEAD, encoding="utf-8").read().splitlines() if os.path.exists(DEAD) else ["# 失效鏡頭（tools/check_live.py 產生）"]
    dead_keys = {l.split()[0] for l in old_dead if l.strip() and not l.startswith("#")}
    repl = json.load(open(REPL)) if os.path.exists(REPL) else {}
    new_dead, counts = [], {"ok": 0, "live": 0, "dead": 0, "unknown": 0, "replaced": 0}

    for c in cams:
        key = c.get("id") or c.get("u")
        label = f"{c['t']:5} {c['s']} / {c['n']}"
        try:
            if c["t"] == "yt":
                h = yt_page(f"watch?v={c['id']}")
                st = (re.search(r'"playabilityStatus":\{"status":"([A-Z_]+)"', h) or [None, "?"])[1]
                live = '"isLiveNow":true' in h
                if st == "OK":
                    counts["ok"] += 1; counts["live"] += live
                    print(f"OK  {label}  live={live}")
                    continue
                note = st
                ch = re.search(r'"(?:externalChannelId|channelId)":"(UC[A-Za-z0-9_-]{22})"', h)
                if ch:
                    lh = yt_page(f"channel/{ch.group(1)}/live")
                    v = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', lh)
                    if v and '"isLiveNow":true' in lh and v.group(1) not in known:
                        repl[c["id"]] = v.group(1); known.add(v.group(1))
                        counts["replaced"] += 1; counts["live"] += 1
                        print(f"NEW {label}  {c['id']} -> {v.group(1)}")
                        continue
                    note += f" (channel {ch.group(1)} has no new live)"
            elif c["t"] == "ch":
                h = yt_page(f"channel/{c['id']}/live")
                live = '"isLiveNow":true' in h
                if re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', h):
                    counts["ok"] += 1; counts["live"] += live
                    print(f"OK  {label}  live={live}")
                    continue
                note = "channel has no stream"
            else:
                st, _ = fetch(c["u"], 2048)
                if 200 <= st < 300:
                    counts["ok"] += 1
                    print(f"OK  {label}")
                    continue
                note = f"HTTP {st}"
        except Transient as e:
            counts["unknown"] += 1
            print(f"?   {label}  {e}")
            continue
        counts["dead"] += 1
        print(f"XX  {label}  {note}")
        if key not in dead_keys:
            new_dead.append(f"{key}  # {c['s']} / {c['n']}  {note}")
        sys.stdout.flush()

    print(f"\n{len(cams)} checked: {counts}, newly dead: {len(new_dead)}")
    limit = min(MAX_NEW_DEAD, int(len(cams) * MAX_NEW_DEAD_RATIO))
    if len(new_dead) > limit:
        print(f"ABORT: {len(new_dead)} newly dead > limit {limit}; nothing written (likely blocked or network issue)")
        sys.exit(2)
    if counts["unknown"] > len(cams) * 0.5:
        print(f"ABORT: {counts['unknown']} unknown (> 50%); nothing written")
        sys.exit(3)
    open(DEAD, "w", encoding="utf-8").write("\n".join(old_dead + new_dead) + "\n")
    json.dump(repl, open(REPL, "w"), indent=1)


if __name__ == "__main__":
    main()

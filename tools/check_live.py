#!/usr/bin/env python3
"""檢查 cams.js 每支鏡頭目前能不能看，並幫失效的 YouTube 直播找替代。

用法：
  YOUTUBE_API_KEY=... python3 tools/check_live.py && python3 tools/build_cams.py
  python3 tools/check_live.py --force     # 手動執行時略過「失效太多就中止」的保護

YouTube 有兩種檢查方式：
- 有環境變數 YOUTUBE_API_KEY：用 YouTube Data API v3（快、不會被當成機器人，GitHub Actions 用這個）。
  每次執行約用 30 單位額度（免費額度每天 10,000）。
- 沒有：抓公開網頁（慢，YouTube 限流嚴重；在 GitHub 的伺服器上會被擋，只適合在自己電腦跑）。

判斷規則：
- yt：影片不存在、私人、不可內嵌、或直播已結束 → 失效。失效時查同頻道目前有沒有新的直播，
  有就記成替代（tools/replace.json）。即將開播或正常影片保留。
- ch：頻道找不到 → 失效；頻道存在但目前沒在直播 → 保留（多半是季節性停播）。
- frame / img / link：HTTP 狀態不是 2xx → 失效。
- 被限流、逾時、機器人驗證這類暫時性錯誤不算失效，標「?」。

結果寫進 tools/dead.txt（失效）與 tools/replace.json（替代），build_cams.py 會讀取。
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEAD = os.path.join(ROOT, "tools", "dead.txt")
REPL = os.path.join(ROOT, "tools", "replace.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131 Safari/537.36"
GAP = 1.2  # 抓網頁模式：兩次 YouTube 請求之間的秒數，避免被限流
# 單次新增失效超過這個比例（或數量）就視為檢查環境出問題，整批不寫入（--force 可略過）
MAX_NEW_DEAD_RATIO = 0.15
MAX_NEW_DEAD = 25
BOT_CHECK = re.compile(r"confirm you.{0,20}not a bot|unusual traffic|consent\.youtube\.com", re.I)


class Transient(Exception):
    """暫時性錯誤：這支標成未知，不算失效。"""


class Fatal(Exception):
    """整體設定錯誤（API key 無效、額度用完）：整批中止。"""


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
        except Exception:
            continue
    raise Transient("rate limited / timeout")


# ---------- YouTube：Data API 模式 ----------
class ApiYT:
    name = "YouTube Data API"
    BASE = "https://www.googleapis.com/youtube/v3/"

    def __init__(self, key):
        self.key, self.videos, self.units = key, {}, 0

    def api(self, endpoint, **params):
        params["key"] = self.key
        url = self.BASE + endpoint + "?" + urllib.parse.urlencode(params)
        for wait in (0, 5, 20):
            time.sleep(wait)
            try:
                with urllib.request.urlopen(url, timeout=25) as r:
                    self.units += 1
                    return json.load(r)
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "ignore")
                reason = (re.search(r'"reason":\s*"([^"]+)"', body) or [None, ""])[1]
                if reason in ("quotaExceeded", "dailyLimitExceeded", "keyInvalid", "accessNotConfigured", "forbidden", "ipRefererBlocked") or e.code in (400, 401):
                    # 不印出網址，避免把 key 寫進 log
                    raise Fatal(f"YouTube API {e.code} {reason or 'error'}")
                if e.code == 404:
                    return None
                continue
            except Exception:
                continue
        raise Transient("YouTube API timeout")

    def load_videos(self, ids):
        ids = [i for i in dict.fromkeys(ids) if i not in self.videos]
        for i in range(0, len(ids), 50):
            chunk = ids[i:i + 50]
            data = self.api("videos", part="snippet,status,liveStreamingDetails", id=",".join(chunk), maxResults=50) or {}
            for it in data.get("items", []):
                self.videos[it["id"]] = it
            for vid in chunk:
                self.videos.setdefault(vid, None)

    def video(self, vid):
        """回傳 (狀態, 說明, 頻道)：狀態是 live / idle / dead"""
        self.load_videos([vid])
        v = self.videos.get(vid)
        if not v:
            return "dead", "not found or private", None
        sn, st, ls = v.get("snippet", {}), v.get("status", {}), v.get("liveStreamingDetails", {})
        ch = sn.get("channelId")
        if st.get("privacyStatus") == "private":
            return "dead", "private", ch
        if st.get("embeddable") is False:
            return "dead", "not embeddable", ch
        if sn.get("liveBroadcastContent") == "live":
            return "live", "", ch
        if sn.get("liveBroadcastContent") == "upcoming":
            return "idle", "upcoming", ch
        if ls.get("actualEndTime"):
            return "dead", "stream ended " + ls["actualEndTime"][:10], ch
        return "idle", "not a live stream", ch

    def channel_live(self, ch):
        """回傳 (頻道存在, 目前直播中的影片 id 或 None)。直播會出現在頻道的上傳清單（UU…）。"""
        data = self.api("playlistItems", part="contentDetails", playlistId="UU" + ch[2:], maxResults=15)
        if data is None:
            return False, None
        ids = [it["contentDetails"]["videoId"] for it in data.get("items", [])]
        self.load_videos(ids)
        for vid in ids:
            v = self.videos.get(vid)
            if v and v["snippet"].get("liveBroadcastContent") == "live" and v["status"].get("embeddable", True):
                return True, vid
        return True, None


# ---------- YouTube：抓網頁模式 ----------
class ScrapeYT:
    name = "YouTube 網頁"
    units = 0

    def page(self, path):
        time.sleep(GAP)
        h = fetch("https://www.youtube.com/" + path)[1]
        if BOT_CHECK.search(h):
            raise Transient("YouTube bot check / consent page")
        return h

    def load_videos(self, ids):
        pass

    def video(self, vid):
        h = self.page(f"watch?v={vid}")
        st = (re.search(r'"playabilityStatus":\{"status":"([A-Z_]+)"', h) or [None, "?"])[1]
        ch = (re.search(r'"(?:externalChannelId|channelId)":"(UC[A-Za-z0-9_-]{22})"', h) or [None, None])[1]
        if st != "OK":
            return "dead", st, ch
        return ("live" if '"isLiveNow":true' in h else "idle"), "", ch

    def channel_live(self, ch):
        h = self.page(f"channel/{ch}/live")
        v = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', h)
        if not v:
            return False, None
        return True, (v.group(1) if '"isLiveNow":true' in h else None)


def load():
    src = open(os.path.join(ROOT, "cams.js"), encoding="utf-8").read()
    return [json.loads(l.strip().rstrip(",")) for l in src.splitlines() if l.strip().startswith("{")]


def main():
    force = "--force" in sys.argv
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    yt = ApiYT(key) if key else ScrapeYT()
    print(f"YouTube 檢查方式：{yt.name}")

    cams = load()
    known = {c.get("id") for c in cams}
    old_dead = open(DEAD, encoding="utf-8").read().splitlines() if os.path.exists(DEAD) else ["# 失效鏡頭（tools/check_live.py 產生）"]
    dead_keys = {l.split()[0] for l in old_dead if l.strip() and not l.startswith("#")}
    repl = json.load(open(REPL)) if os.path.exists(REPL) else {}
    new_dead, counts = [], {"ok": 0, "live": 0, "dead": 0, "unknown": 0, "replaced": 0}

    try:
        yt.load_videos([c["id"] for c in cams if c["t"] == "yt"])
    except Transient:
        pass
    except Fatal as e:
        print(f"ABORT: {e}; nothing written")
        sys.exit(4)

    for c in cams:
        key_ = c.get("id") or c.get("u")
        label = f"{c['t']:5} {c['s']} / {c['n']}"
        try:
            if c["t"] == "yt":
                state, note, ch = yt.video(c["id"])
                if state != "dead":
                    counts["ok"] += 1; counts["live"] += state == "live"
                    print(f"OK  {label}  {state} {note}".rstrip())
                    continue
                if ch:
                    _, vid = yt.channel_live(ch)
                    if vid and vid not in known:
                        repl[c["id"]] = vid; known.add(vid)
                        counts["replaced"] += 1; counts["live"] += 1
                        print(f"NEW {label}  {c['id']} -> {vid}  ({note})")
                        continue
                    note += f" (channel {ch} has no new live)"
            elif c["t"] == "ch":
                exists, vid = yt.channel_live(c["id"])
                if exists:
                    counts["ok"] += 1; counts["live"] += bool(vid)
                    print(f"OK  {label}  {'live' if vid else 'idle'}")
                    continue
                note = "channel not found"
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
        except Fatal as e:
            print(f"ABORT: {e}; nothing written")
            sys.exit(4)
        counts["dead"] += 1
        print(f"XX  {label}  {note}")
        if key_ not in dead_keys:
            new_dead.append(f"{key_}  # {c['s']} / {c['n']}  {note}")
        sys.stdout.flush()

    print(f"\n{len(cams)} checked: {counts}, newly dead: {len(new_dead)}, API units: {yt.units}")
    limit = min(MAX_NEW_DEAD, int(len(cams) * MAX_NEW_DEAD_RATIO))
    if len(new_dead) > limit and not force:
        print(f"ABORT: {len(new_dead)} newly dead > limit {limit}; nothing written (run with --force if expected)")
        sys.exit(2)
    if counts["unknown"] > len(cams) * 0.5 and not force:
        print(f"ABORT: {counts['unknown']} unknown (> 50%); nothing written")
        sys.exit(3)
    open(DEAD, "w", encoding="utf-8").write("\n".join(old_dead + new_dead) + "\n")
    json.dump(repl, open(REPL, "w"), indent=1)


if __name__ == "__main__":
    main()

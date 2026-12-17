# 日本雪場即時影像

一頁看日本各地滑雪場的即時攝影機：YouTube 直播、雪場直播平台、定時更新照片，以及官網外部連結。

**網站：** https://spookychen.github.io/sukiijou-live-viewer/

## 功能

- 依大區（北海道、東北、白馬、長野、新潟…）與類型（直播／定時照片／外部連結）篩選，可搜尋雪場名稱
- 縮圖先顯示即時畫面，點了才載入播放器；「全部播放」靜音同時播放前 12 支直播
- 收藏常看的鏡頭（存在瀏覽器裡）、放大觀看並用方向鍵切換
- 定時照片每分鐘自動更新

## 檔案

| 檔案 | 用途 |
| --- | --- |
| `index.html` | 網頁本體 |
| `cams.js` | 鏡頭清單（由腳本產生） |
| `tools/build_cams.py` | 從 SNOLIO 抓鏡頭、合併 STEEP 額外鏡頭，產生 `cams.js` |
| `tools/check_live.py` | 檢查每支鏡頭是否還能看；失效的寫入 `tools/dead.txt`，YouTube 直播換新 ID 的寫入 `tools/replace.json` |

## 更新清單

### 自動（GitHub Actions）

`.github/workflows/update-cams.yml` 每天 06:00（日本時間）自動跑一次：重抓 SNOLIO、檢查每支鏡頭、重建 `cams.js`，清單有變動才 commit，GitHub Pages 隨後自動更新。也可以到 repo 的 **Actions → 更新鏡頭清單 → Run workflow** 手動執行。每次的檢查結果會顯示在該次執行的摘要頁。

YouTube 鏡頭用 **YouTube Data API v3** 檢查，需要在 repo 的 Settings → Secrets and variables → Actions 設定 `YOUTUBE_API_KEY`（每次約用 30 單位，免費額度每天 10,000）。沒有設定的話會退回抓網頁，但 GitHub 的伺服器會被 YouTube 當成機器人擋下，YouTube 鏡頭只會被標成「未知」。在自己電腦上也可以用同一組 key：`YOUTUBE_API_KEY=... python3 tools/check_live.py`。

保護機制：
- 偵測到 YouTube 機器人驗證頁、或單次新增失效超過 15%（最多 25 支）、或超過一半鏡頭查不到時，檢查結果整批不寫入。
- SNOLIO 抓到的鏡頭少於原本的 70% 時，不覆蓋 `cams.js`。

### 手動

雪場直播常常重開、換影片 ID，也可以在本機手動更新：

```bash
rm -rf tools/.cache                 # 重抓 SNOLIO 最新頁面
python3 tools/build_cams.py         # 產生 cams.js
python3 tools/check_live.py         # 檢查（有 YOUTUBE_API_KEY 幾秒鐘；沒有的話抓網頁，約 30–60 分鐘）
python3 tools/build_cams.py         # 套用檢查結果
git commit -am "更新鏡頭清單" && git push
```

只用 Python 標準函式庫，不需要安裝套件。

本機預覽（直接開 `index.html` 的話 YouTube 可能無法播放）：

```bash
python3 -m http.server 8765
```

## 來源與版權

鏡頭清單整理自 [SNOLIO](https://snolio.ski/zh-hant/livecam/) 與 [STEEP](https://steep.jp/en/livecam/)。所有影像都是各滑雪場或其合作平台公開提供的官方直播與照片，本站只做內嵌與連結，版權屬原提供者所有。

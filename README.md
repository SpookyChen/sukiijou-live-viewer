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

雪場直播常常重開、換影片 ID，建議雪季中每隔一陣子更新一次：

```bash
rm -rf tools/.cache                 # 重抓 SNOLIO 最新頁面
python3 tools/build_cams.py         # 產生 cams.js
python3 tools/check_live.py         # 檢查（YouTube 有限流，全部跑完約 30–60 分鐘）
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

# 長片製作規格（安合惜福長照活動室）

每支影片 = 一個 `specs/YYYYMMDD_英文短名.py`（日期＝公開日）。引擎 `engine.py` 負責畫面、音樂、字幕、章節、縮圖。
照抄 `specs/20261218_chair_warmup.py`（動作類）、`specs/20261219_proverb_quiz.py`（題目類）的寫法；`_demo_all_types.py` 有每種題型和節奏場景的最小範例。

## 流程
1. `pip install --break-system-packages cairocffi cairosvg`（圖庫第一次會自動用 npm 下載）。
2. 在 `longform/` 寫 spec。
3. `python3 engine.py batch specs/X.py`：印出幾段旁白文字（每段最多 12 句，句間有 `<break time="2s"/>`）。每一段原文照貼，呼叫一次語音工具。
4. `python3 engine.py split specs/X.py 段號 檔案.wav`：自動切回一句一檔。顯示「切點不可靠」就重錄那一段；還是不行才用 `lines`＋`add KEY 檔案.wav` 逐句處理。「長度異常」的句子要重錄。
5. `N=80 python3 engine.py stills specs/X.py s.png` 看總覽圖；有疑問用 `still specs/X.py 秒數 o.png`。
6. `mkdir -p out && python3 engine.py render specs/X.py out/X.mp4`（約 4–5 分鐘，前景執行、timeout 600000）。同時產生 .zh-TW.srt 和 .chapters.txt。
7. `python3 engine.py thumb specs/X.py out/X_cover.png`（1280x720）。
8. 從成片抽 12 格拼圖看過再上傳。

## spec 欄位
模組層：`BPM`（動作類 76–88、題目類 72–80、節奏類 84–96）、`SEED`（每支不同，音樂才不同）、`MOOD` bright/calm/retro、`THEME` morning/mint/pink/night、`TAG` 右上標籤、
`THUMB`（封面兼片頭，見下）、`SCENES=[...]`。
每個場景可加 `chapter='章節名'`（第一個場景一定要有）。
- `title`：say
- `info`：title, items=[(圖示, 14 字內)]（3–5 項）, say, move, who, wheel
- `move`：move, title(7字內), sub(14字內), say=[說明], reps, sets(1或2), cheer=[每組一句], easy_tip, safe, who2, easy(輕鬆版縮小比例 0–0.6)
  move 可用：breathe raise_both shrug shoulder_roll head_turn head_tilt open_chest side_reach side_open big_clap clap march knee_tap legs_open jack grip pat_arms push row toe_up heel_up leg_ext knee_up_side
  冬至系列（帶道具）：rub_hands sleeves knead stretch_dough roll_ball toss stir scoop march_carry heel_tap serve blow；道具在 PROPS 對應，桌子、鍋子、碗會自動畫上
  要新動作就在 MOVES 加關鍵姿勢（先用 still 看過）。
- `rhythm`：pattern=8 個（拍手 拍腿 摸肩 舉高 握拳 踏腳 揮手 休息）, loops=8–16, cheer={第幾輪: 一句}, title, sub, say
- `quiz`：type 有 text（clues 用全形＿當空格, blank, pic, hint；沒有空格就是猜謎, 用 answer）／odd／count（grid, target）／pattern（row, answer_pic, options, correct）／memory（items, missing, answer, say, say2, show）／choice（pics, question, options, correct）。共同欄位 title, say, reveal, think（10–13 秒）
- `outro`：say

## 封面（最重要：縮到手機大小也要一眼看懂「這是什麼、裡面有什麼」）
`THUMB=dict(lines=[主標兩行，每行 2–4 字], badge='一句話說內容，9 字內', chips=[(圖示,'片長'),(圖示,'數量'),(圖示,'特色'),(圖示,'適合誰')], …)`，右半邊二選一：
- 動作／節奏類用 `cards`：4 張 `('move', 動作名, '2–4 字標籤')` 或 `('pic', 圖示, '標籤')`，放影片裡真的有的內容。
- 題目類用 `sample=dict(lines=['題目第一行','第二行含＿'], note='猜得到嗎？')`，放影片裡最好懂的一題（不要露出答案），再給 `who`；或用 4 張 `pic` 卡。算錢類可用 `sample=dict(pics=[(圖示,'25 元'),(圖示,'20 元')], lines=['共＿元'], note=…)`。
chips 每個 5 字內，片長要和成片一致（輸出後核對再出圖）。每支的主標、卡片、題目都要不同。出圖後要看原尺寸，也要縮到 240x135 看一次：主標和右側內容都要讀得懂。

## 內容標準
- 片長：動作／節奏類 10–13 分，題目類 8–12 分；絕對不超過 14 分 30 秒，檔案小於 90 MB。
- 動作安全：全程坐姿；開頭有安全說明（椅子穩、輪椅煞車、會痛頭暈就停）；中場喝水休息；每個動作都有 easy_tip 和 safe；不仰頭、不繞頸、不站立、不憋氣、不彎腰撿東西。不宣稱療效（不可寫預防失智、治療、降血壓等）。
- 每支要有「只有我們才有」的內容：帶活動的小訣竅、可以跟長輩聊的話題、台灣生活情境（菜市場、廟口、柑仔店、節氣）。同系列的動作、題目、說法、順序、主題色每次都要換，不可只換字重出。
- 題目答案要正確且唯一，不確定就用 WebSearch 查證或換題。避開生死、政治、宗教爭議、會讓長輩難過的題目。不和 log.csv、舊 specs 重複。
- 旁白：口語、每句 45 字內；數字寫國字；避開罕用字與容易唸錯的多音字。價錢前面不要接「一」字（「一把二十元」會聽成「一百二十元」）。不用有著作權的歌詞、詩或歌曲旋律，可以提歌名。
- 畫面、旁白、標題、說明、標籤不出現製作工具名稱；也不要寫「真人拍攝」「親自錄製」這類不實的話。
- 不出現真實長輩的照片或個資。

## 已知狀況
- 上傳工具單檔上限 100 MB；YouTube 會限制短時間內換縮圖的次數，失敗就隔一會兒重試一次。
- 影片檔只放在 `longform-video` 分支（每次覆蓋成單一 commit，避免 main 變肥），main 只放程式、spec、log。

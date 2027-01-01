# Local LLM Agent

在單機上以 9B 模型運作的 agent 實驗專案，用來探討本地部署的語言模型在**對話、檢索增強、程式生成與長期記憶**上能做到的程度。

- 模型：Ollama + `qwen3.5:9b`，完全在本機推論，不呼叫雲端 API
- 硬體：RTX 5060 Laptop（8GB VRAM）
- 介面：PyQt6 桌面程式

> 程式生成功能目前關閉（`features.json` 的 `coding`）。文中的題庫分數與實驗觀察，是用先前的 `qwen2.5-coder:7b-instruct` 與 RTX 4070 Laptop 得到的，換成目前的模型後尚未重新測量。

---

## 系統架構

```mermaid
flowchart TB
    UI[桌面介面<br/>desktop_pet.py] --> Router{路由<br/>app/agent/pre_think.py}
    Router -->|對話| Chat[對話流程]
    Router -.->|程式任務（目前關閉）| Code[程式生成管線<br/>app/agent/main.py]

    Chat --> KB[(本地知識庫)]
    Chat --> Web[網路搜尋<br/>app/kb/web_search.py]
    Web --> Ingest[過濾與入庫<br/>app/kb/kb_ingest.py]
    Ingest --> KB
    KB --> Vec[向量檢索<br/>app/kb/retriever.py / app/kb/vector_db.py]
    Vec --> Chat

    Code -.->|目前停用| Sol[(解法庫<br/>app/agent/solutions.py)]
    Code -.->|目前停用| Les[(經驗庫<br/>app/agent/lessons.py)]

    Sched[排程器] --> Learn[定時學習<br/>app/kb/learn_kb.py]
    Sched --> Auto[自主決策<br/>app/life/autonomy.py]
    Sched --> Brief[每日摘要<br/>app/life/briefing.py]
    Sched --> Mem[記憶整理<br/>app/life/diary.py]
    Learn --> Web
    Log[(對話紀錄<br/>app/life/chat_log.py)] --> Mem
    Log --> UI
```

系統分成四層：

| 層 | 模組 | 職責 |
|---|---|---|
| **介面與排程** | `desktop_pet.py` | PyQt6 介面、計時器排程；所有耗時工作都放在 `QThread` 背景執行，不阻塞介面 |
| **路由** | `app/agent/pre_think.py` | 判斷輸入是對話還是程式任務；對話時決定是否需要查本地知識庫或上網 |
| **能力** | `app/agent/main.py`、`app/kb/web_search.py`、`app/kb/retriever.py` 等 | 檢索、網路搜尋、程式生成（目前關閉） |
| **資料** | 知識庫、向量庫、對話紀錄、解法庫 | 全部存成本地檔案（Markdown / JSON Lines / 向量索引） |

---

## 主要流程

### 1. 對話與檢索增強（RAG）

1. `app/agent/pre_think.py` 判斷是否需要外部資料。
2. 需要時，`app/kb/web_search.py` 透過 Google News RSS 找新聞，依序用 requests、trafilatura、Playwright 擷取正文（前一種失敗才換下一種）。
3. `app/kb/kb_ingest.py` 過濾無效來源、要求有日期、依網址與內容指紋去重，寫入 `knowledge/web/`。
4. `app/kb/retriever.py` 以 `paraphrase-multilingual-MiniLM-L12-v2` 建立向量索引，只重算新增或變動的區塊。
5. 檢索結果整理成證據卡（`app/kb/news_evidence.py`）放進提示詞，由模型回答。

### 2. 程式生成管線（目前關閉）

關閉時，路由判斷為程式任務的輸入只會回覆「功能目前關閉」；把 `features.json` 的 `coding` 改成 `true` 即可開啟。

`app/agent/main.py` 把一個程式任務拆給多個角色依序處理：

| 角色 | 工作 |
|---|---|
| 規格 | 拆解題目，寫出規則與輸入輸出範例 |
| 實作 | 多次取樣產生程式，以範例測試挑出最好的版本 |
| 除錯 | 測試失敗時診斷原因並修正 |
| 測試、審查 | 另外產生測試案例，與實作結果不一致的會被捨棄 |

管線另外會參考**底稿庫**（相似函式的參考）。每個機制都有觸發與成效的計數，用固定的題庫跑分，**沒有效果的機制就移除或停用**。

**解法庫**（`app/agent/solutions.py`，重複使用驗證過的解法）與**經驗庫**（`app/agent/lessons.py`，使用者寫下的規則）已經實作，但**目前停用**：在題庫上測試都沒有帶來明顯的改善，而目前還無法分辨原因是當時 7B 模型的能力限制，還是機制本身的設計問題（例如檢索到的解法或規則，模型未必能正確套用）。要釐清這點，需要換用更大的模型，在同一個題庫上比較有無這兩個機制的差異。

### 3. 定時學習與知識管理

- `app/kb/learn_kb.py`：每小時輪流查詢 `topics.json` 的主題，另外追蹤對話中查過的話題；新文章存在 `auto_*.md`，14 天後自動清除。
- `app/kb/kb_classify.py`、`app/kb/proactive_kb.py`：把文章歸類到主題檔，分類結果需經使用者確認才寫入。
- `app/life/briefing.py`：每天整理過去 24 小時的新文章，依與近期對話的相關度排序。

### 4. 長期記憶

- `app/life/chat_log.py`：對話以 JSON Lines 按日存檔（保留 90 天），重新啟動時還原當日上下文。
- `app/life/diary.py`：每天把當天的對話、任務結果與學到的文章整理成摘要，並萃取「自我描述」寫入 `persona.txt`，下次對話時放進系統提示詞。
- `app/life/autonomy.py`：閒置時讓模型從固定的行動清單中選擇下一步（檢索、整理筆記、主動通知、閒置），由程式驗證並執行。
- `app/life/proactive_talk.py`：主動通知的規則（冷卻時間、使用者未回覆時不再發送、使用者剛互動過時不打擾）。

---

## 設計原則

**程式負責確定性的工作，模型只做範圍很窄的任務。**

先前實驗使用的 7B 模型，最常見的問題是改寫事實、格式不穩、指令過長時理解錯誤，因此：

1. **事實不經過模型**：摘要與筆記中的標題、內容摘錄、連結都由程式直接引用原文，模型只產生評論或開場等非事實內容。
2. **模型輸出一律驗證**：檢查格式、語言（簡體字）、長度與空泛用語；不合格就換取樣溫度重試一次，仍不合格就捨棄。
3. **模型只能從封閉清單中選擇**：例如自主決策只能選既定的行動，不能產生任意指令。
4. **以數據決定取捨**：程式生成管線用固定的題庫（14 題 × 3 次）評估，每項改動都要比較前後的分數。

---

## 實驗觀察

以下結果來自先前的 7B 模型與舊電腦。

- **程式生成的上限**：管線最佳結果為 42 次中失敗 3 次；之後新增的機制都無法再穩定提升，顯示瓶頸在模型本身而非流程設計。
- **事實改寫是最大的風險**：模型摘要新聞時曾把數字的意義寫反，因此改成事實一律引用原文。
- **開放式決策能力有限**：讓模型自由選擇下一步時，選擇往往單調且重複；任務越具體（例如附上輸入輸出範例），表現越穩定。
- **部署的困難多半在環境**：GPU 驅動版本不足時 Ollama 會靜默改用 CPU；長時間高負載會影響筆電的周邊裝置穩定性，因此需要限制背景任務的頻率。

---

## 執行環境

- Windows、Python 3.11，用 [uv](https://docs.astral.sh/uv/) 管理環境，套件清單在 `pyproject.toml`
- [Ollama](https://ollama.com/)

```powershell
uv sync
uv run playwright install chromium
ollama pull qwen3.5:9b
uv run python desktop_pet.py
```

不載入模型，只看動作或小房間：

```powershell
uv run python -m app.body.pet_motion
uv run python -m app.body.room_window
```

### Windows 部署注意事項

| 狀況 | 處理方式 |
|---|---|
| Ollama 使用 CPU 而非 GPU | NVIDIA 驅動需 ≥ 551.61；更新後重新啟動 Ollama，以 `ollama ps` 確認 |

---

## 資料與隱私

對話紀錄、記憶、知識庫、產生的程式都只存在本機，不納入版本控制（見 `.gitignore`）。

# 桌寵 agent 專案：工作規則

> 這份是「怎麼做、要遵守什麼」。目前正在做的功能規格在 `docs/room_spec.md`，進度與決策紀錄在 `docs/devlog.md`。
> **開始任何工作前，先讀這三份文件（devlog 讀最上面幾筆）。**

## 專案簡介
- 本機執行的 AI 桌寵：PyQt6 桌面程式，背後用 Ollama 跑本地模型（名稱在 `app/agent/main.py` 的 `MODEL_NAME`），有聊天、寫程式（CodeAgent，目前用 `features.json` 關閉）、RAG 知識庫、自主學習、每日簡報、日記等功能。
- 角色是一隻原創的像素風「社恐幽靈」：怕人、游標靠近會躲，沒人理才偷偷跟著游標。
- 這是我的作品集之一，**每個部分我都要看得懂、講得出來**。

## 工作方式（最重要）
- 一律用**繁體中文**回覆。
- 動手改之前：
  1. 用白話說明要改什麼、為什麼。
  2. 回答三個問題：**有沒有寫死？會不會讓原本對的變錯？要怎麼驗證？**
  3. **等我同意才改**。
- **一次只改一件事**，我確認後才做下一件。
- 用數據判斷；不確定就說不確定，不要猜。硬體、驅動相關的問題尤其不要猜。
- 新概念先用簡單例子解釋。

## 執行環境
- Windows、PowerShell、uv 環境 `.venv`（Python 3.11）。套件清單在 `pyproject.toml`，換電腦時用 `uv sync` 重建。
- 專案資料夾：`desktop_pet.py` 所在的資料夾，**一定要在這個資料夾裡執行**（程式用相對路徑找素材和設定）。
- 啟動桌寵：`uv run python desktop_pet.py`；只看幽靈動作：`uv run python -m app.body.pet_motion`；只看小房間：`uv run python -m app.body.room_window`。

## 現有架構（改之前先讀相關檔案）
| 檔案 | 負責 |
|---|---|
| `desktop_pet.py` | 主程式：桌寵視窗、聊天對話框、右鍵選單、各種背景工作執行緒（聊天、學習、日記、簡報、自主時間） |
| `app/agent/` | `main.py`：CodeAgent 與 `call_llm`（呼叫 Ollama）；`pre_think.py`：判斷是聊天還是寫程式；其他是寫程式用的工具 |
| `app/kb/` | 知識庫與上網查資料：`web_search.py` 搜尋、`kb_ingest.py` 過濾入庫、`kb_classify.py` 分類、`learn_kb.py` 自主學習、`retriever.py` 和 `vector_db.py` 向量檢索 |
| `app/life/` | `autonomy.py`、`briefing.py`、`diary.py`、`proactive_talk.py`、`chat_log.py`：自主時間、每日簡報、日記、主動說話、對話紀錄 |
| `app/body/pet_motion.py` | 幽靈的動作：`MotionBrain`（純邏輯，不用 Qt）決定狀態與移動；`PetMotion`（Qt）播動畫、移動視窗、假資料夾 |
| `app/body/room_*.py` | 小房間：`room_brain.py` 行為、`room_life.py` 成長、`room_trip.py` 出門與回家、`room_window.py` 視窗、`room_config.py` 和 `room_geometry.py` 設定與座標 |
| `app/features.py`、`features.json` | 功能開關（`coding`：寫程式功能） |
| `app/paths.py` | 專案資料夾的位置 |
| `pet_motion.json`、`room.json` | 動作、小房間的所有數字（速度、距離、時間、機率） |
| `sprites/ghost/`、`sprites/room/` | 幽靈與房間素材，由 `make_ghost.py`、`make_room.py` 用程式畫出來；`anims.json` 記每格毫秒數 |
| `tools/` | 桌寵本身用不到的工具：`run_batch.py` 跑題庫、`vdb_demo.py` 測試向量庫 |

- 要找專案裡的檔案，一律用 `app/paths.py` 的 `ROOT`，**不要用程式自己的位置（`__file__`）去算**，否則程式一搬動，就會在別的地方另建一份資料。
- 桌寵用 `current_activity()` 回報目前在做什麼（`task`、`chat`、`learn`、`diary`、`briefing`、`autonomy`、`talk` 或 `None`）。新功能要知道她在做什麼，**一律讀這個，不要去改背景工作的程式**。

## 設計原則
- **不要寫死**：尺寸、位置、時間、機率、顏色、路徑都放設定檔（JSON），程式從設定檔讀；設定檔缺欄位要用預設值補，舊設定檔不能壞。
- **邏輯和畫面分開**：像 `MotionBrain` 一樣，決定「要做什麼」的邏輯寫成不用 Qt 的純 Python 類別，才能單獨模擬驗證。
- **新功能要能單獨執行**：像 `uv run python -m app.body.pet_motion` 一樣，提供不載入模型的測試模式，讓我先看效果。
- **素材用程式畫**：像 `make_ghost.py` 一樣用程式產生像素圖，風格（調色盤、描邊顏色、比例）要和幽靈一致，而且必須是原創，不能模仿任何現有作品或角色。
- **讀不到素材就退回舊行為**，不能讓整隻桌寵壞掉。

## 安全與隱私（絕對不能違反）
- **不碰真正的檔案系統**：桌寵的「偷資料夾」只是畫面上的假圖示。除了桌寵自己的資料夾，不讀、不改、不移動、不刪除使用者電腦上的任何檔案。
- 以下是私人資料，**絕不能推上 GitHub**，也不要在回覆裡大段貼出內容：`.agent_memory/`、`diary/`、`persona.txt`、`knowledge/`、`briefing/`、`practice/`、`generated_py/`。新功能產生的狀態檔若含個人資料，也要加進 `.gitignore`。
- 金鑰一律放環境變數或 `.env`，不寫進程式、不進 git。

## 名字
- 「Evernight」是舊的暫用名，不再使用。**新增的文字一律不要出現這個名字**；需要稱呼她時，從設定檔讀名字（設定檔沒有就用「幽靈」）。

## 驗證
- 純邏輯：寫模擬（像之前模擬 `MotionBrain` 那樣）跑過每種情況，把結果給我看。
- 要不要留下測試檔，先問我。
- 畫面的部分由我手動確認：你列出要確認的項目清單給我。
- 說「完成」之前，至少確認 `uv run python -m py_compile` 過、單獨執行模式能跑。

## 工程日誌
- 每完成一個步驟、我確認後，在 `docs/devlog.md` **最上面**新增一筆：日期、做了什麼、為什麼（考慮過的其他做法）、改了哪些檔案、怎麼驗證、遇到的問題、新學到的觀念、建議的 commit 訊息。
- 日誌只能新增，不修改舊紀錄。

## 禁止事項（沒問過我不能做）
- 刪除檔案；修改背景工作（聊天、學習、日記、簡報、自主時間、CodeAgent）的邏輯
- 安裝或移除套件
- `git commit`、`git push`（由我自己做）
- 一次改多個不相關的地方

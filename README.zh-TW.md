# Stock-Research-Workbench

[![主分支 CI](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Linux 與 Windows](https://img.shields.io/badge/CI-Linux%20%7C%20Windows-475569)](.github/workflows/ci.yml)
[![MIT 授權條款](https://img.shields.io/badge/License-MIT-22c55e)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · **繁體中文** · [日本語](README.ja.md)

**在本機完成股票研究，回顧預測結果。** 你可以查核做出預測時已有的資料，從報告追溯原文，將常用的分析步驟儲存為視覺化流程。預測到期後，再比對實際結果。

[快速開始](#快速開始) · [控制台模式](#控制台模式) · [預測回顧](#預測回顧) · [文件導覽](#文件導覽) · [開發與驗證](#開發與驗證)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-canvas-dark.png">
  <img alt="專業模式以十個節點串連預測輸入、資料驗證、分析、圖表、報告及選用的電子郵件寄送功能。目前選取的主分析節點使用 Mock 模型。" src="docs/assets/workflow-canvas-light.png" width="1440">
</picture>

*內建的「系統分析流程」。選取主分析節點後，可在右側查看模型、可用工具與分析指令。*

## 快速開始

請先安裝 Git、Python 3.11 以上版本及 [uv](https://docs.astral.sh/uv/getting-started/installation/)。安裝相依套件後，即可離線執行範例，無須 API 金鑰、行情帳號或郵件伺服器。

> 工作台介面與部分圖片使用簡體中文。下文以繁體中文說明操作，實際按鈕名稱可能略有不同。

```shell
git clone https://github.com/Yyk-Lqh/Stock-Research-Workbench.git
cd Stock-Research-Workbench
uv sync --locked
uv run stock-research-workbench --config config/agent-example.toml console --port 8767
```

請讓終端機持續執行。若連接埠 `8767` 已被占用，請修改 `--port` 的值，並同步調整下方本機連結的連接埠。

1. 開啟[使用指引中的「快速上手」](http://127.0.0.1:8767/#overview)，點選 **用範例預測試一遍**。工作台會填入 `DEMO.SZ` 的合成預測，並選用本機 Mock 模型。
2. 輸入 `請概述預測方向、依據與主要風險`，點選 **傳送訊息** 開始分析。
3. 完成後點選 **查看報告**，核對合成資料標記、引用的事實與分析限制。日後可在 **任務紀錄** 中搜尋 `DEMO.SZ`，重新開啟這份報告。

若要改用自己的資料，請建立新的分析。在「設定 → 模型服務」設定並測試[本機 Ollama 或相容於 OpenAI 的服務](docs/model-services.md)，送出問題前先選好本次分析要用的模型。

<details>
<summary>透過命令列產生報告並模擬寄信</summary>

在專案根目錄執行以下命令，使用未修改的[範例設定檔](config/agent-example.toml)。

```shell
uv run stock-research-workbench --config config/agent-example.toml run --send
```

看到 `"analysis_status": "ok"` 後，依照 `report` 欄位提供的路徑開啟 `report.html`。報告存放在 `data/agent-local/analysis/` 下，同一目錄還有 `analysis.json` 與 `report.txt`。

範例將郵件儲存為本機 `.eml` 檔案，`mail.status` 會顯示 `simulated`。改用[實際寄信設定](docs/mail-and-running.md)後，`--send` 可能會真的寄出郵件。

</details>

<details>
<summary>從已安裝的 wheel 套件啟動</summary>

若安裝的是透過 `uv build --wheel` 建置的套件，請在新目錄執行以下命令。

```shell
stock-research-workbench init-config
stock-research-workbench --config workbench.toml run --send
stock-research-workbench --config workbench.toml console --port 8767
```

`init-config` 會產生範例設定檔，若已有同名檔案則不會覆寫。工作區的相對路徑以設定檔所在目錄為基準。既有指令碼仍可使用 `stock-predict-mailer` 命令。

</details>

## 控制台模式

| 選擇模式 | 適合的任務 | 從這裡開始 |
| --- | --- | --- |
| **普通模式** | 匯入預測或使用已訓練的模型產生預測，追問研究結論，比較多份報告。 | [研究首頁](docs/workbench-48-home.md) · [分析前檢查](docs/workbench-48-analysis-check.md) |
| **專業模式** | 在對話中執行範本、編輯流程畫布、為個別節點除錯，或重播已儲存的執行紀錄。 | [工作流程手冊](docs/professional-workflow.md) · [節點功能表](docs/professional-node-matrix.md) |

**分配角色與工具。** 在「本輪工具」將唯讀的 MCP 行情工具分配給本機預測角色，讓專家視需要使用財報工具。專家自行查詢時需要支援 `tool_calls` 的模型。開啟報告即可逐項核對各角色查詢的資料，以及結論引用的結果。[設定角色與工具](docs/control-console.md#按轮分派只读工具) · [工具協作教學](http://127.0.0.1:8767/#overview/collaboration)

**將常用步驟整理成流程。** 從「系統分析流程」或「股票綜合研究」開始。在畫布上選取節點，點選 **節點說明** 開啟對應的[節點手冊](http://127.0.0.1:8767/#overview/nodes)，再回到原節點除錯並儲存版本。[除錯與重播](docs/professional-workflow.md#在运行记录中核对实际路径)

## 預測回顧

假設你想判斷未來五個交易日的走勢。先決定要採用的價格、時區與評估基準，等結果出爐後再核對。

1. **事前封存。** 分析前勾選「本輪先封存預測，再進行分析」，固定預測內容與評估方式。可用的證據以產生預測的時間為截止點。
2. **到期觀測。** 從「研究首頁 → 預測回顧」開啟紀錄，填寫實際值與來源、匯入觀測資料，或授權本次日線查詢。開啟詳細資料時不會自動查詢行情。
3. **確認評估結果。** 預覽結果並確認後，儲存評估回執。預測與基準採用同一批有效觀測資料，合成樣本與真實樣本分開統計。

回顧清單與觀測預覽均以上海時間顯示。展開詳細資料可核對原始時間與評估時區。

[回顧操作](docs/workbench-48-forecast-review.md) · [匯入觀測資料](docs/observation-preview.md) · [評估規則](docs/forecast-evaluation.md)

> [!IMPORTANT]
> 升級前請先[備份工作區](docs/workspace-backup.md)。系統會為新採用的日線觀測資料產生[第 2 版回執](docs/forecast-evaluation.md#评价回执兼容性)，舊版程式無法讀取。若要回復舊版，請另外還原一份升級前的備份。

## 知識庫與 RAG

兩種模式都能檢索已發布的資料，並透過引用開啟當時使用的文件版本。普通模式每一輪都需要明確授權，才會將原文片段傳送給分析模型。新版本會在索引建置完成後發布。若更新失敗，仍可檢索先前發布的版本。

在「文件」中預覽[財報、表格與其他分段方式](docs/knowledge-parsing.md)，核對公司、期間、揭露時間與資料實際可用的時間。在「匯入與索引」中可查看進度、取消或重試。「召回測試」支援同時查詢相同範圍內最多四個知識庫，可組合篩選條件、選用三種檢索方式，也能依本機規則重新排序。普通模式可先預覽再逐輪授權，並限制各協作角色可用的知識庫。

若要用本機 Ollama 產生附有引用的回答，先到「模型服務」測試對話模型。系統會用合成片段測試知識問答，另行檢查普通分析功能。每次傳送前請核對資料接收者並確認授權，產生回答後再開啟引用的原始版本核對事實。

[檢索評測與誤判範例](docs/knowledge-retrieval-quality.md) · [專家、角色與唯讀工具](docs/knowledge-modes.md) · [預測時點與風險複核範例](examples/workflows/knowledge-prediction-review.json) · [交付與驗收](docs/knowledge-enhancement-delivery.md)

<details>
<summary>使用範例文件與流程驗證檢索及引用</summary>

啟動本機 Ollama。在專案根目錄另開終端機，使用與控制台相同的設定及金鑰啟動知識庫背景處理程序。

```shell
ollama pull embeddinggemma:latest
uv run --locked --extra knowledge stock-research-workbench --config config/agent-example.toml knowledge-worker --poll 2
```

1. 開啟 **知識庫**，將[合成範例文件](examples/workflows/knowledge-rag-sample.txt)加入預設知識庫，等待背景處理程序完成索引建置並發布。
2. 在流程畫布匯入[範例流程](examples/workflows/knowledge-rag.json)，為 LLM 節點選擇 Mock 模型。
3. 輸入範例文件中的原文 `光锥仓位复核`，點選「查看來源定位」核對原文與版本。展開「查看完整輸出 JSON」，比對「可核對來源」與 `sources` 的編號。若知識庫中只有範例資料，查詢 `ZephyrMuonTelescope` 時會略過生成模型，回傳空的來源清單。

[檢索與索引](docs/private-knowledge.md) · [索引遷移](docs/knowledge-cutover-runbook.md) · [範例驗收紀錄](docs/professional-workflow-acceptance.md)

</details>

## 執行流程

預測分析會先驗證輸入，再產生報告。專業流程也能從一個文字問題開始。兩種模式都能檢索已授權的資料。啟用郵件寄送功能後，工作台會把待寄內容存入寄件匣。

[![預測分析、資料發布、工作流程、報告寄送與到期評估之間的關係](docs/assets/runtime-flow.zh-CN.svg)](docs/runtime-flow.md#chinese)

## 文件導覽

控制台適合單一使用者在本機操作。若未設定 `STOCK_PREDICT_MAILER_MASTER_KEY`，範例會使用開發用資料庫與本機開發金鑰。重新開啟加密資料需要原工作區路徑及金鑰。請透過本機檔案權限保護索引與文字片段。

專題手冊以簡體中文為主。[執行流程說明](docs/runtime-flow.md#chinese)與[貢獻指南](CONTRIBUTING.md#chinese)提供中英文版本。

| 想做的事 | 相關資料 |
| --- | --- |
| 尋找功能或排查啟動問題 | [使用指引目錄](docs/console-workbench.md#使用指引) · [控制台設定](docs/control-console.md) · [執行狀態](docs/runtime-lifecycle.md) |
| 連接模型與資料 | [分析模型與訓練版本](docs/model-services.md) · [離線快照](docs/workbench-44-offline-data.md) · [輸入規格](docs/interfaces.md) |
| 核對研究過程 | [報告比較](docs/workbench-48-comparison.md) · [工具呼叫紀錄](docs/workbench-37.md) · [對話記憶](docs/conversation-memory.md) |
| 擴充與維護工作台 | [控制台 API](docs/control-api.md) · [外掛程式](docs/workbench-plugins-guide.md) · [電子郵件](docs/mail-and-running.md) · [備份](docs/workspace-backup.md) |
| 瞭解專案進度 | [文件索引](docs/README.md#start-and-integrate) · [更新紀錄](CHANGELOG.md) · [問題回報](https://github.com/Yyk-Lqh/Stock-Research-Workbench/issues) |

本專案僅供研究使用，不會執行交易，也不保證獲利。使用外部服務或分享診斷資訊前，請閱讀[安全性政策](SECURITY.md#chinese)。

## 開發與驗證

```shell
uv sync --locked --all-extras
uv run ruff check src/stock_predict_mailer src/mcp_server tests scripts
uv run python -m unittest discover -s tests -v
uv run python scripts/build_console.py --check --check-budget
uv run python scripts/build_schema_catalog.py --check
uv run python scripts/build_runtime_diagram.py --check
uv run --locked python scripts/check_installed_wheel.py
```

[CI](.github/workflows/ci.yml) 涵蓋 Linux、Windows 及 Python 3.11、3.13。修改控制台模組後，請執行 `uv run python scripts/build_console.py` 重新產生前端資源。另請參閱[瀏覽器驗證](docs/professional-workflow.md#本机复跑)與[本機發布檢查](docs/workbench-52.md)。

[貢獻指南](CONTRIBUTING.md#chinese) · [行為準則](CODE_OF_CONDUCT.md#chinese) · [MIT 授權條款](LICENSE)

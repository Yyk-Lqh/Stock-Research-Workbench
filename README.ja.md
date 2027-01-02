# Stock-Research-Workbench

[![メインブランチの CI](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Linux と Windows](https://img.shields.io/badge/CI-Linux%20%7C%20Windows-475569)](.github/workflows/ci.yml)
[![MIT ライセンス](https://img.shields.io/badge/License-MIT-22c55e)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · **日本語**

**手元のパソコンで株式を調査し、予測結果を検証できます。** レポートの引用から原文をたどり、予測時点で入手できた資料に基づいて判断の根拠を確かめられます。よく使う分析手順は図で編集できるワークフローとして保存し、予測期間が終わったら実績と照合できます。

[クイックスタート](#クイックスタート) · [コンソールのモード](#コンソールのモード) · [予測の検証](#予測の検証) · [ドキュメント](#ドキュメント) · [開発とテスト](#開発とテスト)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-canvas-dark.png">
  <img alt="プロフェッショナルモードの画面。10 個のノードが予測の入力、資料の検証、分析、グラフ作成、レポート生成、任意のメール送信をつないでいます。選択中のメイン分析ノードは Mock モデルを使用します。" src="docs/assets/workflow-canvas-light.png" width="1440">
</picture>

*組み込みの分析フロー「系统分析流程」。メイン分析ノードを選ぶと、使用するモデル、利用を許可したツール、分析の指示が右側に表示されます。*

## クイックスタート

Git、Python 3.11 以上、[uv](https://docs.astral.sh/uv/getting-started/installation/) を用意してください。依存パッケージのインストール後は、API キー、市場データのアカウント、メールサーバーがなくても、オフラインでサンプルを実行できます。

> 画面と図の一部は中国語（簡体字）で表示されます。操作手順では、画面上のボタン名とメニュー名を原文のまま記載しています。

```shell
git clone https://github.com/Yyk-Lqh/Stock-Research-Workbench.git
cd Stock-Research-Workbench
uv sync --locked
uv run stock-research-workbench --config config/agent-example.toml console --port 8767
```

ターミナルはそのまま開いておきます。ポート `8767` が使用中の場合は、`--port` の値を変更し、以下のローカルリンクのポート番号も同じ値に変更してください。

1. [利用ガイドの「快速上手」](http://127.0.0.1:8767/#overview) を開き、**用示例预测试一遍**（サンプル予測を試す）を選びます。`DEMO.SZ` の架空の予測データが入力され、ローカルの Mock モデルが選択されます。
2. `请概括预测方向、依据和主要风险`（予測の方向性、根拠、主なリスクを要約してください）と入力し、**发送消息**（送信）を選んで分析を開始します。
3. 分析が終わったら **查看报告**（レポートを表示）を選び、合成データであることを示す表示、引用された事実、分析の制約を確認します。後から **任务记录**（タスク履歴）で `DEMO.SZ` を検索し、同じレポートを開くこともできます。

自分の資料を使う場合は、新しい分析を作成します。「设置 → 模型服务」で [ローカルの Ollama または OpenAI 互換サービス](docs/model-services.md) を設定して動作を確認し、質問を送る前に今回使用するモデルを選んでください。

<details>
<summary>コマンドラインでレポートを生成し、メール送信をシミュレートする</summary>

[サンプル設定](config/agent-example.toml) を変更せずに、リポジトリのルートで次のコマンドを実行します。

```shell
uv run stock-research-workbench --config config/agent-example.toml run --send
```

`"analysis_status": "ok"` と表示されたら、`report` フィールドに示されたパスの `report.html` を開きます。レポートは `data/agent-local/analysis/` 以下に保存され、同じディレクトリに `analysis.json` と `report.txt` も作成されます。

サンプル設定では `mail.status` は `simulated` となり、メールはローカルの `.eml` ファイルに保存されるだけです。[実際のメール送信設定](docs/mail-and-running.md) に切り替えると、`--send` でメールが送信される場合があります。

</details>

<details>
<summary>インストール済みの wheel パッケージから起動する</summary>

`uv build --wheel` でビルドしたパッケージをインストールした場合は、新しいディレクトリで次のコマンドを実行してください。

```shell
stock-research-workbench init-config
stock-research-workbench --config workbench.toml run --send
stock-research-workbench --config workbench.toml console --port 8767
```

`init-config` はサンプル設定ファイルを作成します。同名のファイルがある場合は上書きしません。ワークスペースの相対パスは設定ファイルのあるディレクトリを基準に解決されます。既存のスクリプトでは引き続き `stock-predict-mailer` コマンドを使えます。

</details>

## コンソールのモード

| モード | 主な用途 | はじめに読む資料 |
| --- | --- | --- |
| **通常モード（普通模式）** | 予測を読み込む、学習済みモデルで予測を生成する、分析結果について追加で質問する、複数のレポートを比較する。 | [調査ホーム](docs/workbench-48-home.md) · [分析前のチェック](docs/workbench-48-analysis-check.md) |
| **プロフェッショナルモード（专业模式）** | チャットでテンプレートを実行する、キャンバス上でフローを編集する、個別のノードをデバッグする、保存した実行履歴を再生する。 | [ワークフローガイド](docs/professional-workflow.md) · [ノード別の機能一覧](docs/professional-node-matrix.md) |

**役割ごとにツールを割り当てる。** 「本轮工具」で、読み取り専用の MCP 市場データツールをローカルの予測担当に割り当て、財務情報ツールは専門家が必要に応じて使えるようにします。専門家が自ら照会するには、`tool_calls` に対応したモデルが必要です。レポートでは、誰がどの資料を調べ、どの結果を結論の根拠にしたかを確認できます。[役割とツールの設定](docs/control-console.md#按轮分派只读工具) · [連携チュートリアル](http://127.0.0.1:8767/#overview/collaboration)

**よく使う手順をフローにまとめる。** 「系统分析流程」または「股票综合研究」から始めます。キャンバス上でノードを選び、**节点说明** をクリックして該当する[ノードの説明](http://127.0.0.1:8767/#overview/nodes)を開きます。元のノードに戻ってデバッグし、バージョンを保存します。[デバッグと再生](docs/professional-workflow.md#在运行记录中核对实际路径)

## 予測の検証

たとえば、今後 5 営業日の株価の動きを予測するとします。評価に使う価格の種類、タイムゾーン、ベンチマークをあらかじめ決めておき、予測期間が終わったら実績と照らし合わせます。

1. **予測を事前に保存する。** 分析前に「本轮先归档预测，再进行分析」にチェックを入れ、予測と評価条件を固定します。根拠として使える資料は、予測の生成時点までに入手できたものに限られます。
2. **実績を記録する。** 「研究首页 → 预测复盘」から対象の記録を開きます。実績値と出典を入力するか、観測データを取り込むか、今回に限り日足データの取得を許可します。詳細を開いただけでは市場データは取得されません。
3. **評価結果を確定する。** プレビューで結果を確認し、評価記録を保存します。予測とベンチマークには同じ有効な観測データを使い、合成データと実データは別々に集計します。

検証一覧と観測データのプレビューは上海時間で表示されます。詳細を開くと、元の日時と評価に使ったタイムゾーンを確認できます。

[検証の手順](docs/workbench-48-forecast-review.md) · [観測データの取り込み](docs/observation-preview.md) · [評価ルール](docs/forecast-evaluation.md)

> [!IMPORTANT]
> アップグレードの前に[ワークスペースをバックアップ](docs/workspace-backup.md)してください。新たに採用した日足データからは[バージョン 2 の評価記録](docs/forecast-evaluation.md#评价回执兼容性)が生成されます。旧版では読み込めないため、旧版に戻す場合はアップグレード前のバックアップを別の場所に復元してください。

## ナレッジベースと RAG

どちらのモードでも公開済みの資料を検索でき、引用から分析時に使った版の文書を開けます。通常モードでは、原文の抜粋を分析モデルに送るたびに明示的な許可が必要です。新版はインデックスの作成後に公開されます。更新に失敗しても、前に公開した版を引き続き検索できます。

「文档」で[財務報告書や表などの分割方法](docs/knowledge-parsing.md)をプレビューし、企業名、対象期間、開示日時、実際に利用可能になった日時を確認します。「导入与索引」では進捗の確認、キャンセル、再試行ができます。「召回测试」では同じ範囲にある最大 4 つのナレッジベースを横断検索できます。フィルターを組み合わせ、3 種類の検索方式から選び、必要に応じてローカルのルールで結果を並べ替えられます。通常モードでは結果をプレビューしてから毎回利用を許可し、担当ごとに使えるナレッジベースを絞り込めます。

ローカルの Ollama で引用付きの回答を生成するには、まず「模型服务」でチャットモデルをテストします。システムは合成したテキストを使い、資料に基づく質問応答と通常の分析を別々に検証します。毎回、資料の送信先を確認してから許可を与え、回答の生成後は引用された版を開いて事実を照合してください。

[検索品質の評価と誤検出例](docs/knowledge-retrieval-quality.md) · [専門家・役割・読み取り専用ツール](docs/knowledge-modes.md) · [予測時点とリスクの検証例](examples/workflows/knowledge-prediction-review.json) · [成果物と受け入れテスト](docs/knowledge-enhancement-delivery.md)

<details>
<summary>サンプル文書とワークフローで検索と引用を検証する</summary>

ローカルの Ollama を起動します。リポジトリのルートで別のターミナルを開き、コンソールと同じ設定と鍵を使ってナレッジベースのワーカープロセスを起動します。

```shell
ollama pull embeddinggemma:latest
uv run --locked --extra knowledge stock-research-workbench --config config/agent-example.toml knowledge-worker --poll 2
```

1. **知识库**（ナレッジベース）を開き、[合成データのサンプル文書](examples/workflows/knowledge-rag-sample.txt)を既定のナレッジベースに追加します。ワーカーがインデックスを作成し、文書を公開するまで待ちます。
2. キャンバスに[サンプルフロー](examples/workflows/knowledge-rag.json)をインポートし、LLM ノードに Mock モデルを指定します。
3. `光锥仓位复核` と入力し、「查看来源定位」で原文とバージョンを確認します。「查看完整输出 JSON」を展開し、「可核对来源」の番号と `sources` の番号を照合します。サンプル資料しかない場合、`ZephyrMuonTelescope` と質問すると生成モデルは呼び出されず、空の出典リストが返ります。

[検索とインデックス](docs/private-knowledge.md) · [インデックスの移行](docs/knowledge-cutover-runbook.md) · [サンプルの検証記録](docs/professional-workflow-acceptance.md)

</details>

## 処理の流れ

予測分析では入力を検証してからレポートを生成します。プロフェッショナルモードでは、テキストの質問からフローを開始することもできます。どちらのモードでも利用を許可された資料を検索できます。メール送信を有効にすると、送信予定の内容が送信トレイに保存されます。

[![予測分析、資料の公開、ワークフロー、レポートの送信、予測期間終了後の評価の関係](docs/assets/runtime-flow.zh-CN.svg)](docs/runtime-flow.md#chinese)

## ドキュメント

コンソールはローカル環境での個人利用を想定しています。`STOCK_PREDICT_MAILER_MASTER_KEY` が未設定の場合、サンプルでは開発用データベースとローカルの開発用鍵を使います。暗号化した資料を再度開くには、元のワークスペースのパスと鍵が必要です。インデックスとテキストの抜粋はローカルのファイル権限で保護してください。

個別のガイドは主に中国語（簡体字）で書かれています。[処理の流れ](docs/runtime-flow.md#chinese)と[コントリビューションガイド](CONTRIBUTING.md#chinese)には中国語版と英語版があります。

| 目的 | 関連資料 |
| --- | --- |
| 機能を探す・起動時の問題を解決する | [利用ガイドの目次](docs/console-workbench.md#使用指引) · [コンソールの設定](docs/control-console.md) · [稼働状況](docs/runtime-lifecycle.md) |
| モデルやデータを接続する | [分析モデルと学習済みバージョン](docs/model-services.md) · [オフラインスナップショット](docs/workbench-44-offline-data.md) · [入力仕様](docs/interfaces.md) |
| 調査の過程を確認する | [レポートの比較](docs/workbench-48-comparison.md) · [ツールの呼び出し履歴](docs/workbench-37.md) · [会話の記憶](docs/conversation-memory.md) |
| ワークベンチを拡張・保守する | [コンソール API](docs/control-api.md) · [プラグイン](docs/workbench-plugins-guide.md) · [メール](docs/mail-and-running.md) · [バックアップ](docs/workspace-backup.md) |
| プロジェクトの進捗を確認する | [ドキュメント一覧](docs/README.md#start-and-integrate) · [変更履歴](CHANGELOG.md) · [問題の報告](https://github.com/Yyk-Lqh/Stock-Research-Workbench/issues) |

本プロジェクトは調査・研究用です。取引は実行せず、利益を保証するものでもありません。外部サービスに接続する前や診断情報を共有する前に、[セキュリティポリシー](SECURITY.md#chinese)をご確認ください。

## 開発とテスト

```shell
uv sync --locked --all-extras
uv run ruff check src/stock_predict_mailer src/mcp_server tests scripts
uv run python -m unittest discover -s tests -v
uv run python scripts/build_console.py --check --check-budget
uv run python scripts/build_schema_catalog.py --check
uv run python scripts/build_runtime_diagram.py --check
uv run --locked python scripts/check_installed_wheel.py
```

[CI](.github/workflows/ci.yml) では Linux と Windows、Python 3.11 と 3.13 でテストを実行します。コンソールのモジュールを変更したら、`uv run python scripts/build_console.py` でフロントエンドのリソースを再生成してください。[ブラウザーでの再検証](docs/professional-workflow.md#本机复跑)と[ローカルでのリリース前チェック](docs/workbench-52.md)も参照してください。

[コントリビューションガイド](CONTRIBUTING.md#chinese) · [行動規範](CODE_OF_CONDUCT.md#chinese) · [MIT ライセンス](LICENSE)

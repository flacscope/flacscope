# FLACScope

**FLACライブラリが本当にロスレスか確認できます。**

FLACScopeは、Windows、macOS、Linux向けのシンプルなデスクトップアプリです。音楽フォルダを選ぶと、サブフォルダ内のFLACファイルも含めて解析し、各曲が次のどれに近いかを説明します。

- **本物の可能性が高い**
- **偽物の可能性が高い**（MP3/AACからの変換が疑われる）
- **疑わしい**
- **制限されたハイレゾ**
- **判定不能**

![FLACScopeのスクリーンショット](docs/images/flacscope.png)

## 特徴

- フォルダとサブフォルダをまとめて解析
- コマンド不要
- 英語、スペイン語、日本語インターフェース
- GitHub ActionsによるWindows、macOS、Linux向けビルド
- CSVとHTMLレポートの書き出し
- 読み取り専用で、音楽ファイルを変更しない
- アカウント、テレメトリ、アップロード、ネットワークアクセスなし
- スクリプト用のコマンドラインモード

## ダウンロード

プロジェクトの **Releases** ページから、お使いのOS向けビルドをダウンロードしてください。

- **Windows:** `FLACScope-Windows.zip`
- **macOS:** `FLACScope-macOS.zip`
- **Linux:** `FLACScope-Linux.tar.gz`

最初の公開ビルドは未署名の場合があり、Windows SmartScreenやmacOS Gatekeeperが確認を求めることがあります。

## ソースから実行

Python 3.11以降とTkinterが必要です。

```bash
git clone https://github.com/flacscope/flacscope.git
cd flacscope
python -m venv .venv
pip install -e .
flacscope
```

## コマンドライン

```bash
flacscope --scan "/path/to/music" --csv report.csv --html report.html --lang ja
```

## 精度について

FLACScopeはスペクトルから推定するツールであり、由来を100%証明することはできません。

128〜192 kbps程度のMP3/AACからの明らかな変換は検出しやすい一方、MP3 320/V0や高ビットレートAACは本物らしく見える場合があります。また、本物の録音でも高域が自然に少ない場合があります。

## プライバシー

すべてローカルで動作します。ファイルのアップロード、テレメトリ収集、アカウントは不要です。保存されるのは最後に使ったフォルダと言語設定だけです。

## ライセンス

MIT。[LICENSE](LICENSE) をご覧ください。

---

Created by aru.

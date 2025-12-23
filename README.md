# PaperSummarizer
![](./assets/logo.svg)
LLM を使って論文の概要を生成したり、論文同士の関係を obsidian と連携して管理するツール。

## 使い方
### Step 0. 事前準備
必要なライブラリ群をインストールする。
利用するモデルやAPIキーは `.env` ファイルで指定する。

```console
$ python3 -m venv venv
$ source venv/bin/activate
$ pip install -r requirements.txt
$ cat - << EOS > .env
# OpenAI API 互換モデルの場合
LLM_MODEL="Qwen/Qwen3-Coder-30B-A3B-Instruct"
OPENAI_BASE_URL="https://..."
OPENAI_API_KEY="abcd..."

# Gemini の場合
LLM_MODEL="gemini-2.5-flash"
GEMINI_API_TOKEN="abcd..."

EOS
```

### Step 1. obsidian への論文登録
1本の論文につき対応する markdown を作成する。
bibtex をコードブロックとして貼り付け、その下部に pdf へのリンクを貼り付ける。

なお、ファイル名が後述する linker のキーとなっているため、ファイル名に使えない文字については以下の規則に従い書き換える。
- ':' は '_'
- '/' は消す

<img src="./assets/step1.png" />

### Step 2. summarize.py を実行する
markdown ファイルが存在するディレクトリで summarize.py を実行する。

<img src="./assets/step2-1.png" />

<img src="./assets/step2-2.png" />

### Step 3. 実行結果を確認する。
論文の要約内容と参考文献のリストが markdown ファイルに追記される。
なお、**markdown ファイルに既に書かれていた内容は上書きされるため、注意が必要である。**

<img src="./assets/step3-1.png" />

<img src="./assets/step3-2.png" />

## Linker について
登録されている論文同士の引用関係を管理する。
obsidian のグラフビューで引用の関係を俯瞰したり、参考文献のリストから文献に飛ぶことができる。

<img src="./assets/linker-1.png" />

<img src="./assets/linker-2.png" />

関係を再構築したい場合は、markdown ファイルが存在するディレクトリで `linker.py` を実行すればよい。

## 使えるモデル
まともな出力が得られるという意味での使えるモデル群

- 「いろんな PDF を何も考えずに動かしたい」→ gemini-2.5-flash
  - 無料枠にはレートリミットがある & 学習に利用される
- 「国内で完結してほしい」→ Qwen/Qwen3-Coder-30B-A3B-Instruct @ さくらの AI エンジン
  - さくらのクラウド会員ならある程度は無料で使えるはず
  - 品質はイマイチ
- 「ローカルで試したいが GPU はローエンドしかない」→ Qwen/Qwen3-4B-Instruct-2507
  - unsloth/Qwen3-4B-Instruct-2507-GGUF の Q4_K_M なら 2.5 GB なため、RTX3060 とかでも動く
  - 品質はイマイチ
- 「強い GPU あるよ」→ Qwen/Qwen3-30B-A3B-Instruct-2507, gpt-oss-120b
  - FP8 でも 30GB 越えの VRAM を要求するため、個人クラスだと Ryzen AI Max+ 395 や Mac Mシリーズチップなどの Unified Memory なGPUを持つマシンでないとまともには動かない
  - RTX4090/5090 のような 20GB 以上の VRAM を持つGPUなら、unsloth/Qwen3-30B-A3B-Instruct-2507-GGUF の Q4_K_M (18.6GB) が載るかもしれない。(コンテキスト長の調整は必要)
  - 最近は LMStudio にもホストメモリ側に重みを置く機能があるため、動くといえば動く

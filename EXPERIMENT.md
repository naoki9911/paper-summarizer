# ローカルLLMを用いた場合の簡易的な性能測定
## 入力論文
bypass4netns: Accelerating TCP/IP Communications in Rootless Containers
https://dl.acm.org/doi/10.1145/3674213.3674221

## オープンモデル実験環境
- EVO-X2(AMD RYZEN AI MAX+ 395 w/ Radeon 8060S, 128 GiB RAM)
- Ubuntu 24.04, Linux kernel(6.14.0-1017-oem), ROCm(7.1.1)
- llama.cpp(17f7f4, Wed Dec 10 12:39:56 2025 +0100)

## 評価結果
**1回の実行結果のため、各値は参考値**

| モデル | 実行時間(変換, sec) | 実行時間(API, sec) | input tokens |output tokens|total tokens|gen tok/s<br>(total-input)/API sec|
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| gpt-oss-120b|8.77|234.39|11,903|8,870|20,773|37.8|
| gpt-oss-120b (high)|9.40|1246.72|11,903|45,817|57,720|36.8|
| gpt-oss-20b|8.59|122.26|11,903|6,839|18,742|55.9|
| gemma-3-4b-it|7.93|122.70|12,538|5,981|18,519|48.7|
| gemma-3-12b-it|7.65|132.00|12,538|2,143|14,681|16.2|
| gemma-3-27b-it|7.83|722.75|12,538|7,134|19,672|9.9|
| Qwen3-4B-Inst-2507|8.20|199.27|12,363|7,463|19,826|37.5|
| Qwen3-30B-A3B-Inst-2507|12.22|215.62|12,363|8,698|21,061|40.3|
| Qwen3-Next-80B-A3B-Inst|8.77|305.85|12,363|8,246|20,609|27.0|

## 主観評価
gpt-oss-120b = Qwen3 Next-80B-A3B-Instruct > Qwen3 30B-A3B-Instruct-2507
の順で良いと思う結果が得られた。

gemma-3 4b-it, 27b-it は英語で出力されることがあったり、 Qwen3-4B-Inst-2507 は指示に従わないといった現象が見られた。


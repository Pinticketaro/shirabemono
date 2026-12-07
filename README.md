# tReesearch

調査を「問いのツリー」で管理し、問い 1 つを、観点ごとの並列調査と主張ごとの反証で答える Claude Code のスキル（プラグイン）です。

- 問いは 1 問 1 ファイル（`Q1`・`Q1-2` の親子の id でツリーになる）、論文などの出典は 1 本 1 ファイル（`R1`・`R2`）。1 本の出典を複数の問いから使えます
- 一覧（`00_問いのツリー.md`）はスクリプトが作り、`--check` で、親の問い・タグ・出典のリンク・確実度の付け方を確かめます
- 問いを調べるワークフローは、範囲 → 観点ごとの並列調査 → 主張の整理 → 反証（主張ごとに 2 者、決まらなければ 3 者目）→ まとめ、の 5 段階です。判断を左右する主張がすべて反証にかかったときだけ「確かめ済み」になります
- 深さを 3 段（quick：反証なしの下調べ、standard、deep）から選べ、答えの済んだ問いに反証だけをかけ直せます（verify）。まず quick で答えを出し、判断に使う問いだけを確かめ済みに上げる、という使い方ができます
- 確実度の「確定」は、反証で「確かめ済み」になった問いにだけ付けられます
- Claude Code のほか、Antigravity 用のワークフローと、Codex・ChatGPT・Gemini などで同じ手順を回すプレイブックがあります

文書とテンプレートは日本語です。

## 入れ方

Claude Code で：

```text
/plugin marketplace add Pinticketaro/tReesearch
/plugin install treesearch@treesearch
```

プラグインを使わないときは、`skills/treesearch/` を `~/.claude/skills/treesearch/` に写します。

## 使い方

Claude Code に話しかけます。

- 「このプロジェクトに問いのツリーを作って」：設定・手順書・タグの表をプロジェクトに写し、最初の問いを書きます
- 「Q1 を調べて」：ワークフローで問いを調べ、反証にかけてから答えを書きます
- 「Q1 をさっと下調べして」：quick で調べます（反証なし）
- 「Q1 を確かめて」：答えにある主張だけを反証にかけます（verify）
- 「ツリーを確かめて」：`question_tree.py --check` を通します

詳しくは [skills/treesearch/SKILL.md](skills/treesearch/SKILL.md)、ほかのハーネスでの回し方は [PLAYBOOK.md](skills/treesearch/PLAYBOOK.md)、問いと出典の書き方は [調査の手順.md](skills/treesearch/templates/調査の手順.md) にあります。

## 中身

| パス | 役割 |
|---|---|
| `skills/treesearch/SKILL.md` | スキルの説明 |
| `skills/treesearch/scripts/question_tree.py` | ツリーを作る・確かめる（Python 3、標準ライブラリだけ） |
| `skills/treesearch/workflow/question-research.js` | Claude Code の Workflow 用 |
| `skills/treesearch/workflow/question_research_antigravity.py` | Antigravity の `run_workflow` 用 |
| `skills/treesearch/PLAYBOOK.md` | ワークフローの無いハーネスでの手順 |
| `skills/treesearch/templates/` | プロジェクトに写す手順書・タグ・設定 |

## 目安

standard（既定）で、1 問あたりエージェント 12〜15 体、約 100 万トークン、7 分前後（2026-12 に 1 プロジェクトで測った値）。quick は 5 体、verify は主張 3 件で 9〜12 体（体数は数えた値。トークンと時間はまだ測っていない）。

## テスト

```bash
python3 -m unittest discover -s skills/treesearch/scripts/tests -t skills/treesearch/scripts/tests
```

## ライセンス

MIT

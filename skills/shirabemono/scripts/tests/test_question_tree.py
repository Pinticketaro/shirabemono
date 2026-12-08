import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import question_tree as qt

TEMPLATES_DIR = SCRIPTS_DIR.parent / "templates"


def _question(qid: str, title: str, **over: str) -> str:
    fields = {
        "id": qid,
        "needed_by": "[#7]",
        "status": "まだ",
        "certainty": "未検証",
        "owner": "Gemini",
        "tags": "[当たり判定]",
    }
    fields.update(over)
    head = "\n".join(f"{k}: {v}" for k, v in fields.items())
    return f"---\n{head}\n---\n\n# {title}\n"


def _source(rid: str, title: str, **over: str) -> str:
    fields = {
        "id": rid,
        "kind": "論文",
        "url": "https://example.org/paper.pdf",
        "read": "本文",
        "read_by": "Gemini",
        "tags": "[先行研究]",
    }
    fields.update(over)
    head = "\n".join(f"{k}: {v}" for k, v in fields.items())
    headings = qt.SOURCE_SECTIONS + (str(qt.DEFAULT_CONFIG["use_section"]),)
    sections = "".join(f"\n## {h}\n\n-\n" for h in headings)
    return f"---\n{head}\n---\n\n# {title}\n{sections}"


class QuestionTreeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "research" / "questions").mkdir(parents=True)
        (self.root / "roadmap").mkdir()
        (self.root / "roadmap" / "02_開発の順番.md").write_text(
            "| # | 項目 |\n|---|---|\n| 7 | 学習 |\n| 5-d | サンプリング |\n", encoding="utf-8"
        )
        (self.root / "research" / "tags.md").write_text(
            "| タグ | 意味 |\n|---|---|\n| 当たり判定 | 判定 |\n| 姿勢 | 姿勢 |\n| 先行研究 | 論文 |\n",
            encoding="utf-8",
        )
        (self.root / "research" / "sources").mkdir()
        self._config({})

    def _config(self, extra: dict) -> None:
        config = {
            "owners": ["Claude", "Gemini", "ユーザー", "未定"],
            "item_files": ["roadmap/02_開発の順番.md"],
            **extra,
        }
        (self.root / qt.CONFIG_NAME).write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _put(self, name: str, text: str) -> None:
        (self.root / "research" / "questions" / name).write_text(text, encoding="utf-8")

    def test_write_then_check_passes_and_nests_children(self) -> None:
        self._put("Q1_学習の形.md", _question("Q1", "学習の形"))
        self._put("Q1-1_正解ラベル.md", _question("Q1-1", "正解ラベル", needed_by="[#5-d]"))
        self.assertEqual(qt.run(write=True, root=self.root), [])
        self.assertEqual(qt.run(write=False, root=self.root), [])
        tree = (self.root / "research" / "00_問いのツリー.md").read_text(encoding="utf-8")
        self.assertIn("- [Q1 学習の形](questions/Q1_学習の形.md)", tree)
        self.assertIn("  - [Q1-1 正解ラベル](questions/Q1-1_正解ラベル.md)", tree)

    def test_check_fails_when_tree_is_stale(self) -> None:
        self._put("Q1_学習の形.md", _question("Q1", "学習の形"))
        qt.run(write=True, root=self.root)
        self._put("Q2_評価.md", _question("Q2", "評価"))
        errors = qt.run(write=False, root=self.root)
        self.assertTrue(any("out of date" in e for e in errors))

    def test_rejects_missing_parent_unknown_tag_bad_enum_and_unknown_item(self) -> None:
        self._put(
            "Q3-1_孤児.md",
            _question("Q3-1", "孤児", tags="[未登録]", status="済", certainty="多分", needed_by="[#99]"),
        )
        errors = "\n".join(qt.run(write=False, root=self.root))
        for expected in ("parent 'Q3'", "tag '未登録'", "status '済'", "certainty '多分'", "'#99' not found"):
            with self.subTest(expected=expected):
                self.assertIn(expected, errors)

    def test_rejects_duplicate_id_and_file_name_mismatch(self) -> None:
        self._put("Q1_a.md", _question("Q1", "a"))
        self._put("Q1_b.md", _question("Q1", "b"))
        self._put("Q2_c.md", _question("Q5", "c"))
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("duplicate id 'Q1'", errors)
        self.assertIn("must start with 'Q5_'", errors)

    def test_accepts_items_only_in_99_by_the_hash_column(self) -> None:
        self._config({"item_files": ["roadmap/02_開発の順番.md", "roadmap/99_完了履歴.md"]})
        (self.root / "roadmap" / "99_完了履歴.md").write_text(
            "| 完了日 | # | 項目 |\n|---|---|---|\n| 2026-12-05 | 5-a | ログ |\n| 2026-12-05 | 1 | 調査 |\n",
            encoding="utf-8",
        )
        self._put("Q1_a.md", _question("Q1", "a", needed_by="[#5-a, #1]"))
        self._put("Q2_b.md", _question("Q2", "b", needed_by="[]"))
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_rejects_needed_by_without_hash(self) -> None:
        self._put("Q1_a.md", _question("Q1", "a", needed_by="[7]"))
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("must look like #7", errors)

    def test_trailing_comments_and_quotes_in_frontmatter_are_ignored(self) -> None:
        self._put(
            "Q1_a.md",
            _question(
                "Q1",
                "a",
                needed_by="[#7, #5-d]   # この答えを要とする項目",
                status="まだ            # まだ・調査中",
                tags="['当たり判定', \"姿勢\"]  # 語彙だけ",
            ),
        )
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_procedure_template_frontmatter_is_valid(self) -> None:
        procedure = (TEMPLATES_DIR / "調査の手順.md").read_text(encoding="utf-8")
        start = procedure.index("```yaml\n") + len("```yaml\n")
        template = procedure[start : procedure.index("```", start)]
        real_tags = (TEMPLATES_DIR / "tags.md").read_text(encoding="utf-8")
        (self.root / "research" / "tags.md").write_text(real_tags, encoding="utf-8")
        self._put("Q1-1_見本.md", template + "\n# 見本\n")
        self._put("Q1_親.md", _question("Q1", "親", tags="[先行研究]"))
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_procedure_source_template_frontmatter_is_valid(self) -> None:
        procedure = (TEMPLATES_DIR / "調査の手順.md").read_text(encoding="utf-8")
        first = procedure.index("```yaml\n") + len("```yaml\n")
        start = procedure.index("```yaml\n", first) + len("```yaml\n")
        template = procedure[start : procedure.index("```", start)]
        body_start = procedure.index("```markdown\n", start) + len("```markdown\n")
        body = procedure[body_start : procedure.index("```", body_start)]
        real_tags = (TEMPLATES_DIR / "tags.md").read_text(encoding="utf-8")
        (self.root / "research" / "tags.md").write_text(real_tags, encoding="utf-8")
        self._put_source("R11_見本.md", template + "\n" + body)
        self._put("Q1_a.md", _question("Q1", "a", tags="[先行研究]") + "[R11](../sources/R11_見本.md)\n")
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_rejects_unknown_owner(self) -> None:
        self._put("Q1_a.md", _question("Q1", "a", owner="gemini"))
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("owner 'gemini'", errors)

    def _put_source(self, name: str, text: str) -> None:
        (self.root / "research" / "sources" / name).write_text(text, encoding="utf-8")

    def test_sources_are_listed_with_the_questions_that_cite_them(self) -> None:
        self._put_source("R11_Gboard.md", _source("R11", "Gboard"))
        self._put_source("R3_適応.md", _source("R3", "適応"))
        self._put("Q1_a.md", _question("Q1", "a") + "\n- 事実 — [R11](../sources/R11_Gboard.md)、[R3](../sources/R3_適応.md)\n")
        self._put("Q2_b.md", _question("Q2", "b") + "\n- 事実 — [R11](../sources/R11_Gboard.md#数値)\n")
        self.assertEqual(qt.run(write=True, root=self.root), [])
        tree = (self.root / "research" / "00_問いのツリー.md").read_text(encoding="utf-8")
        self.assertIn("## 出典", tree)
        self.assertLess(tree.index("[R3 適応]"), tree.index("[R11 Gboard]"))
        self.assertIn("- [R11 Gboard](sources/R11_Gboard.md)：論文・本文・Gemini・使っている問い Q1・Q2", tree)

    def test_rejects_orphan_source_and_unknown_cited_source(self) -> None:
        self._put_source("R1_孤児.md", _source("R1", "孤児"))
        self._put("Q1_a.md", _question("Q1", "a") + "\n- 事実 — [R9](../sources/R9_無い.md)\n")
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("not cited by any question", errors)
        self.assertIn("unknown source 'R9'", errors)

    def test_rejects_bad_source_fields(self) -> None:
        self._put_source(
            "R2_x.md", _source("R2", "x", kind="ブログ", read="ちら見", read_by="gemini", url="", tags="[未登録]")
        )
        self._put_source("R4_y.md", _source("R5", "y"))
        self._put("Q1_a.md", _question("Q1", "a") + "[R2](../sources/R2_x.md) [R5](../sources/R4_y.md)\n")
        errors = "\n".join(qt.run(write=False, root=self.root))
        for expected in ("kind 'ブログ'", "read 'ちら見'", "read_by 'gemini'", "url is empty", "tag '未登録'", "must start with 'R5_'"):
            with self.subTest(expected=expected):
                self.assertIn(expected, errors)

    def test_rejects_certain_answer_backed_only_by_secondhand_sources(self) -> None:
        self._put_source("R1_紹介.md", _source("R1", "紹介", read="紹介"))
        self._put_source("R2_本文.md", _source("R2", "本文"))
        facts = "\n## 出典つきの事実\n\n"
        self._put("Q1_a.md", _question("Q1", "a", certainty="確定", status="確かめ済み") + facts + "- [R1](../sources/R1_紹介.md)\n")
        self._put("Q2_b.md", _question("Q2", "b") + facts + "- [R2](../sources/R2_本文.md)\n")
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("certainty 確定 but every cited source is read=紹介", errors)
        self._put(
            "Q1_a.md",
            _question("Q1", "a", certainty="確定", status="確かめ済み") + facts + "- [R1](../sources/R1_紹介.md) [R2](../sources/R2_本文.md)\n",
        )
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_links_in_code_and_external_urls_are_not_citations(self) -> None:
        self._put_source("R2_x.md", _source("R2", "x"))
        self._put(
            "Q1_a.md",
            _question("Q1", "a")
            + "\n```\n[R2](../sources/R2_x.md)\n```\n"
            + "書き方の例 `[R12](../sources/R12_y.md)`\n"
            + "[外](https://github.com/foo/sources/R2_bar)\n",
        )
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("source 'R2' is not cited by any question", errors)
        self.assertNotIn("unknown source 'R12'", errors)

    def test_link_with_title_is_a_citation(self) -> None:
        self._put_source("R1_a.md", _source("R1", "a"))
        self._put("Q1_a.md", _question("Q1", "a") + '[R1](../sources/R1_a.md "Holz")\n')
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_certainty_counts_only_the_facts_section(self) -> None:
        self._put_source("R1_紹介.md", _source("R1", "紹介", read="紹介"))
        self._put_source("R2_本文.md", _source("R2", "本文"))
        self._put(
            "Q1_a.md",
            _question("Q1", "a", certainty="確定", status="確かめ済み")
            + "\n## 出典つきの事実\n\n- 事実 — [R1](../sources/R1_紹介.md)\n"
            + "\n## 反証で落ちた主張\n\n- 主張 — [R2](../sources/R2_本文.md)\n",
        )
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("certainty 確定 but every cited source is read=紹介", errors)

    def test_rejects_certain_answer_with_only_url_facts(self) -> None:
        facts = "\n## 出典つきの事実\n\n- 事実 — [出典](https://example.org/a)\n"
        self._put("Q1_a.md", _question("Q1", "a", certainty="確定", status="確かめ済み") + facts)
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("certainty 確定 but 出典つきの事実 links no source file", errors)
        self._put("Q1_a.md", _question("Q1", "a", certainty="候補") + facts)
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_certain_answer_needs_verified_status(self) -> None:
        self._put_source("R1_a.md", _source("R1", "a"))
        facts = "\n## 出典つきの事実\n\n- 事実 — [R1](../sources/R1_a.md)\n"
        self._put("Q1_a.md", _question("Q1", "a", certainty="確定", status="答えあり") + facts)
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("certainty 確定 needs status 確かめ済み", errors)
        self._put("Q1_a.md", _question("Q1", "a", certainty="候補", status="答えあり") + facts)
        self.assertEqual(qt.run(write=True, root=self.root), [])
        self._put("Q1_a.md", _question("Q1", "a", certainty="確定", status="確かめ済み") + facts)
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_depth_is_optional_and_checked(self) -> None:
        self._put("Q1_a.md", _question("Q1", "a", depth="quick"))
        self.assertEqual(qt.run(write=True, root=self.root), [])
        self._put("Q1_a.md", _question("Q1", "a", depth="ふかく"))
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("depth 'ふかく'", errors)

    def test_rejects_zero_padded_ids(self) -> None:
        self._put_source("R01_b.md", _source("R01", "b"))
        self._put("Q01_a.md", _question("Q01", "a") + "[R01](../sources/R01_b.md)\n")
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("id 'R01'", errors)
        self.assertIn("id 'Q01'", errors)

    def test_rejects_broken_source_files(self) -> None:
        self._put_source("R1_a.md", _source("R1", "a"))
        self._put_source("R1_b.md", _source("R1", "b"))
        self._put_source("R2_c.md", "# 見出しだけ\n")
        self._put_source("R3_d.md", "---\nid: R3\n---\n# d\n")
        self._put_source("R4_e.md", _source("R4", "e", tags="当たり判定"))
        self._put_source("R5_f.md", _source("R5", "f").replace("# f\n", ""))
        self._put_source("R6_g.md", _source("R6", "g").replace("## 条件と限界", "## 限界"))
        self._put("Q1_a.md", _question("Q1", "a") + "".join(f"[R{n}](../sources/R{n}_x.md)\n" for n in range(1, 7)))
        errors = "\n".join(qt.run(write=False, root=self.root))
        for expected in (
            "duplicate id 'R1'",
            "R2_c.md: missing frontmatter",
            "R3_d.md: missing keys",
            "R4_e.md: tags must be [list]",
            "R5_f.md: missing '# ' title line",
            "R6_g.md: missing section '## 条件と限界'",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, errors)

    def test_rejects_missing_frontmatter_and_keys(self) -> None:
        self._put("Q1_x.md", "# 見出しだけ\n")
        self._put("Q2_y.md", "---\nid: Q2\n---\n# y\n")
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("missing frontmatter", errors)
        self.assertIn("missing keys", errors)


    def test_defaults_without_config_skip_item_lookup(self) -> None:
        (self.root / qt.CONFIG_NAME).unlink()
        self._put("Q1_a.md", _question("Q1", "a", owner="Claude", needed_by="[#123]"))
        self.assertEqual(qt.run(write=True, root=self.root), [])

    def test_rejects_unknown_key_bad_types_and_missing_item_file(self) -> None:
        self._config({"owner": ["x"], "check_commands": "make", "item_files": ["roadmap/無い.md"]})
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("unknown key 'owner'", errors)
        self.assertIn("'check_commands' must be a list", errors)
        self._config({"item_files": ["roadmap/無い.md"]})
        errors = "\n".join(qt.run(write=False, root=self.root))
        self.assertIn("item file not found", errors)

    def test_rejects_broken_json_and_missing_tag_list(self) -> None:
        (self.root / qt.CONFIG_NAME).write_text("{", encoding="utf-8")
        self.assertIn("invalid JSON", "\n".join(qt.run(write=False, root=self.root)))
        self._config({})
        (self.root / "research" / "tags.md").unlink()
        self.assertIn("tag list not found", "\n".join(qt.run(write=False, root=self.root)))

    def test_custom_layout_links_are_relative_to_the_tree(self) -> None:
        self._config({"questions_dir": "q", "sources_dir": "src", "tree": "docs/tree.md", "tags": "research/tags.md"})
        (self.root / "q").mkdir()
        (self.root / "src").mkdir()
        (self.root / "src" / "R1_a.md").write_text(_source("R1", "a"), encoding="utf-8")
        (self.root / "q" / "Q1_a.md").write_text(_question("Q1", "a") + "[R1](../src/R1_a.md)\n", encoding="utf-8")
        self.assertEqual(qt.run(write=True, root=self.root), [])
        tree = (self.root / "docs" / "tree.md").read_text(encoding="utf-8")
        self.assertIn("(../q/Q1_a.md)", tree)
        self.assertIn("(../src/R1_a.md)", tree)
        self.assertIn("(../research/tags.md)", tree)

    def test_custom_use_section_is_required(self) -> None:
        self._config({"use_section": "本で使えること"})
        self._put_source("R1_a.md", _source("R1", "a"))
        self._put("Q1_a.md", _question("Q1", "a") + "[R1](../sources/R1_a.md)\n")
        self.assertIn("missing section '## 本で使えること'", "\n".join(qt.run(write=False, root=self.root)))

    def test_cli_root_and_check(self) -> None:
        self._put("Q1_a.md", _question("Q1", "a"))
        script = str(SCRIPTS_DIR / "question_tree.py")
        done = subprocess.run([sys.executable, script, "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        done = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--check"], capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        done = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--print-config"], capture_output=True, text=True
        )
        printed = json.loads(done.stdout)
        self.assertEqual(printed["questions_dir"], str((self.root / "research" / "questions").resolve()))
        self.assertIn("Gemini", printed["owners"])


    def test_rejects_link_to_missing_file_of_an_existing_source(self) -> None:
        self._put_source("R1_a.md", _source("R1", "a"))
        self._put("Q1_a.md", _question("Q1", "a") + "[R1](../sources/R1_a.md) [R1](../sources/R1_typo.md)\n")
        self.assertIn("missing source file", "\n".join(qt.run(write=False, root=self.root)))

    def test_links_to_another_sources_folder_are_not_citations(self) -> None:
        self._put_source("R1_a.md", _source("R1", "a"))
        self._put("Q1_a.md", _question("Q1", "a") + "[R1](../../other/sources/R1_a.md)\n")
        self.assertIn("not cited by any question", "\n".join(qt.run(write=False, root=self.root)))

    def test_rejects_overlapping_and_empty_paths(self) -> None:
        cases = {
            "tree inside questions": {"tree": "research/questions/00_tree.md"},
            "flat questions": {"questions_dir": "research"},
            "same dirs": {"sources_dir": "research/questions"},
            "tree over tags": {"tree": "research/tags.md"},
            "empty tree": {"tree": ""},
        }
        for name, extra in cases.items():
            with self.subTest(name):
                self._config(extra)
                errors = qt.run(write=True, root=self.root)
                self.assertTrue(errors, name)
                self.assertTrue(all("question_tree.json" in e for e in errors), errors)
        self.assertEqual(
            (self.root / "research" / "tags.md").read_text(encoding="utf-8").splitlines()[0], "| タグ | 意味 |"
        )

    def test_rejects_missing_folders_and_root(self) -> None:
        self._config({"questions_dir": "research/question"})
        self.assertIn("folder not found", "\n".join(qt.run(write=True, root=self.root)))
        self.assertFalse((self.root / "research" / "00_問いのツリー.md").exists())
        self.assertIn("root not found", "\n".join(qt.run(write=False, root=self.root / "無い")))

    def test_rejects_empty_owners_blank_and_duplicate_use_section(self) -> None:
        for extra, expected in (
            ({"owners": []}, "'owners' must not be empty"),
            ({"use_section": "  "}, "'use_section' must not be empty"),
            ({"use_section": "条件と限界"}, "'use_section' must differ"),
        ):
            with self.subTest(expected):
                self._config(extra)
                self.assertIn(expected, "\n".join(qt.run(write=False, root=self.root)))

    def test_cli_failures_and_printed_config_is_reusable(self) -> None:
        script = str(SCRIPTS_DIR / "question_tree.py")
        done = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--config", str(self.root / "無い.json")],
            capture_output=True, text=True,
        )
        self.assertEqual(done.returncode, 1)
        self.assertIn("config file not found", done.stdout)
        done = subprocess.run(
            [sys.executable, script, "--root", str(self.root / "無い"), "--print-config"], capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 1)
        done = subprocess.run(
            [sys.executable, script, "--root", str(self.root), "--print-config"], capture_output=True, text=True
        )
        self.assertNotIn("root", json.loads(done.stdout))


if __name__ == "__main__":
    unittest.main()

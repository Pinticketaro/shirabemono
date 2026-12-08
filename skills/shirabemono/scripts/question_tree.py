#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from md_text import LINK_RE, URL_SCHEME_RE, iter_prose_lines

CONFIG_NAME = "question_tree.json"
DEFAULT_CONFIG: Dict[str, object] = {
    "questions_dir": "research/questions",
    "sources_dir": "research/sources",
    "tags": "research/tags.md",
    "tree": "research/00_問いのツリー.md",
    "procedure": "research/調査の手順.md",
    "owners": ["Claude", "ユーザー", "未定"],
    "item_files": [],
    "ideas_file": "",
    "check_commands": [],
    "use_section": "このプロジェクトで使えること",
}
_PATH_KEYS = ("questions_dir", "sources_dir", "tags", "tree", "procedure")
_LIST_KEYS = ("owners", "item_files", "check_commands")
_STR_KEYS = _PATH_KEYS + ("ideas_file", "use_section")

STATUSES = ("まだ", "調査中", "答えあり", "確かめ済み")
CERTAINTIES = ("未検証", "候補", "確定")
DEPTHS = ("quick", "standard", "deep")
REQUIRED_KEYS = ("id", "needed_by", "status", "certainty", "owner", "tags")
SOURCE_KINDS = ("論文", "製品の資料", "ソースコード", "記事")
SOURCE_READS = ("本文", "要旨", "紹介")
SOURCE_REQUIRED_KEYS = ("id", "kind", "url", "read", "read_by", "tags")
SOURCE_SECTIONS = ("読んだ範囲", "要点と数値", "条件と限界")
FACTS_SECTION = "出典つきの事実"

_ID_RE = re.compile(r"^Q[1-9]\d*(?:-[1-9]\d*)*$")
_ITEM_REF_RE = re.compile(r"^#\d+(?:-[a-z])?$")
_TRAILING_COMMENT_RE = re.compile(r"\s+#\s.*$")
_SOURCE_ID_RE = re.compile(r"^R[1-9]\d*$")
_SOURCE_NAME_RE = re.compile(r"^(R\d+)_")
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_TAG_ROW_RE = re.compile(r"^\|\s*([^|\s][^|]*?)\s*\|")
_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)



@dataclass
class Config:
    root: Path
    questions_dir: Path
    sources_dir: Path
    tags: Path
    tree: Path
    procedure: Path
    owners: Tuple[str, ...]
    item_files: Tuple[Path, ...]
    ideas_file: Optional[Path]
    check_commands: Tuple[str, ...]
    use_section: str

    def as_json(self) -> Dict[str, object]:
        return {
            "questions_dir": str(self.questions_dir),
            "sources_dir": str(self.sources_dir),
            "tags": str(self.tags),
            "tree": str(self.tree),
            "procedure": str(self.procedure),
            "owners": list(self.owners),
            "item_files": [str(p) for p in self.item_files],
            "ideas_file": str(self.ideas_file) if self.ideas_file else "",
            "check_commands": list(self.check_commands),
            "use_section": self.use_section,
        }

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if self.root in path.parents else str(path)


def _overlap_errors(
    config_file: Path, root: Path, paths: Dict[str, Path], merged: Dict[str, object]
) -> List[str]:
    errors: List[str] = []
    folders = {"questions_dir": paths["questions_dir"], "sources_dir": paths["sources_dir"]}
    if folders["questions_dir"] == folders["sources_dir"]:
        errors.append(f"{config_file}: 'questions_dir' and 'sources_dir' must differ")
    for key in ("tree", "tags", "procedure"):
        for folder_key, folder in folders.items():
            if paths[key].parent == folder:
                errors.append(f"{config_file}: '{key}' must not be directly in '{folder_key}'")
    others = {"tags": paths["tags"], "procedure": paths["procedure"]}
    others.update({f"item_files[{i}]": (root / str(f)).resolve() for i, f in enumerate(merged["item_files"])})
    if merged["ideas_file"]:
        others["ideas_file"] = (root / str(merged["ideas_file"])).resolve()
    for key, other in others.items():
        if paths["tree"] == other:
            errors.append(f"{config_file}: 'tree' must not be the same file as '{key}'")
    return errors


def load_config(root: Path, config_path: Optional[Path] = None) -> Tuple[Optional[Config], List[str]]:
    root = root.resolve()
    if not root.is_dir():
        return None, [f"{root}: root not found"]
    path = config_path or root / CONFIG_NAME
    raw: Dict[str, object] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return None, [f"{path}: invalid JSON: {exc}"]
        if not isinstance(loaded, dict):
            return None, [f"{path}: must be a JSON object"]
        raw = loaded
    elif config_path is not None:
        return None, [f"{path}: config file not found"]
    errors = [f"{path}: unknown key '{k}'" for k in raw if k not in DEFAULT_CONFIG]
    merged = {**DEFAULT_CONFIG, **raw}
    for key in _STR_KEYS:
        if not isinstance(merged[key], str):
            errors.append(f"{path}: '{key}' must be a string")
    for key in _LIST_KEYS:
        value = merged[key]
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            errors.append(f"{path}: '{key}' must be a list of non-empty strings")
    if not errors:
        for key in _PATH_KEYS:
            if not str(merged[key]).strip():
                errors.append(f"{path}: '{key}' must not be empty")
    if not errors and not merged["owners"]:
        errors.append(f"{path}: 'owners' must not be empty")
    if not errors and not str(merged["use_section"]).strip():
        errors.append(f"{path}: 'use_section' must not be empty")
    if not errors and str(merged["use_section"]).strip() in SOURCE_SECTIONS:
        errors.append(f"{path}: 'use_section' must differ from {list(SOURCE_SECTIONS)}")
    if errors:
        return None, errors
    paths = {k: (root / str(merged[k])).resolve() for k in _PATH_KEYS}
    errors += _overlap_errors(path, root, paths, merged)
    if errors:
        return None, errors
    ideas = str(merged["ideas_file"])
    return (
        Config(
            root=root,
            owners=tuple(merged["owners"]),
            item_files=tuple(root / f for f in merged["item_files"]),
            ideas_file=root / ideas if ideas else None,
            check_commands=tuple(merged["check_commands"]),
            use_section=str(merged["use_section"]).strip(),
            **paths,
        ),
        [],
    )


@dataclass
class Question:
    path: Path
    qid: str
    title: str
    needed_by: List[str] = field(default_factory=list)
    status: str = ""
    certainty: str = ""
    depth: str = ""
    owner: str = ""
    tags: List[str] = field(default_factory=list)
    cited: List[str] = field(default_factory=list)
    cited_in_facts: List[str] = field(default_factory=list)
    missing_files: List[str] = field(default_factory=list)

    @property
    def parent_id(self) -> Optional[str]:
        return self.qid.rsplit("-", 1)[0] if "-" in self.qid else None


@dataclass
class Source:
    path: Path
    rid: str
    title: str
    kind: str
    url: str
    read: str
    read_by: str
    tags: List[str] = field(default_factory=list)
    sections: List[str] = field(default_factory=list)


def _parse_value(raw: str) -> object:
    raw = _TRAILING_COMMENT_RE.sub("", raw).strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        return [v.strip().strip("\"'") for v in inner.split(",") if v.strip()] if inner else []
    return raw.strip("\"'")


def extract_citations(
    body: str, base_dir: Path, sources_dir: Path
) -> Tuple[List[str], List[str], List[str]]:
    sources_dir = sources_dir.resolve()
    missing: List[str] = []
    cited: Set[str] = set()
    in_facts: Set[str] = set()
    section = ""
    for _, line in iter_prose_lines(body):
        heading = _H2_RE.match(line)
        if heading:
            section = heading.group(1)
            continue
        for match in LINK_RE.finditer(line):
            target = match.group(1)
            if URL_SCHEME_RE.match(target):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (base_dir / path_part).resolve()
            src = _SOURCE_NAME_RE.match(resolved.name) if resolved.parent == sources_dir else None
            if src:
                if not resolved.is_file():
                    missing.append(path_part)
                cited.add(src.group(1))
                if section == FACTS_SECTION:
                    in_facts.add(src.group(1))
    return sorted(cited, key=_sort_key), sorted(in_facts, key=_sort_key), missing


def parse_frontmatter(text: str) -> Tuple[Optional[Dict[str, object]], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            data: Dict[str, object] = {}
            for line in lines[1:end]:
                if not line.strip():
                    continue
                key, sep, value = line.partition(":")
                if sep:
                    data[key.strip()] = _parse_value(value)
            return data, "\n".join(lines[end + 1 :])
    return None, text


def load_questions(questions_dir: Path, sources_dir: Path) -> Tuple[List[Question], List[str]]:
    questions: List[Question] = []
    errors: List[str] = []
    if not questions_dir.is_dir():
        return questions, errors
    for path in sorted(questions_dir.glob("*.md")):
        data, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        if data is None:
            errors.append(f"{path}: missing frontmatter")
            continue
        missing = [k for k in REQUIRED_KEYS if k not in data]
        if missing:
            errors.append(f"{path}: missing keys {missing}")
            continue
        h1 = _H1_RE.search(body)
        cited, cited_in_facts, missing_files = extract_citations(body, path.parent, sources_dir)
        needed_by = data["needed_by"]
        tags = data["tags"]
        if not isinstance(needed_by, list) or not isinstance(tags, list):
            errors.append(f"{path}: needed_by and tags must be [list]")
            continue
        questions.append(
            Question(
                path=path,
                qid=str(data["id"]),
                title=h1.group(1) if h1 else "",
                needed_by=needed_by,
                status=str(data["status"]),
                certainty=str(data["certainty"]),
                depth=str(data.get("depth", "")),
                owner=str(data["owner"]),
                tags=tags,
                cited=cited,
                cited_in_facts=cited_in_facts,
                missing_files=missing_files,
            )
        )
    return questions, errors


def load_sources(sources_dir: Path) -> Tuple[List[Source], List[str]]:
    sources: List[Source] = []
    errors: List[str] = []
    if not sources_dir.is_dir():
        return sources, errors
    for path in sorted(sources_dir.glob("*.md")):
        data, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        if data is None:
            errors.append(f"{path}: missing frontmatter")
            continue
        missing = [k for k in SOURCE_REQUIRED_KEYS if k not in data]
        if missing:
            errors.append(f"{path}: missing keys {missing}")
            continue
        tags = data["tags"]
        if not isinstance(tags, list):
            errors.append(f"{path}: tags must be [list]")
            continue
        h1 = _H1_RE.search(body)
        sources.append(
            Source(
                path=path,
                rid=str(data["id"]),
                title=h1.group(1) if h1 else "",
                kind=str(data["kind"]),
                url=str(data["url"]),
                read=str(data["read"]),
                read_by=str(data["read_by"]),
                tags=tags,
                sections=[m.group(1) for _, l in iter_prose_lines(body) for m in [_H2_RE.match(l)] if m],
            )
        )
    return sources, errors


def load_tag_vocabulary(tags_path: Path) -> Set[str]:
    vocab: Set[str] = set()
    if not tags_path.is_file():
        return vocab
    for line in tags_path.read_text(encoding="utf-8").splitlines():
        match = _TAG_ROW_RE.match(line.strip())
        if not match:
            continue
        tag = match.group(1)
        if tag == "タグ" or set(tag) <= {"-", ":"}:
            continue
        vocab.add(tag)
    return vocab


def load_roadmap_items(roadmap_files: Sequence[Path]) -> Set[str]:
    items: Set[str] = set()
    for path in roadmap_files:
        if not path.is_file():
            continue
        hash_col: Optional[int] = None
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped.startswith("|"):
                hash_col = None
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if "#" in cells:
                hash_col = cells.index("#")
            elif hash_col is not None and hash_col < len(cells):
                items.add(cells[hash_col])
    return items


def validate(
    questions: Sequence[Question],
    tag_vocab: Set[str],
    roadmap_items: Optional[Set[str]],
    owners: Sequence[str],
) -> List[str]:
    errors: List[str] = []
    by_id: Dict[str, Question] = {}
    for q in questions:
        if not _ID_RE.match(q.qid):
            errors.append(f"{q.path}: id '{q.qid}' must look like Q1 or Q1-2")
            continue
        if q.qid in by_id:
            errors.append(f"{q.path}: duplicate id '{q.qid}' (also {by_id[q.qid].path.name})")
            continue
        by_id[q.qid] = q
        if not q.path.name.startswith(q.qid + "_"):
            errors.append(f"{q.path}: file name must start with '{q.qid}_'")
        if not q.title:
            errors.append(f"{q.path}: missing '# ' title line")
        if q.status not in STATUSES:
            errors.append(f"{q.path}: status '{q.status}' not in {list(STATUSES)}")
        if q.certainty not in CERTAINTIES:
            errors.append(f"{q.path}: certainty '{q.certainty}' not in {list(CERTAINTIES)}")
        elif q.certainty == "確定" and q.status != "確かめ済み":
            # 理由: 反証にかけていない・確かめられなかった主張が残る答えを「確定」と書くと、確かめ済みと見分けがつかない
            errors.append(f"{q.path}: certainty 確定 needs status 確かめ済み (now '{q.status}'; use 候補, or run mode verify)")
        if q.depth and q.depth not in DEPTHS:
            errors.append(f"{q.path}: depth '{q.depth}' not in {list(DEPTHS)}")
        if q.owner not in owners:
            errors.append(f"{q.path}: owner '{q.owner}' not in {list(owners)}")
        for tag in q.tags:
            if tag not in tag_vocab:
                errors.append(f"{q.path}: tag '{tag}' is not in the tag list")
        for ref in q.needed_by:
            if not _ITEM_REF_RE.match(ref):
                errors.append(f"{q.path}: needed_by '{ref}' must look like #7 or #5-d")
            elif roadmap_items is not None and ref[1:] not in roadmap_items:
                errors.append(f"{q.path}: needed_by '{ref}' not found in item_files")
    for q in by_id.values():
        parent = q.parent_id
        if parent and parent not in by_id:
            errors.append(f"{q.path}: parent '{parent}' does not exist")
    return errors


def validate_sources(
    sources: Sequence[Source],
    questions: Sequence[Question],
    tag_vocab: Set[str],
    owners: Sequence[str],
    use_section: str,
) -> List[str]:
    errors: List[str] = []
    by_id: Dict[str, Source] = {}
    for src in sources:
        if not _SOURCE_ID_RE.match(src.rid):
            errors.append(f"{src.path}: id '{src.rid}' must look like R1")
            continue
        if src.rid in by_id:
            errors.append(f"{src.path}: duplicate id '{src.rid}' (also {by_id[src.rid].path.name})")
            continue
        by_id[src.rid] = src
        if not src.path.name.startswith(src.rid + "_"):
            errors.append(f"{src.path}: file name must start with '{src.rid}_'")
        if not src.title:
            errors.append(f"{src.path}: missing '# ' title line")
        if src.kind not in SOURCE_KINDS:
            errors.append(f"{src.path}: kind '{src.kind}' not in {list(SOURCE_KINDS)}")
        if src.read not in SOURCE_READS:
            errors.append(f"{src.path}: read '{src.read}' not in {list(SOURCE_READS)}")
        if src.read_by not in owners:
            errors.append(f"{src.path}: read_by '{src.read_by}' not in {list(owners)}")
        if not src.url:
            errors.append(f"{src.path}: url is empty")
        for heading in SOURCE_SECTIONS + (use_section,):
            if heading not in src.sections:
                errors.append(f"{src.path}: missing section '## {heading}'")
        for tag in src.tags:
            if tag not in tag_vocab:
                errors.append(f"{src.path}: tag '{tag}' is not in the tag list")
    cited_ids: Set[str] = set()
    for q in questions:
        cited_ids.update(q.cited)
        for rid in q.cited:
            if rid not in by_id:
                errors.append(f"{q.path}: cites unknown source '{rid}'")
        for target in q.missing_files:
            errors.append(f"{q.path}: link to missing source file '{target}'")
        known = [by_id[r] for r in q.cited_in_facts if r in by_id]
        if q.certainty == "確定" and not q.cited_in_facts:
            errors.append(f"{q.path}: certainty 確定 but 出典つきの事実 links no source file")
        elif q.certainty == "確定" and known and all(s.read == "紹介" for s in known):
            errors.append(f"{q.path}: certainty 確定 but every cited source is read=紹介")
    for rid, src in by_id.items():
        if rid not in cited_ids:
            errors.append(f"{src.path}: source '{rid}' is not cited by any question")
    return errors


def _sort_key(item_id: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in item_id[1:].split("-"))


def _link(target: Path, tree_dir: Path) -> str:
    return Path(os.path.relpath(target, tree_dir)).as_posix()


def render_tree(questions: Sequence[Question], sources: Sequence[Source], config: Config) -> str:
    tree_dir = config.tree.parent
    header = (
        "# 問いのツリー\n\n"
        f"このファイルは question_tree.py が `{config.rel(config.questions_dir)}/` から作る。手で直さない。\n"
        f"書き方の決まりは [調査の手順]({_link(config.procedure, tree_dir)})、"
        f"タグは [{config.tags.name}]({_link(config.tags, tree_dir)})。\n\n"
        "## 問い\n\n"
    )
    sources_header = (
        f"\n## 出典\n\n`{config.rel(config.sources_dir)}/` の出典と、それを使っている問い。\n\n"
    )
    by_parent: Dict[Optional[str], List[Question]] = {}
    for q in questions:
        by_parent.setdefault(q.parent_id, []).append(q)
    lines: List[str] = []

    def walk(parent: Optional[str], depth: int) -> None:
        for q in sorted(by_parent.get(parent, []), key=lambda x: _sort_key(x.qid)):
            rel = _link(q.path, tree_dir)
            refs = "・".join(q.needed_by) if q.needed_by else "―"
            tags = "・".join(q.tags) if q.tags else "―"
            lines.append(
                f"{'  ' * depth}- [{q.qid} {q.title}]({rel})："
                f"{q.status}・［{q.certainty}］・{q.owner}・要る項目 {refs}・タグ {tags}"
            )
            walk(q.qid, depth + 1)

    walk(None, 0)
    body = "\n".join(lines) if lines else "（問いはまだない）"
    users: Dict[str, List[str]] = {}
    for q in sorted(questions, key=lambda x: _sort_key(x.qid)):
        for rid in q.cited:
            users.setdefault(rid, []).append(q.qid)
    src_lines = [
        f"- [{s.rid} {s.title}]({_link(s.path, tree_dir)})："
        f"{s.kind}・{s.read}・{s.read_by}・使っている問い {'・'.join(users.get(s.rid, [])) or '―'}"
        for s in sorted(sources, key=lambda x: _sort_key(x.rid))
    ]
    src_body = "\n".join(src_lines) if src_lines else "（出典はまだない）"
    return header + body + "\n" + sources_header + src_body + "\n"


def run(write: bool, root: Path, config_path: Optional[Path] = None) -> List[str]:
    config, errors = load_config(root, config_path)
    if config is None:
        return errors
    missing_dirs = [d for d in (config.questions_dir, config.sources_dir) if not d.is_dir()]
    if missing_dirs:
        return [f"{d}: folder not found (check {CONFIG_NAME})" for d in missing_dirs]
    questions, errors = load_questions(config.questions_dir, config.sources_dir)
    sources, source_errors = load_sources(config.sources_dir)
    errors += source_errors
    if not config.tags.is_file():
        errors.append(f"{config.tags}: tag list not found")
    tag_vocab = load_tag_vocabulary(config.tags)
    errors += validate_sources(sources, questions, tag_vocab, config.owners, config.use_section)
    missing_items = [p for p in config.item_files if not p.is_file()]
    errors += [f"{p}: item file not found" for p in missing_items]
    roadmap_items = load_roadmap_items(config.item_files) if config.item_files else None
    errors += validate(questions, tag_vocab, roadmap_items, config.owners)
    if errors:
        return errors
    expected = render_tree(questions, sources, config)
    if write:
        config.tree.parent.mkdir(parents=True, exist_ok=True)
        config.tree.write_text(expected, encoding="utf-8")
        return []
    current = config.tree.read_text(encoding="utf-8") if config.tree.is_file() else ""
    if current != expected:
        return [f"{config.tree}: out of date (run question_tree.py without --check)"]
    return []


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description="問いのツリーを確かめて作る")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="プロジェクトのフォルダ（既定は今のフォルダ）")
    parser.add_argument("--config", type=Path, default=None, help=f"設定ファイル（既定は <root>/{CONFIG_NAME}）")
    parser.add_argument("--check", action="store_true", help="書かずに、最新かだけを確かめる")
    parser.add_argument("--print-config", action="store_true", help="既定の値を合わせた設定を絶対パスの JSON で出す")
    args = parser.parse_args(argv)
    if args.print_config:
        config, errors = load_config(args.root, args.config)
        if config is None:
            for err in errors:
                print(err)
            return 1
        print(json.dumps(config.as_json(), ensure_ascii=False, indent=2))
        return 0
    errors = run(write=not args.check, root=args.root, config_path=args.config)
    for err in errors:
        print(err)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""SkillDocManager — 管理 Skill MD 文档（文件 + DB 双存储）"""
from __future__ import annotations
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

DOCS_DIR = Path(__file__).parent / "docs"


@dataclass
class SkillDoc:
    name: str
    version: str = "1.0"
    category: str = "diagnosis"
    tags: list[str] = field(default_factory=list)
    applicable_conditions: list[str] = field(default_factory=list)
    related_tools: list[str] = field(default_factory=list)
    body: str = ""              # frontmatter 之后的 Markdown 正文
    raw_content: str = ""       # 完整 MD 原文（含 frontmatter）
    updated_at: str = ""


def _parse_frontmatter(content: str) -> tuple[dict, str]:
    """解析 YAML frontmatter，返回 (meta_dict, body)"""
    if not content.startswith("---"):
        return {}, content
    end = content.find("\n---", 3)
    if end == -1:
        return {}, content
    fm_text = content[3:end].strip()
    body = content[end + 4:].lstrip("\n")
    meta: dict = {}
    # 简单 YAML 解析（避免引入 pyyaml 依赖，仅处理本项目格式）
    current_key = None
    current_list: list | None = None
    for line in fm_text.splitlines():
        if not line.strip():
            continue
        if line.startswith("  - ") or line.startswith("- "):
            item = line.strip().lstrip("- ").strip()
            if current_list is not None:
                current_list.append(item)
        else:
            match = re.match(r'^(\w[\w_]*):\s*(.*)', line)
            if match:
                current_key = match.group(1)
                val = match.group(2).strip()
                # 行内数组格式：tags: [a, b, c]
                inline_list = re.match(r'^\[(.+)\]$', val)
                if inline_list:
                    items = [s.strip().strip('"\'') for s in inline_list.group(1).split(',') if s.strip()]
                    meta[current_key] = items
                    current_list = None
                elif val == "" or val is None:
                    current_list = []
                    meta[current_key] = current_list
                else:
                    meta[current_key] = val.strip('"\'')
                    current_list = None
    return meta, body


def _build_raw_content(doc: SkillDoc) -> str:
    """从 SkillDoc 重建完整 MD 原文"""
    lines = ["---", f"name: {doc.name}", f'version: "{doc.version}"',
             f"category: {doc.category}"]
    if doc.tags:
        lines.append(f"tags: [{', '.join(doc.tags)}]")
    else:
        lines.append("tags: []")
    lines.append("applicable_conditions:")
    for c in doc.applicable_conditions:
        lines.append(f"  - {c}")
    lines.append("related_tools:")
    for t in doc.related_tools:
        lines.append(f"  - {t}")
    lines.append("---")
    lines.append("")
    lines.append(doc.body)
    return "\n".join(lines)


class SkillDocManager:
    """Skill MD 文档管理器：DB 优先，启动时从文件同步"""

    def load_all(self) -> list[SkillDoc]:
        """从 DB 读取所有 Skill 文档（DB 优先，DB 为空时回退到文件）"""
        from models import db as db_mod
        try:
            rows = db_mod.fetchall("SELECT * FROM skill_docs ORDER BY name")
            if rows:
                return [self._row_to_doc(r) for r in rows]
        except Exception as e:
            logger.warning("从 DB 加载 SkillDocs 失败，回退到文件: %s", e)
        # DB 为空或查询失败，从文件加载并顺便同步
        docs = self._load_from_files()
        if docs:
            try:
                self.sync_files_to_db()
            except Exception as e:
                logger.warning("SkillDocs 文件同步到 DB 失败: %s", e)
        return docs

    def get(self, name: str) -> SkillDoc | None:
        from models import db as db_mod
        try:
            row = db_mod.fetchone("SELECT * FROM skill_docs WHERE name=?", (name,))
            if row:
                return self._row_to_doc(row)
        except Exception as e:
            logger.warning("从 DB 获取 SkillDoc '%s' 失败: %s", name, e)
        # fallback: 从文件加载
        for doc in self._load_from_files():
            if doc.name == name:
                return doc
        return None

    def save(self, name: str, content: str) -> None:
        """更新 Skill 文档"""
        from models import db as db_mod
        meta, body = _parse_frontmatter(content)
        now = self._now()
        existing = db_mod.fetchone("SELECT name FROM skill_docs WHERE name=?", (name,))
        if existing:
            db_mod.execute(
                "UPDATE skill_docs SET version=?,category=?,tags=?,applicable_conditions=?,"
                "related_tools=?,content=?,updated_at=? WHERE name=?",
                (
                    meta.get("version", "1.0"),
                    meta.get("category", "diagnosis"),
                    json.dumps(meta.get("tags", []), ensure_ascii=False),
                    json.dumps(meta.get("applicable_conditions", []), ensure_ascii=False),
                    json.dumps(meta.get("related_tools", []), ensure_ascii=False),
                    content,
                    now,
                    name,
                ),
            )
        else:
            self.create(name, content)

    def create(self, name: str, content: str) -> None:
        """新建 Skill 文档"""
        from models import db as db_mod
        meta, body = _parse_frontmatter(content)
        now = self._now()
        db_mod.execute(
            "INSERT INTO skill_docs(name,version,category,tags,applicable_conditions,"
            "related_tools,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                name,
                meta.get("version", "1.0"),
                meta.get("category", "diagnosis"),
                json.dumps(meta.get("tags", []), ensure_ascii=False),
                json.dumps(meta.get("applicable_conditions", []), ensure_ascii=False),
                json.dumps(meta.get("related_tools", []), ensure_ascii=False),
                content,
                now,
                now,
            ),
        )

    def delete(self, name: str) -> None:
        from models import db as db_mod
        db_mod.execute("DELETE FROM skill_docs WHERE name=?", (name,))

    def match_by_incident(self, title: str, description: str) -> list[SkillDoc]:
        """根据告警标题/描述关键词匹配合适的 Skill 文档（双向子串匹配）"""
        text = (title + " " + (description or "")).lower()
        all_docs = self.load_all()
        scored: list[tuple[int, SkillDoc]] = []
        for doc in all_docs:
            score = 0
            for cond in doc.applicable_conditions:
                cond_lower = cond.lower()
                # 1. 完整条件文本包含在告警文本中
                if cond_lower in text:
                    score += 2
                    continue
                # 2. 英文空格分词匹配（适合英文条件）
                en_words = [kw for kw in cond_lower.split() if len(kw) > 2]
                if en_words and any(kw in text for kw in en_words):
                    score += 2
                    continue
                # 3. 中文 N-gram 子串匹配（步长 2~4 字符，适合中文条件）
                for n in (4, 3, 2):
                    if any(cond_lower[i:i+n] in text for i in range(len(cond_lower) - n + 1)):
                        score += 1
                        break
            for tag in doc.tags:
                tag_lower = tag.lower()
                if tag_lower in text or text in tag_lower:
                    score += 1
            if score > 0:
                scored.append((score, doc))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [d for _, d in scored]

    def sync_files_to_db(self) -> int:
        """启动时将 MD 文件同步到 DB（始终以文件内容为准做 upsert）"""
        count = 0
        for md_file in sorted(DOCS_DIR.glob("*.md")):
            content = md_file.read_text(encoding="utf-8")
            meta, _ = _parse_frontmatter(content)
            name = meta.get("name") or md_file.stem
            try:
                self.save(name, content)
                count += 1
                logger.info("SkillDoc '%s' 同步到 DB", name)
            except Exception as e:
                logger.warning("同步 SkillDoc '%s' 失败: %s", name, e)
        return count

    # ──────────── helpers ────────────

    def _load_from_files(self) -> list[SkillDoc]:
        docs = []
        for md_file in sorted(DOCS_DIR.glob("*.md")):
            content = md_file.read_text(encoding="utf-8")
            doc = self._content_to_doc(content)
            if doc:
                docs.append(doc)
        return docs

    def _content_to_doc(self, content: str) -> SkillDoc | None:
        meta, body = _parse_frontmatter(content)
        name = meta.get("name")
        if not name:
            return None
        tags = meta.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        return SkillDoc(
            name=name,
            version=meta.get("version", "1.0"),
            category=meta.get("category", "diagnosis"),
            tags=tags if isinstance(tags, list) else [],
            applicable_conditions=meta.get("applicable_conditions", []),
            related_tools=meta.get("related_tools", []),
            body=body,
            raw_content=content,
            updated_at=self._now(),
        )

    @staticmethod
    def _row_to_doc(row: dict) -> SkillDoc:
        content = row.get("content", "")
        _, body = _parse_frontmatter(content)

        def _j(v):
            if isinstance(v, list):
                return v
            if isinstance(v, str):
                v = v.strip()
                try:
                    result = json.loads(v)
                    return result if isinstance(result, list) else []
                except Exception:
                    # 处理 [a, b, c] 这种非标准 JSON 格式
                    m = re.match(r'^\[(.+)\]$', v)
                    if m:
                        return [s.strip().strip('"\'') for s in m.group(1).split(',') if s.strip()]
                    return []
            return v or []

        return SkillDoc(
            name=row["name"],
            version=row.get("version", "1.0"),
            category=row.get("category", "diagnosis"),
            tags=_j(row.get("tags")),
            applicable_conditions=_j(row.get("applicable_conditions")),
            related_tools=_j(row.get("related_tools")),
            body=body,
            raw_content=content,
            updated_at=row.get("updated_at", ""),
        )

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat()


_manager: SkillDocManager | None = None


def get_skill_doc_manager() -> SkillDocManager:
    global _manager
    if _manager is None:
        _manager = SkillDocManager()
    return _manager

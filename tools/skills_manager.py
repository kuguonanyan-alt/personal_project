"""
技能管理模块
============

职责
----
管理技能（Skills）的加载和使用：
  - 扫描技能目录
  - 加载技能内容
  - 技能匹配和注入

功能
----
- 技能目录扫描
- 技能内容加载
- 关键词匹配
"""

import os
import json
from pathlib import Path
from typing import Dict, List, Optional
from dotenv import load_dotenv


class SkillsManager:
    """技能管理器"""

    def __init__(self, skills_dir: str = "./tools/skills"):
        self.skills_dir = Path(skills_dir)
        self._skills_cache: Dict[str, Dict] = {}
        self._loaded = False
        load_dotenv()

    def scan(self, force_reload: bool = False):
        """
        扫描技能目录

        参数:
            force_reload: 是否强制重新加载
        """
        if self._loaded and not force_reload:
            return

        self._skills_cache.clear()

        if not self.skills_dir.exists():
            print(f"技能目录不存在: {self.skills_dir}")
            self._loaded = True
            return

        for skill_path in self.skills_dir.iterdir():
            if skill_path.is_dir():
                self._load_skill(skill_path)

        self._loaded = True
        print(f"已扫描 {len(self._skills_cache)} 个技能")

    def _load_skill(self, skill_path: Path):
        """加载单个技能"""
        try:
            skill_name = skill_path.name

            # 尝试读取 SKILL.md
            skill_md = skill_path / "SKILL.md"
            if skill_md.exists():
                with open(skill_md, "r", encoding="utf-8") as f:
                    content = f.read()

                # 从内容中提取关键词（简单实现）
                keywords = self._extract_keywords(content)

                self._skills_cache[skill_name] = {
                    "name": skill_name,
                    "content": content,
                    "keywords": keywords,
                    "path": str(skill_path)
                }

        except Exception as e:
            print(f"加载技能失败 {skill_path.name}: {e}")

    def _extract_keywords(self, content: str) -> List[str]:
        """
        从技能内容中提取关键词

        参数:
            content: 技能内容

        返回:
            关键词列表
        """
        keywords = []

        # 简单的关键词提取（可以根据需要扩展）
        # 查找常见的关键词模式
        lines = content.split("\n")
        for line in lines:
            line = line.strip().lower()

            # 查找类似 "关键词: xxx" 的行
            if any(key in line for key in ["关键词", "keywords", "触发词", "triggers"]):
                parts = line.split(":", 1)
                if len(parts) > 1:
                    kw_part = parts[1].strip()
                    for kw in kw_part.split(","):
                        kw = kw.strip()
                        if kw:
                            keywords.append(kw)

        # 移除空值并去重
        keywords = list(set([k for k in keywords if k]))
        return keywords

    def get_skill_content_for_tool(self, skill_name: str) -> Optional[str]:
        """
        获取技能内容，用于注入到工具提示词中

        参数:
            skill_name: 技能名称

        返回:
            技能内容
        """
        self.scan()

        if skill_name in self._skills_cache:
            return self._skills_cache[skill_name]["content"]
        return None

    def match_skills(self, user_input: str) -> List[str]:
        """
        根据用户输入匹配技能

        参数:
            user_input: 用户输入

        返回:
            匹配的技能名称列表
        """
        self.scan()

        matched = []
        text = user_input.lower()

        for name, skill in self._skills_cache.items():
            keywords = skill.get("keywords", [])
            for kw in keywords:
                if kw in text:
                    matched.append(name)
                    break

        return matched

    def list_skills(self) -> List[str]:
        """
        列出所有可用技能

        返回:
            技能名称列表
        """
        self.scan()
        return list(self._skills_cache.keys())


# 全局技能管理器实例
_skills_manager_instance: Optional[SkillsManager] = None


def get_skills_manager(skills_dir: str = "./tools/skills") -> SkillsManager:
    """获取全局技能管理器单例"""
    global _skills_manager_instance
    if _skills_manager_instance is None:
        _skills_manager_instance = SkillsManager(skills_dir)
    return _skills_manager_instance

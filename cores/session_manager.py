"""
会话管理模块
============

职责
----
管理多轮对话的会话状态和上下文记忆，包括：
  - 会话的创建、保存和加载
  - 对话历史的记录和检索
  - 会话持久化到 SQLite 数据库
  - 用户信息关联

功能
----
- 会话上下文记忆（支持最多 N 条历史记录）
- 会话持久化（SQLite 存储）
- 会话统计和分析
"""

import os
import json
import sqlite3
import uuid
from datetime import datetime
from typing import List, Dict, Optional, Any
from pathlib import Path


class SessionManager:
    """会话管理类，负责多轮对话的会话状态管理"""

    def __init__(self, db_path: str = "./data/chat_history.db"):
        """
        初始化会话管理器

        参数:
            db_path: SQLite 数据库文件路径
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._sessions: Dict[str, Dict[str, Any]] = {}  # 内存缓存
        self._max_history = 50  # 最多保留的历史消息数

    def _init_db(self):
        """初始化数据库表结构"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 会话表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                title TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_archived INTEGER DEFAULT 0
            )
        """)

        # 消息表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                role TEXT,
                content TEXT,
                metadata TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (session_id) REFERENCES sessions (id)
            )
        """)

        # 索引
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id)")

        conn.commit()
        conn.close()

    def create_session(self, user_id: Optional[str] = None, title: str = "新对话") -> str:
        """
        创建新会话

        参数:
            user_id: 用户 ID（可选）
            title: 会话标题

        返回:
            session_id: 新会话的 ID
        """
        session_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO sessions (id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, user_id or "", title, now, now)
        )
        conn.commit()
        conn.close()

        # 缓存会话
        self._sessions[session_id] = {
            "id": session_id,
            "user_id": user_id or "",
            "title": title,
            "created_at": now,
            "updated_at": now,
            "messages": []
        }

        return session_id

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """
        获取会话详情

        参数:
            session_id: 会话 ID

        返回:
            会话字典，不存在返回 None
        """
        if session_id in self._sessions:
            return self._sessions[session_id]

        # 从数据库加载
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        session_row = cursor.fetchone()

        if not session_row:
            conn.close()
            return None

        cursor.execute("SELECT * FROM messages WHERE session_id = ? ORDER BY created_at", (session_id,))
        messages = []
        for row in cursor.fetchall():
            try:
                metadata = json.loads(row["metadata"])
            except:
                metadata = {}
            messages.append({
                "role": row["role"],
                "content": row["content"],
                "metadata": metadata,
                "created_at": row["created_at"]
            })

        conn.close()

        session = {
            "id": session_row["id"],
            "user_id": session_row["user_id"],
            "title": session_row["title"],
            "created_at": session_row["created_at"],
            "updated_at": session_row["updated_at"],
            "messages": messages
        }

        self._sessions[session_id] = session
        return session

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        添加消息到会话

        参数:
            session_id: 会话 ID
            role: 角色 ('user' 或 'assistant' 或 'system')
            content: 消息内容
            metadata: 元数据字典
        """
        if session_id not in self._sessions:
            self.get_session(session_id)

        if session_id not in self._sessions:
            # 会话不存在，创建新会话
            self.create_session()
            session_id = list(self._sessions.keys())[-1]

        metadata_str = json.dumps(metadata or {}, ensure_ascii=False)
        now = datetime.now().isoformat()

        # 保存到数据库
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO messages (session_id, role, content, metadata, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, role, content, metadata_str, now)
        )
        cursor.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?",
            (now, session_id)
        )
        conn.commit()
        conn.close()

        # 更新内存缓存
        message = {
            "role": role,
            "content": content,
            "metadata": metadata or {},
            "created_at": now
        }
        self._sessions[session_id]["messages"].append(message)
        self._sessions[session_id]["updated_at"] = now

        # 限制历史长度
        if len(self._sessions[session_id]["messages"]) > self._max_history:
            self._sessions[session_id]["messages"] = \
                self._sessions[session_id]["messages"][-self._max_history:]

    def get_messages(self, session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        获取会话消息

        参数:
            session_id: 会话 ID
            limit: 最多返回的消息数

        返回:
            消息列表
        """
        session = self.get_session(session_id)
        if not session:
            return []
        return session.get("messages", [])[-limit:]

    def list_sessions(self, user_id: Optional[str] = None, include_archived: bool = False) -> List[Dict[str, Any]]:
        """
        列出用户的所有会话

        参数:
            user_id: 用户 ID（可选）
            include_archived: 是否包含归档会话

        返回:
            会话列表
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        query = "SELECT * FROM sessions"
        params = []

        if user_id:
            query += " WHERE user_id = ?"
            params.append(user_id)

        if not include_archived:
            if user_id:
                query += " AND is_archived = 0"
            else:
                query += " WHERE is_archived = 0"

        query += " ORDER BY updated_at DESC"

        cursor.execute(query, params)
        sessions = []
        for row in cursor.fetchall():
            sessions.append({
                "id": row["id"],
                "user_id": row["user_id"],
                "title": row["title"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "is_archived": bool(row["is_archived"])
            })

        conn.close()
        return sessions

    def archive_session(self, session_id: str):
        """归档会话"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("UPDATE sessions SET is_archived = 1 WHERE id = ?", (session_id,))
        conn.commit()
        conn.close()

        if session_id in self._sessions:
            self._sessions[session_id]["is_archived"] = True

    def delete_session(self, session_id: str):
        """删除会话（包括所有消息）"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        cursor.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        conn.commit()
        conn.close()

        if session_id in self._sessions:
            del self._sessions[session_id]


# 全局会话管理器实例
_session_manager_instance: Optional[SessionManager] = None


def get_session_manager() -> SessionManager:
    """获取全局会话管理器单例"""
    global _session_manager_instance
    if _session_manager_instance is None:
        _session_manager_instance = SessionManager()
    return _session_manager_instance

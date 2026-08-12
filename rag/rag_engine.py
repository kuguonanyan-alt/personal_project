"""
RAG 检索增强引擎
================

职责
----
提供知识库管理和混合检索功能：
  - 文档解析和向量化
  - 知识库的创建、删除和管理
  - 混合检索（稠密向量 + 关键词）
  - 智能文本切块

功能
----
- 支持多种文档格式（PDF、TXT、Markdown、JSON、CSV）
- 混合检索策略
- 智能文本切块
- 批量导入和自动更新
"""

import json
import os
import re
import time
from typing import Dict, List, Any, Optional
from pathlib import Path

from dotenv import load_dotenv

# 尝试导入 Milvus 相关库
try:
    from pymilvus import connections, Collection, CollectionSchema, FieldSchema, DataType, utility, Function, FunctionType
except ImportError:
    print("警告：pymilvus 未安装，向量数据库功能不可用")

# 尝试导入 sentence_transformers
try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    print("警告：sentence_transformers 未安装，嵌入功能不可用")

try:
    from pypdf import PdfReader
except ImportError:
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        PdfReader = None

# 加载环境变量
load_dotenv()

# Milvus 连接配置
MILVUS_HOST = os.getenv("MILVUS_HOST", "127.0.0.1")
MILVUS_PORT = int(os.getenv("MILVUS_PORT", "19530"))
MILVUS_ALIAS = os.getenv("MILVUS_ALIAS", "default")

# 嵌入模型配置
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "BAAI/bge-large-zh-v1.5")
EMBEDDING_MODEL_PATH = os.getenv("EMBEDDING_MODEL_PATH", "")


class RagEngine:
    """RAG 引擎主类"""

    def __init__(self):
        self._model = None
        self._embedding_dim = None
        self._collections = {}
        self._chunk_size = int(os.getenv("CHUNK_SIZE", "512"))
        self._chunk_overlap = int(os.getenv("CHUNK_OVERLAP", "64"))
        self._in_memory_kb = {}  # 内存知识库，用于简单模式
        self._ensure_data_dir()

    def _ensure_data_dir(self):
        """确保数据目录存在"""
        Path("./data/knowledge").mkdir(parents=True, exist_ok=True)
        Path("./data/logs").mkdir(parents=True, exist_ok=True)

    def _ensure_milvus_connection(self) -> bool:
        """
        确保连接到 Milvus

        返回:
            是否连接成功
        """
        try:
            # 尝试断开已有连接
            try:
                connections.disconnect(MILVUS_ALIAS)
            except:
                pass

            # 建立新连接
            connections.connect(
                alias=MILVUS_ALIAS,
                host=MILVUS_HOST,
                port=MILVUS_PORT,
                timeout=10
            )
            return True
        except Exception as e:
            print(f"连接 Milvus 失败: {e}")
            return False

    def _get_embedding_model(self):
        """
        获取嵌入模型（延迟加载）

        返回:
            (model, embedding_dim)
        """
        if self._model is not None:
            return self._model, self._embedding_dim

        print("正在加载嵌入模型...")
        try:
            if EMBEDDING_MODEL_PATH and os.path.exists(EMBEDDING_MODEL_PATH):
                self._model = SentenceTransformer(EMBEDDING_MODEL_PATH)
                print(f"模型加载成功（本地路径）: {EMBEDDING_MODEL_PATH}")
            else:
                self._model = SentenceTransformer(EMBEDDING_MODEL_NAME)
                print(f"模型加载成功: {EMBEDDING_MODEL_NAME}")

            self._embedding_dim = self._model.get_sentence_embedding_dimension()
            print(f"向量维度: {self._embedding_dim}")
            return self._model, self._embedding_dim
        except Exception as e:
            print(f"加载嵌入模型失败: {e}")
            raise

    def _validate_collection_name(self, name: str) -> tuple[bool, str]:
        """
        验证集合名称

        返回:
            (是否有效, 清洗后的名称或错误信息)
        """
        if not name or not name.strip():
            return False, "知识库名称不能为空"
        name = name.strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
            return False, "知识库名称不合法：必须以字母或下划线开头，只能包含字母、数字、下划线"
        return True, name

    def create_knowledge_base(self, name: str, description: str = "") -> tuple[bool, str]:
        """
        创建知识库

        参数:
            name: 知识库名称
            description: 描述

        返回:
            (是否成功, 消息)
        """
        valid, result = self._validate_collection_name(name)
        if not valid:
            return False, result

        name = result

        # 尝试使用 Milvus
        if self._ensure_milvus_connection():
            try:
                if utility.has_collection(name, using=MILVUS_ALIAS):
                    return False, f"知识库 '{name}' 已存在"

                try:
                    model, dim = self._get_embedding_model()
                    self._create_collection_schema(name, dim, description)
                    return True, f"知识库 '{name}' 创建成功 (Milvus)"
                except:
                    pass  # 回退到内存模式
            except:
                pass

        # 内存模式
        if name in self._in_memory_kb:
            return False, f"知识库 '{name}' 已存在"

        self._in_memory_kb[name] = {
            "description": description,
            "chunks": []
        }
        return True, f"知识库 '{name}' 创建成功 (内存模式)"

    def _create_collection_schema(self, name: str, dim: int, description: str = ""):
        """
        创建集合 Schema 和索引

        参数:
            name: 集合名称
            dim: 向量维度
            description: 描述
        """
        # 定义字段
        fields = [
            FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
            FieldSchema(name="doc_id", dtype=DataType.VARCHAR, max_length=200),
            FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535, enable_analyzer=True),
            FieldSchema(name="dense_vector", dtype=DataType.FLOAT_VECTOR, dim=dim),
            FieldSchema(name="source", dtype=DataType.VARCHAR, max_length=1000),
            FieldSchema(name="file_type", dtype=DataType.VARCHAR, max_length=50),
            FieldSchema(name="category", dtype=DataType.VARCHAR, max_length=200),
            FieldSchema(name="metadata_json", dtype=DataType.VARCHAR, max_length=65535),
        ]

        schema = CollectionSchema(
            fields=fields,
            description=description or f"知识库 {name}"
        )

        # 创建集合
        collection = Collection(name=name, schema=schema, using=MILVUS_ALIAS)

        # 创建稠密向量索引
        collection.create_index(
            field_name="dense_vector",
            index_params={
                "index_type": "IVF_FLAT",
                "metric_type": "COSINE",
                "params": {"nlist": 128}
            }
        )

        # 加载集合到内存
        collection.load()
        self._collections[name] = collection
        print(f"集合 {name} 创建成功，已加载到内存")

    def delete_knowledge_base(self, name: str) -> tuple[bool, str]:
        """
        删除知识库

        参数:
            name: 知识库名称

        返回:
            (是否成功, 消息)
        """
        valid, result = self._validate_collection_name(name)
        if not valid:
            return False, result

        name = result
        deleted = False
        msg = ""

        # 尝试删除 Milvus 中的
        if self._ensure_milvus_connection():
            try:
                if utility.has_collection(name, using=MILVUS_ALIAS):
                    utility.drop_collection(name, using=MILVUS_ALIAS)
                    if name in self._collections:
                        del self._collections[name]
                    deleted = True
                    msg = f"知识库 '{name}' 已从 Milvus 删除"
            except:
                pass

        # 删除内存中的
        if name in self._in_memory_kb:
            del self._in_memory_kb[name]
            deleted = True
            msg = f"知识库 '{name}' 已从内存删除"

        if deleted:
            return True, msg
        else:
            return False, f"知识库 '{name}' 不存在"

    def list_knowledge_bases(self) -> List[str]:
        """
        列出所有知识库

        返回:
            知识库名称列表
        """
        all_kbs = set()

        # Milvus 中的知识库
        if self._ensure_milvus_connection():
            try:
                for name in utility.list_collections(using=MILVUS_ALIAS):
                    all_kbs.add(name)
            except:
                pass

        # 内存中的知识库
        for name in self._in_memory_kb.keys():
            all_kbs.add(name)

        return sorted(list(all_kbs))

    def _get_collection(self, name: str) -> Optional[Collection]:
        """
        获取集合对象

        参数:
            name: 集合名称

        返回:
            Collection 对象或 None
        """
        if name in self._collections:
            return self._collections[name]

        if not self._ensure_milvus_connection():
            return None

        try:
            if not utility.has_collection(name, using=MILVUS_ALIAS):
                return None

            collection = Collection(name, using=MILVUS_ALIAS)
            collection.load()
            self._collections[name] = collection
            return collection
        except Exception as e:
            print(f"获取集合 {name} 失败: {e}")
            return None

    def _parse_document(self, file_path: str) -> List[Dict[str, Any]]:
        """
        解析文档

        参数:
            file_path: 文件路径

        返回:
            文档块列表
        """
        ext = os.path.splitext(file_path)[1].lower()
        filename = os.path.basename(file_path)

        if ext == ".pdf":
            return self._parse_pdf(file_path, filename)
        elif ext in [".txt", ".md", ".markdown"]:
            return self._parse_text(file_path, filename, ext)
        elif ext == ".json":
            return self._parse_json(file_path, filename)
        elif ext == ".csv":
            return self._parse_csv(file_path, filename)
        else:
            # 默认作为纯文本处理
            return self._parse_text(file_path, filename, ext)

    def _parse_pdf(self, file_path: str, filename: str) -> List[Dict[str, Any]]:
        """解析 PDF 文档"""
        chunks = []
        try:
            if PdfReader is None:
                raise ImportError("需要安装 pypdf 或 PyPDF2")

            reader = PdfReader(file_path)
            full_text = ""

            for page_idx, page in enumerate(reader.pages):
                page_text = page.extract_text() or ""
                full_text += f"\n\n--- 第 {page_idx + 1} 页 ---\n{page_text}"

            # 切块
            text_chunks = self._split_text(full_text)

            for idx, chunk_text in enumerate(text_chunks):
                chunks.append({
                    "doc_id": f"{filename}_p{idx}",
                    "content": chunk_text,
                    "source": filename,
                    "file_type": "pdf",
                    "category": "文档",
                    "metadata_json": json.dumps({"page": idx})
                })

        except Exception as e:
            print(f"解析 PDF 失败: {e}")
            # 失败时尝试返回空或使用替代方法
            pass

        return chunks

    def _parse_text(self, file_path: str, filename: str, ext: str) -> List[Dict[str, Any]]:
        """解析文本文件"""
        chunks = []
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                text = f.read()

            text_chunks = self._split_text(text)

            for idx, chunk_text in enumerate(text_chunks):
                chunks.append({
                    "doc_id": f"{filename}_c{idx}",
                    "content": chunk_text,
                    "source": filename,
                    "file_type": ext.lstrip("."),
                    "category": "文档",
                    "metadata_json": "{}"
                })
        except Exception as e:
            print(f"解析文本文件失败: {e}")

        return chunks

    def _parse_json(self, file_path: str, filename: str) -> List[Dict[str, Any]]:
        """解析 JSON 文件"""
        chunks = []
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 如果是列表，直接处理
            if isinstance(data, list):
                for idx, item in enumerate(data):
                    if isinstance(item, dict):
                        content = json.dumps(item, ensure_ascii=False)
                    else:
                        content = str(item)

                    chunks.append({
                        "doc_id": f"{filename}_i{idx}",
                        "content": content,
                        "source": filename,
                        "file_type": "json",
                        "category": "数据",
                        "metadata_json": "{}"
                    })
            else:
                # 单个对象，转换为文本
                content = json.dumps(data, ensure_ascii=False)
                text_chunks = self._split_text(content)
                for idx, chunk_text in enumerate(text_chunks):
                    chunks.append({
                        "doc_id": f"{filename}_c{idx}",
                        "content": chunk_text,
                        "source": filename,
                        "file_type": "json",
                        "category": "数据",
                        "metadata_json": "{}"
                    })

        except Exception as e:
            print(f"解析 JSON 失败: {e}")

        return chunks

    def _parse_csv(self, file_path: str, filename: str) -> List[Dict[str, Any]]:
        """解析 CSV 文件（简单实现）"""
        chunks = []
        try:
            import csv
            rows = []
            with open(file_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    rows.append(row)

            # 每 10 行作为一个块
            for i in range(0, len(rows), 10):
                batch = rows[i:i+10]
                content = "\n".join([json.dumps(r, ensure_ascii=False) for r in batch])
                chunks.append({
                    "doc_id": f"{filename}_b{i//10}",
                    "content": content,
                    "source": filename,
                    "file_type": "csv",
                    "category": "数据",
                    "metadata_json": "{}"
                })

        except Exception as e:
            print(f"解析 CSV 失败: {e}")

        return chunks

    def _split_text(self, text: str) -> List[str]:
        """
        智能文本切块

        参数:
            text: 原始文本

        返回:
            文本块列表
        """
        text = text.strip()
        if not text:
            return []

        # 先按段落分割
        paragraphs = re.split(r"\n\s*\n", text)
        chunks = []
        current_chunk = ""

        for para in paragraphs:
            if len(current_chunk) + len(para) < self._chunk_size:
                if current_chunk:
                    current_chunk += "\n\n"
                current_chunk += para
            else:
                if current_chunk:
                    chunks.append(current_chunk)

                # 如果单个段落就超过了 chunk_size，强制分割
                if len(para) > self._chunk_size:
                    # 按句子或固定长度分割
                    for i in range(0, len(para), self._chunk_size - self._chunk_overlap):
                        chunk = para[i:i + self._chunk_size]
                        if chunk.strip():
                            chunks.append(chunk)
                    current_chunk = ""
                else:
                    current_chunk = para

        if current_chunk:
            chunks.append(current_chunk)

        return chunks

    def upload_file(self, file_path: str, kb_name: str) -> tuple[bool, str, int]:
        """
        上传文件到知识库

        参数:
            file_path: 文件路径
            kb_name: 知识库名称

        返回:
            (是否成功, 消息, 插入的块数)
        """
        valid, result = self._validate_collection_name(kb_name)
        if not valid:
            return False, result, 0

        kb_name = result

        if not os.path.exists(file_path):
            return False, f"文件不存在: {file_path}", 0

        # 解析文档
        chunks = self._parse_document(file_path)
        if not chunks:
            return False, "未能从文档中提取任何内容", 0

        # 优先尝试 Milvus
        if self._ensure_milvus_connection():
            collection = self._get_collection(kb_name)
            if collection:
                try:
                    model, _ = self._get_embedding_model()
                    inserted_count = self._insert_chunks(collection, chunks, model)
                    return True, f"成功插入 {inserted_count} 个文档块到知识库 '{kb_name}' (Milvus)", inserted_count
                except:
                    pass  # 回退到内存模式

        # 内存模式
        if kb_name in self._in_memory_kb:
            self._in_memory_kb[kb_name]["chunks"].extend(chunks)
            return True, f"成功插入 {len(chunks)} 个文档块到知识库 '{kb_name}' (内存模式)", len(chunks)

        return False, f"知识库 '{kb_name}' 不存在", 0

    def _insert_chunks(self, collection: Collection, chunks: List[Dict[str, Any]], model) -> int:
        """
        将文档块插入集合

        参数:
            collection: Milvus 集合
            chunks: 文档块列表
            model: 嵌入模型

        返回:
            插入的块数
        """
        if not chunks:
            return 0

        inserted_count = 0
        batch_size = 32

        for i in range(0, len(chunks), batch_size):
            batch = chunks[i:i + batch_size]

            # 生成向量
            texts = [chunk["content"] for chunk in batch]
            embeddings = model.encode(texts)

            # 准备数据
            entities = []
            for idx, chunk in enumerate(batch):
                entities.append({
                    "doc_id": chunk["doc_id"],
                    "content": chunk["content"],
                    "dense_vector": embeddings[idx].tolist(),
                    "source": chunk["source"],
                    "file_type": chunk["file_type"],
                    "category": chunk["category"],
                    "metadata_json": chunk["metadata_json"]
                })

            # 插入
            if entities:
                collection.insert(entities)
                inserted_count += len(entities)
                print(f"已插入 {inserted_count}/{len(chunks)} 个文档块")

        # 刷新使数据生效
        collection.flush()
        collection.load()

        return inserted_count

    def hybrid_search(
        self,
        query: str,
        kb_name: str,
        top_k: int = 5,
        dense_weight: float = 0.7,
        keyword_weight: float = 0.3,
        min_score: float = 0.2
    ) -> List[Dict[str, Any]]:
        """
        混合检索（稠密向量 + 关键词）

        参数:
            query: 查询文本
            kb_name: 知识库名称
            top_k: 返回结果数
            dense_weight: 稠密向量权重
            keyword_weight: 关键词权重
            min_score: 最小得分阈值

        返回:
            检索结果列表
        """
        valid, result = self._validate_collection_name(kb_name)
        if not valid:
            return []

        kb_name = result

        # 尝试 Milvus 检索
        collection = self._get_collection(kb_name)
        if collection:
            try:
                # 1. 稠密检索
                dense_results = self._dense_search(query, collection, top_k * 2)

                # 2. 关键词检索（简单实现）
                keyword_results = self._keyword_search(query, collection, top_k * 2)

                # 3. 结果融合
                merged = self._merge_results(
                    dense_results,
                    keyword_results,
                    dense_weight,
                    keyword_weight,
                    top_k,
                    min_score
                )

                if merged:
                    return merged
            except:
                pass

        # 内存模式检索（简单关键词匹配）
        if kb_name in self._in_memory_kb:
            chunks = self._in_memory_kb[kb_name]["chunks"]
            if not chunks:
                return []

            # 简单关键词匹配
            keywords = re.split(r"\s+", query.lower())
            keywords = [k for k in keywords if len(k) > 0]

            results = []
            for chunk in chunks:
                content = chunk.get("content", "").lower()
                if any(k in content for k in keywords):
                    score = sum(1 for k in keywords if k in content) / max(len(keywords), 1)
                    results.append({
                        "score": score,
                        "doc_id": chunk.get("doc_id"),
                        "content": chunk.get("content"),
                        "source": chunk.get("source", "未知"),
                        "file_type": chunk.get("file_type"),
                        "category": chunk.get("category"),
                        "metadata_json": chunk.get("metadata_json", "{}"),
                        "type": "keyword"
                    })

            # 排序并返回
            results.sort(key=lambda x: x["score"], reverse=True)
            return results[:top_k]

        return []

    def _dense_search(self, query: str, collection: Collection, top_k: int) -> List[Dict[str, Any]]:
        """稠密向量检索"""
        model, _ = self._get_embedding_model()
        query_embedding = model.encode([query])[0]

        results = collection.search(
            data=[query_embedding.tolist()],
            anns_field="dense_vector",
            param={"metric_type": "COSINE", "params": {"nprobe": 10}},
            limit=top_k,
            output_fields=["doc_id", "content", "source", "file_type", "category", "metadata_json"]
        )

        parsed = []
        if results:
            for hit in results[0]:
                parsed.append({
                    "score": float(hit.score),
                    "doc_id": hit.entity.get("doc_id"),
                    "content": hit.entity.get("content"),
                    "source": hit.entity.get("source"),
                    "file_type": hit.entity.get("file_type"),
                    "category": hit.entity.get("category"),
                    "metadata_json": hit.entity.get("metadata_json"),
                    "type": "dense"
                })

        return parsed

    def _keyword_search(self, query: str, collection: Collection, top_k: int) -> List[Dict[str, Any]]:
        """关键词检索（简单实现）"""
        keywords = re.split(r"\s+", query.lower())
        keywords = [k for k in keywords if len(k) > 0]

        if not keywords:
            return []

        # 构建 LIKE 表达式
        like_terms = [f"content LIKE '%{k}%'" for k in keywords[:5]]  # 最多5个关键词
        expr = " OR ".join(like_terms) if like_terms else "id >= 0"

        try:
            results = collection.query(
                expr=expr,
                output_fields=["doc_id", "content", "source", "file_type", "category", "metadata_json"],
                limit=top_k
            )

            parsed = []
            for item in results:
                # 计算简单的关键词匹配得分
                content = item.get("content", "").lower()
                match_count = sum(1 for k in keywords if k in content)
                score = match_count / max(len(keywords), 1)

                parsed.append({
                    "score": score,
                    "doc_id": item.get("doc_id"),
                    "content": item.get("content"),
                    "source": item.get("source"),
                    "file_type": item.get("file_type"),
                    "category": item.get("category"),
                    "metadata_json": item.get("metadata_json"),
                    "type": "keyword"
                })

            # 按得分排序
            parsed.sort(key=lambda x: x["score"], reverse=True)
            return parsed[:top_k]

        except Exception as e:
            print(f"关键词检索失败: {e}")
            return []

    def _merge_results(
        self,
        dense_results: List[Dict[str, Any]],
        keyword_results: List[Dict[str, Any]],
        dense_weight: float,
        keyword_weight: float,
        top_k: int,
        min_score: float
    ) -> List[Dict[str, Any]]:
        """合并检索结果"""
        # 归一化稠密检索得分
        if dense_results:
            max_dense = max(r["score"] for r in dense_results)
            min_dense = min(r["score"] for r in dense_results)
            dense_range = max(max_dense - min_dense, 1e-6)
            for r in dense_results:
                r["normalized_score"] = (r["score"] - min_dense) / dense_range

        # 归一化关键词得分
        if keyword_results:
            max_keyword = max(r["score"] for r in keyword_results)
            min_keyword = min(r["score"] for r in keyword_results)
            keyword_range = max(max_keyword - min_keyword, 1e-6)
            for r in keyword_results:
                r["normalized_score"] = (r["score"] - min_keyword) / keyword_range

        # 合并结果，去重
        merged_dict = {}

        for r in dense_results:
            key = r["doc_id"] or r["content"][:50]
            if key not in merged_dict:
                merged_dict[key] = {
                    **r,
                    "final_score": r["normalized_score"] * dense_weight
                }

        for r in keyword_results:
            key = r["doc_id"] or r["content"][:50]
            if key in merged_dict:
                # 已有，累加得分
                merged_dict[key]["final_score"] += r["normalized_score"] * keyword_weight
            else:
                merged_dict[key] = {
                    **r,
                    "final_score": r["normalized_score"] * keyword_weight
                }

        # 排序和筛选
        merged_list = list(merged_dict.values())
        merged_list.sort(key=lambda x: x["final_score"], reverse=True)

        # 过滤掉得分过低的结果
        merged_list = [r for r in merged_list if r["final_score"] >= min_score]

        return merged_list[:top_k]


# 全局 RAG 引擎实例
_rag_engine_instance: Optional[RagEngine] = None


def get_rag_engine() -> RagEngine:
    """获取全局 RAG 引擎单例"""
    global _rag_engine_instance
    if _rag_engine_instance is None:
        _rag_engine_instance = RagEngine()
    return _rag_engine_instance

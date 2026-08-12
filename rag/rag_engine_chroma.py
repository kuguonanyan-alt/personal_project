"""
RAG 检索增强引擎（轻量版）
==============================

基于 sentence_transformers + numpy 的轻量级向量检索引擎。
支持多级降级：神经嵌入 → TF-IDF，确保离线可用。

特性：
  - 优先使用 BGE 嵌入模型（支持中文）
  - 降级使用本地缓存的 MiniLM 模型
  - 最终降级为 TF-IDF（无需下载，纯 numpy）
  - 余弦相似度检索
  - JSON 持久化存储
  - 支持混合检索（向量 + 关键词）
"""

import json
import os
import re
import time
import hashlib
import math
from collections import Counter
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

# 在导入任何 ML 库之前设置 HuggingFace 镜像和离线模式
# 避免 SentenceTransformer 加载时连接 huggingface.co 超时
_hf_endpoint = os.getenv("HF_ENDPOINT", "")
if _hf_endpoint:
    os.environ["HF_ENDPOINT"] = _hf_endpoint

# 检查本地是否有模型缓存，有则启用离线模式跳过网络验证
_project_root = Path(__file__).resolve().parent.parent
_model_cache = _project_root / "data" / "models"
if _model_cache.exists():
    _has_cached_model = any(_model_cache.iterdir())
    if _has_cached_model:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

import numpy as np

# 嵌入模型配置
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "BAAI/bge-large-zh-v1.5")
DATA_DIR = os.getenv("VECTOR_DATA_DIR", "./data/vector_store")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "512"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "64"))

# 模型降级链：依次尝试
MODEL_FALLBACK_CHAIN = [
    "BAAI/bge-large-zh-v1.5",
    "sentence-transformers/all-MiniLM-L6-v2",
]


class TfidfEmbedder:
    """TF-IDF 向量化器（纯 numpy 实现，无需外部模型）
    
    作为神经嵌入模型的降级方案，使用 TF-IDF + 哈希技巧生成固定维度向量。
    支持 unigram + bigram + trigram 组合分词，提高中文匹配效果。
    """

    def __init__(self, dim: int = 2048):
        self.dim = dim
        self.vocab: Dict[str, int] = {}
        self.idf: np.ndarray = np.zeros(dim, dtype=np.float32)
        self.doc_count = 0
        self._fitted = False

    def _tokenize(self, text: str) -> List[str]:
        """分词：unigram + bigram + trigram 组合，兼顾准确度和召回率"""
        text = text.lower().strip()
        tokens = []
        # 英文/数字分词
        for word in re.findall(r'[a-zA-Z0-9_]+', text):
            tokens.append(word)
            if len(word) > 2:
                for i in range(len(word) - 1):
                    tokens.append(word[i:i+2])
                for i in range(len(word) - 2):
                    tokens.append(word[i:i+3])
        # 中文分词：unigram + bigram + trigram
        chinese = re.sub(r'[a-zA-Z0-9_]+', ' ', text)
        for seg in chinese.split():
            if not seg:
                continue
            # unigram（单字）
            for ch in seg:
                tokens.append(ch)
            # bigram
            if len(seg) >= 2:
                for i in range(len(seg) - 1):
                    tokens.append(seg[i:i+2])
            # trigram
            if len(seg) >= 3:
                for i in range(len(seg) - 2):
                    tokens.append(seg[i:i+3])
        return tokens

    def fit(self, documents: List[str]):
        """在文档集合上拟合 TF-IDF"""
        self.doc_count = len(documents)
        df = np.zeros(self.dim, dtype=np.float32)

        for doc in documents:
            tokens = set(self._tokenize(doc))
            for token in tokens:
                idx = self._hash_token(token)
                df[idx] += 1

        # 计算 IDF
        self.idf = np.log((self.doc_count + 1) / (df + 1)) + 1
        self._fitted = True

    def _hash_token(self, token: str) -> int:
        """将 token 哈希到固定维度"""
        h = hashlib.md5(token.encode('utf-8')).hexdigest()
        return int(h[:8], 16) % self.dim

    def encode(self, texts: List[str]) -> np.ndarray:
        """将文本列表编码为向量矩阵"""
        if not self._fitted:
            self.fit(texts)

        vectors = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            tokens = self._tokenize(text)
            if not tokens:
                continue
            tf = np.zeros(self.dim, dtype=np.float32)
            token_counts = Counter(tokens)
            total = len(tokens)
            for token, count in token_counts.items():
                idx = self._hash_token(token)
                tf[idx] += count / total

            vector = tf * self.idf
            norm = np.linalg.norm(vector)
            if norm > 0:
                vector = vector / norm
            vectors[i] = vector

        return vectors


class SimpleVectorStore:
    """简单的向量存储"""

    def __init__(self, persist_dir: str):
        self.persist_dir = persist_dir
        self.collections: Dict[str, Dict[str, Any]] = {}
        self._ensure_dir()

    def _ensure_dir(self):
        """确保目录存在"""
        Path(self.persist_dir).mkdir(parents=True, exist_ok=True)

    def get_collection(self, name: str) -> Dict[str, Any]:
        """获取或创建集合"""
        if name not in self.collections:
            self.collections[name] = self._load_collection(name)
        return self.collections[name]

    def save_collection(self, name: str):
        """保存集合到磁盘"""
        if name in self.collections:
            collection = self.collections[name]
            filepath = os.path.join(self.persist_dir, f"{name}.json")
            # 将 numpy 数组转为列表
            save_data = {
                "name": collection["name"],
                "vectors": {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in collection.get("vectors", {}).items()},
                "documents": collection.get("documents", {}),
                "metadatas": collection.get("metadatas", {}),
                "created_at": collection.get("created_at", time.time())
            }
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(save_data, f, ensure_ascii=False)

    def _load_collection(self, name: str) -> Dict[str, Any]:
        """从磁盘加载集合"""
        filepath = os.path.join(self.persist_dir, f"{name}.json")
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                # 将列表转为 numpy 数组
                data["vectors"] = {k: np.array(v, dtype=np.float32) for k, v in data.get("vectors", {}).items()}
                return data
            except Exception as e:
                print(f"加载集合 {name} 失败: {e}")

        # 返回空集合
        return {
            "name": name,
            "vectors": {},
            "documents": {},
            "metadatas": {},
            "created_at": time.time()
        }

    def list_collections(self) -> List[str]:
        """列出所有集合"""
        collections = set(self.collections.keys())

        # 同时检查磁盘上的文件
        if os.path.exists(self.persist_dir):
            for f in Path(self.persist_dir).glob("*.json"):
                collections.add(f.stem)

        return sorted(list(collections))

    def delete_collection(self, name: str):
        """删除集合"""
        if name in self.collections:
            del self.collections[name]

        filepath = os.path.join(self.persist_dir, f"{name}.json")
        if os.path.exists(filepath):
            os.remove(filepath)

    def add_documents(
        self,
        collection_name: str,
        ids: List[str],
        documents: List[str],
        embeddings: List[List[float]],
        metadatas: List[Dict[str, Any]]
    ):
        """添加文档到集合"""
        collection = self.get_collection(collection_name)

        for i, doc_id in enumerate(ids):
            collection["vectors"][doc_id] = np.array(embeddings[i], dtype=np.float32)
            collection["documents"][doc_id] = documents[i]
            collection["metadatas"][doc_id] = metadatas[i]

        self.save_collection(collection_name)

    def query(
        self,
        collection_name: str,
        query_embedding: List[float],
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """查询最相似的文档"""
        collection = self.get_collection(collection_name)

        if not collection["vectors"]:
            return []

        query_vec = np.array(query_embedding, dtype=np.float32)

        # 计算余弦相似度
        results = []
        for doc_id, doc_vec in collection["vectors"].items():
            similarity = self._cosine_similarity(query_vec, doc_vec)
            results.append({
                "doc_id": doc_id,
                "similarity": float(similarity),
                "document": collection["documents"].get(doc_id, ""),
                "metadata": collection["metadatas"].get(doc_id, {})
            })

        # 按相似度排序
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results[:top_k]

    def _cosine_similarity(self, a: np.ndarray, b: np.ndarray) -> float:
        """计算余弦相似度"""
        dot_product = np.dot(a, b)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)

        if norm_a == 0 or norm_b == 0:
            return 0.0

        return dot_product / (norm_a * norm_b)


class SimpleRagEngine:
    """轻量级 RAG 引擎（支持多级降级）"""

    def __init__(self):
        self._model = None
        self._model_type = None  # "neural" 或 "tfidf"
        self._store = SimpleVectorStore(DATA_DIR)
        self._chunk_size = CHUNK_SIZE
        self._chunk_overlap = CHUNK_OVERLAP
        self._separators = None  # 自定义分割标识符列表
        self._tfidf_embedder = TfidfEmbedder(dim=512)
        self._ensure_dirs()

    def _ensure_dirs(self):
        """确保目录存在"""
        Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
        Path("./data/logs").mkdir(parents=True, exist_ok=True)

    def _get_embedding_model(self):
        """获取嵌入模型（带降级链）

        环境变量 HF_ENDPOINT / HF_HUB_OFFLINE 已在模块顶部设置，
        此处只需依次尝试加载模型。
        """
        if self._model is not None:
            return self._model

        print("正在加载嵌入模型...")

        if os.getenv("HF_HUB_OFFLINE") == "1":
            print("  已启用离线模式（使用本地缓存）")

        # 尝试神经嵌入模型
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            print("sentence_transformers 未安装，使用 TF-IDF 降级方案")
            self._model_type = "tfidf"
            self._model = self._tfidf_embedder
            return self._model

        # 按降级链依次尝试
        models_to_try = [EMBEDDING_MODEL_NAME] + [
            m for m in MODEL_FALLBACK_CHAIN if m != EMBEDDING_MODEL_NAME
        ]

        # 模型缓存目录
        cache_dir = str(_model_cache)
        os.makedirs(cache_dir, exist_ok=True)

        for model_name in models_to_try:
            try:
                print(f"  尝试加载模型: {model_name}")
                # local_files_only=True 强制使用本地缓存，不发起网络请求
                model = SentenceTransformer(
                    model_name,
                    cache_folder=cache_dir,
                    local_files_only=True
                )
                self._model = model
                self._model_type = "neural"
                print(f"  ✅ 嵌入模型加载成功: {model_name}")
                return self._model
            except Exception as e:
                print(f"  ⚠️ 模型 {model_name} 加载失败: {type(e).__name__}")
                continue

        # 所有神经模型都失败，降级为 TF-IDF
        print("  ℹ️ 所有神经模型加载失败，使用 TF-IDF 降级方案")
        self._model_type = "tfidf"
        self._model = self._tfidf_embedder
        return self._model

    def _encode(self, texts: List[str], fit: bool = False) -> List[List[float]]:
        """统一的编码接口，返回 Python list 格式的嵌入向量
        
        参数:
            texts: 要编码的文本列表
            fit: 是否允许拟合 TF-IDF（上传时为 True，搜索时为 False）
        """
        model = self._get_embedding_model()

        if self._model_type == "neural":
            # 神经模型：直接编码
            embeddings = model.encode(texts)
            if isinstance(embeddings, np.ndarray):
                return embeddings.tolist()
            return [list(emb) for emb in embeddings]
        else:
            # TF-IDF 降级方案
            if fit and not self._tfidf_embedder._fitted:
                self._tfidf_embedder.fit(texts)
            elif not self._tfidf_embedder._fitted:
                # 搜索时如果未拟合，从所有知识库加载文档进行拟合
                all_docs = []
                for kb_name in self._store.list_collections():
                    collection = self._store.get_collection(kb_name)
                    for doc_content in collection["documents"].values():
                        all_docs.append(doc_content)
                if all_docs:
                    self._tfidf_embedder.fit(all_docs)
                else:
                    self._tfidf_embedder.fit(texts)
            embeddings = self._tfidf_embedder.encode(texts)
            return embeddings.tolist()

    def _validate_name(self, name: str) -> Tuple[bool, str]:
        """验证名称（允许中文、字母、数字、下划线、连字符）"""
        if not name or not name.strip():
            return False, "名称不能为空"
        name = name.strip()
        # 允许中文、字母、数字、下划线、连字符
        if not re.match(r"^[\u4e00-\u9fa5A-Za-z_][\u4e00-\u9fa5A-Za-z0-9_\-]*$", name):
            return False, "名称不合法：只能包含中文、字母、数字、下划线、连字符"
        return True, name

    def create_knowledge_base(self, name: str, description: str = "") -> Tuple[bool, str]:
        """创建知识库"""
        valid, result = self._validate_name(name)
        if not valid:
            return False, result

        name = result
        try:
            self._store.get_collection(name)
            return True, f"知识库 '{name}' 创建成功"
        except Exception as e:
            return False, f"创建失败: {str(e)}"

    def delete_knowledge_base(self, name: str) -> Tuple[bool, str]:
        """删除知识库"""
        valid, result = self._validate_name(name)
        if not valid:
            return False, result

        name = result
        try:
            self._store.delete_collection(name)
            return True, f"知识库 '{name}' 已删除"
        except Exception as e:
            return False, f"删除失败: {str(e)}"

    def list_knowledge_bases(self) -> List[str]:
        """列出所有知识库"""
        return self._store.list_collections()

    def _parse_document(self, file_path: str) -> List[Dict[str, Any]]:
        """解析文档"""
        ext = os.path.splitext(file_path)[1].lower()
        filename = os.path.basename(file_path)

        parsers = {
            ".txt": self._parse_text,
            ".md": self._parse_text,
            ".markdown": self._parse_text,
            ".json": self._parse_json,
            ".csv": self._parse_csv,
        }

        parser = parsers.get(ext, self._parse_text)
        return parser(file_path, filename, ext)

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
            print(f"解析文本失败: {e}")

        return chunks

    def _parse_json(self, file_path: str, filename: str, ext: str) -> List[Dict[str, Any]]:
        """解析 JSON 文件"""
        chunks = []
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if isinstance(data, list):
                for idx, item in enumerate(data):
                    content = json.dumps(item, ensure_ascii=False) if isinstance(item, dict) else str(item)
                    chunks.append({
                        "doc_id": f"{filename}_i{idx}",
                        "content": content,
                        "source": filename,
                        "file_type": "json",
                        "category": "数据",
                        "metadata_json": "{}"
                    })
            else:
                content = json.dumps(data, ensure_ascii=False)
                for idx, chunk_text in enumerate(self._split_text(content)):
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

    def _parse_csv(self, file_path: str, filename: str, ext: str) -> List[Dict[str, Any]]:
        """解析 CSV 文件"""
        chunks = []
        try:
            import csv
            with open(file_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)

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

    @staticmethod
    def _parse_separators(sep_str: str) -> List[str]:
        """将用户输入的分割标识符字符串解析为列表

        输入格式: 逗号分隔，支持 \\n \\t \\r 转义符
        示例: "\\n,\\n\\n,!" → ["\\n", "\\n\\n", "!"]
        """
        if not sep_str or not sep_str.strip():
            return []

        # 转义符映射表，手动替换避免 unicode_escape 对单独 \ 报错
        escape_map = {
            r"\n": "\n",
            r"\t": "\t",
            r"\r": "\r",
        }

        raw_list = sep_str.split(",")
        result = []
        for s in raw_list:
            s = s.strip()
            if not s:
                continue
            # 逐个替换转义符
            for esc, real in escape_map.items():
                s = s.replace(esc, real)
            result.append(s)
        return result

    def _split_text(self, text: str, chunk_size: int = None, chunk_overlap: int = None, separators: List[str] = None) -> List[str]:
        """智能文本切块

        Args:
            text: 待切割文本
            chunk_size: 最大块大小（字符数），None 时使用默认值
            chunk_overlap: 块间重叠字符数，None 时使用默认值
            separators: 自定义分割标识符列表，优先按标识符切割
        """
        text = text.strip()
        if not text:
            return []

        cs = chunk_size or self._chunk_size
        co = chunk_overlap if chunk_overlap is not None else self._chunk_overlap
        seps = separators if separators is not None else self._separators

        # 优先按自定义分隔符切割
        if seps:
            # 构建正则：按任意分隔符切割（转义特殊字符）
            escaped = [re.escape(s) for s in seps if s]
            if escaped:
                pattern = "|".join(escaped)
                segments = re.split(pattern, text)
                segments = [s.strip() for s in segments if s.strip()]
            else:
                segments = re.split(r"\n\s*\n", text)
        else:
            segments = re.split(r"\n\s*\n", text)

        # 将段落组装为不超过 cs 的块
        chunks = []
        current_chunk = ""

        for para in segments:
            if len(current_chunk) + len(para) < cs:
                if current_chunk:
                    current_chunk += "\n\n"
                current_chunk += para
            else:
                if current_chunk:
                    chunks.append(current_chunk)

                if len(para) > cs:
                    for i in range(0, len(para), cs - co):
                        chunk = para[i:i + cs]
                        if chunk.strip():
                            chunks.append(chunk)
                    current_chunk = ""
                else:
                    current_chunk = para

        if current_chunk:
            chunks.append(current_chunk)

        return chunks

    def preview_chunks(self, file_path: str, chunk_size: int = None, chunk_overlap: int = None, separators: List[str] = None) -> List[Dict[str, Any]]:
        """预览文件切割结果（不上传，仅返回切割后的文档块）

        Args:
            file_path: 文件路径
            chunk_size: 最大块大小
            chunk_overlap: 块间重叠
            separators: 自定义分割标识符列表

        Returns:
            文档块列表，每项包含 index/content/char_count 字段
        """
        if not os.path.exists(file_path):
            return []

        # 临时使用传入的参数切割
        original_size = self._chunk_size
        original_overlap = self._chunk_overlap
        original_seps = self._separators
        if chunk_size:
            self._chunk_size = chunk_size
        if chunk_overlap is not None:
            self._chunk_overlap = chunk_overlap
        if separators is not None:
            self._separators = separators

        try:
            chunks = self._parse_document(file_path)
        finally:
            self._chunk_size = original_size
            self._chunk_overlap = original_overlap
            self._separators = original_seps

        return [
            {
                "index": idx,
                "content": chunk["content"],
                "char_count": len(chunk["content"])
            }
            for idx, chunk in enumerate(chunks)
        ]

    def upload_file(self, file_path: str, kb_name: str, chunk_size: int = None, chunk_overlap: int = None, separators: List[str] = None) -> Tuple[bool, str, int]:
        """上传文件到知识库

        Args:
            file_path: 文件路径
            kb_name: 知识库名称
            chunk_size: 最大块大小（None 用默认值）
            chunk_overlap: 块间重叠（None 用默认值）
            separators: 自定义分割标识符列表
        """
        valid, result = self._validate_name(kb_name)
        if not valid:
            return False, result, 0

        kb_name = result

        if not os.path.exists(file_path):
            return False, f"文件不存在: {file_path}", 0

        # 临时使用传入的切割参数
        original_size = self._chunk_size
        original_overlap = self._chunk_overlap
        original_seps = self._separators
        if chunk_size:
            self._chunk_size = chunk_size
        if chunk_overlap is not None:
            self._chunk_overlap = chunk_overlap
        if separators is not None:
            self._separators = separators

        try:
            chunks = self._parse_document(file_path)
        finally:
            self._chunk_size = original_size
            self._chunk_overlap = original_overlap
            self._separators = original_seps

        if not chunks:
            return False, "未能提取任何内容", 0

        try:
            # 如果使用 TF-IDF 降级，重新拟合所有文档以保证一致性
            if self._model_type == "tfidf":
                all_docs = []
                for kb in self._store.list_collections():
                    coll = self._store.get_collection(kb)
                    for doc_content in coll["documents"].values():
                        all_docs.append(doc_content)
                # 加入当前待上传的文档
                for chunk in chunks:
                    all_docs.append(chunk["content"])
                self._tfidf_embedder.fit(all_docs)

            # 批量编码所有文档块
            contents = [chunk["content"] for chunk in chunks]
            all_embeddings = self._encode(contents, fit=False)

            ids = []
            documents = []
            embeddings = []
            metadatas = []

            for i, chunk in enumerate(chunks):
                ids.append(chunk["doc_id"])
                documents.append(chunk["content"])
                embeddings.append(all_embeddings[i])
                metadatas.append({
                    "source": chunk["source"],
                    "file_type": chunk["file_type"],
                    "category": chunk["category"],
                    "doc_id": chunk["doc_id"]
                })

            self._store.add_documents(kb_name, ids, documents, embeddings, metadatas)
            return True, f"成功插入 {len(chunks)} 个文档块", len(chunks)
        except Exception as e:
            print(f"上传失败: {e}")
            import traceback
            traceback.print_exc()
            return False, f"上传失败: {str(e)}", 0

    def hybrid_search(
        self,
        query: str,
        kb_name: str,
        top_k: int = 5,
        min_score: float = 0.1
    ) -> List[Dict[str, Any]]:
        """混合检索（神经嵌入用向量+关键词，TF-IDF 优先关键词检索）"""
        valid, result = self._validate_name(kb_name)
        if not valid:
            return []

        kb_name = result

        try:
            if self._model_type == "tfidf":
                # TF-IDF 模式：优先使用关键词检索，向量检索作为补充
                keyword_results = self._keyword_search(query, kb_name, top_k)
                
                # 如果关键词检索有结果，直接返回
                if keyword_results:
                    return keyword_results
                
                # 关键词无结果，尝试向量检索
                query_embedding = self._encode([query])[0]
                vector_results = self._store.query(kb_name, query_embedding, top_k=top_k * 2)
                if vector_results:
                    parsed = []
                    for r in vector_results:
                        score = r["similarity"]
                        if score >= min_score:
                            parsed.append({
                                "score": score,
                                "doc_id": r["doc_id"],
                                "content": r["document"],
                                "source": r["metadata"].get("source", "未知"),
                                "file_type": r["metadata"].get("file_type", ""),
                                "category": r["metadata"].get("category", ""),
                                "metadata_json": json.dumps(r["metadata"]),
                                "type": "dense"
                            })
                    return parsed[:top_k]
                return []
            else:
                # 神经嵌入模式：向量检索优先
                query_embedding = self._encode([query])[0]
                vector_results = self._store.query(kb_name, query_embedding, top_k=top_k * 2)

                if not vector_results:
                    return self._keyword_search(query, kb_name, top_k)

                parsed_results = []
                for r in vector_results:
                    score = r["similarity"]
                    if score >= min_score:
                        parsed_results.append({
                            "score": score,
                            "doc_id": r["doc_id"],
                            "content": r["document"],
                            "source": r["metadata"].get("source", "未知"),
                            "file_type": r["metadata"].get("file_type", ""),
                            "category": r["metadata"].get("category", ""),
                            "metadata_json": json.dumps(r["metadata"]),
                            "type": "dense"
                        })

                keyword_results = self._keyword_search(query, kb_name, top_k)
                merged = self._merge_results(parsed_results, keyword_results, 0.7, 0.3, top_k, min_score)
                return merged

        except Exception as e:
            print(f"检索失败: {e}")
            return self._keyword_search(query, kb_name, top_k)

    def _keyword_search(self, query: str, kb_name: str, top_k: int) -> List[Dict[str, Any]]:
        """关键词检索（支持中文分词）"""
        # 中文分词：提取 unigram + bigram
        def _tokenize_zh(text: str) -> List[str]:
            text = text.lower().strip()
            tokens = []
            # 英文/数字
            for word in re.findall(r'[a-zA-Z0-9_]+', text):
                tokens.append(word)
            # 中文
            chinese = re.sub(r'[a-zA-Z0-9_]+', ' ', text)
            for seg in chinese.split():
                if not seg:
                    continue
                # unigram
                for ch in seg:
                    tokens.append(ch)
                # bigram
                if len(seg) >= 2:
                    for i in range(len(seg) - 1):
                        tokens.append(seg[i:i+2])
                # trigram
                if len(seg) >= 3:
                    for i in range(len(seg) - 2):
                        tokens.append(seg[i:i+3])
            return tokens

        keywords = _tokenize_zh(query)
        if not keywords:
            return []

        collection = self._store.get_collection(kb_name)
        if not collection["documents"]:
            return []

        results = []
        for doc_id, content in collection["documents"].items():
            content_lower = content.lower()
            # 计算匹配度：匹配 token 数 / 总 token 数
            match_count = 0
            for kw in keywords:
                if kw in content_lower:
                    match_count += 1
            if match_count > 0:
                score = match_count / len(keywords)
                metadata = collection["metadatas"].get(doc_id, {})
                results.append({
                    "score": score,
                    "doc_id": doc_id,
                    "content": content,
                    "source": metadata.get("source", "未知"),
                    "file_type": metadata.get("file_type", ""),
                    "category": metadata.get("category", ""),
                    "metadata_json": json.dumps(metadata),
                    "type": "keyword"
                })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]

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
        merged = {}

        for r in dense_results:
            key = r["doc_id"]
            if key not in merged:
                merged[key] = {**r, "final_score": r["score"] * dense_weight}

        for r in keyword_results:
            key = r["doc_id"]
            if key in merged:
                merged[key]["final_score"] += r["score"] * keyword_weight
            else:
                merged[key] = {**r, "final_score": r["score"] * keyword_weight}

        merged_list = list(merged.values())
        merged_list.sort(key=lambda x: x["final_score"], reverse=True)
        merged_list = [r for r in merged_list if r["final_score"] >= min_score]

        return merged_list[:top_k]


# 全局单例
_rag_engine_instance: Optional[SimpleRagEngine] = None


def get_rag_engine() -> SimpleRagEngine:
    """获取全局 RAG 引擎单例"""
    global _rag_engine_instance
    if _rag_engine_instance is None:
        _rag_engine_instance = SimpleRagEngine()
    return _rag_engine_instance

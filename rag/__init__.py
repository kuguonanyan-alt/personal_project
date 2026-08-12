# RAG 检索增强模块
# 包含知识库管理、文档解析、混合检索等功能
# 使用轻量版（SimpleRagEngine），支持多级降级

try:
    from .rag_engine_chroma import SimpleRagEngine, get_rag_engine
    __all__ = ["SimpleRagEngine", "get_rag_engine"]
except ImportError as e:
    import warnings
    warnings.warn(f"无法加载轻量版 RAG 引擎: {e}")
    # 提供占位符，避免整个模块崩溃
    SimpleRagEngine = None
    def get_rag_engine():
        raise ImportError(f"RAG 引擎不可用，请检查依赖: {e}")
    __all__ = ["SimpleRagEngine", "get_rag_engine"]

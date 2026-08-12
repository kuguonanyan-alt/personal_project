"""
知识库管理标签页
================

职责
----
提供知识库的管理界面：
  - 上传文件自动创建/更新知识库（以文件名命名）
  - 设置切割规则（块大小、重叠字符数）
  - 预览切割后的文本
  - 删除知识库
"""

import os
import gradio as gr


def create_kb_tab():
    """创建知识库管理标签页"""
    with gr.Column():
        gr.Markdown("# 📖 知识库管理")
        gr.Markdown("上传文件到知识库，供智能客服使用。知识库名称默认为文件名（不含后缀）。")

        # 知识库管理
        with gr.Row():
            with gr.Column(scale=1):
                gr.Markdown("### 📚 已有知识库")

                with gr.Row():
                    kb_list = gr.Dropdown(
                        label="选择知识库（可删除）",
                        choices=[],
                        interactive=True
                    )
                    delete_kb_btn = gr.Button("🗑️ 删除", variant="stop")

                kb_status = gr.Markdown("")

        gr.Markdown("---")

        # 文件上传与预览
        with gr.Row():
            # 左侧：上传与参数
            with gr.Column(scale=1):
                gr.Markdown("### 📤 上传文件")

                file_upload = gr.File(
                    label="选择文件 (支持 PDF, TXT, MD, JSON, CSV)",
                    file_types=[".pdf", ".txt", ".md", ".json", ".csv"],
                    file_count="multiple"
                )

                # 切割参数设置
                with gr.Accordion("⚙️ 切割规则", open=True):
                    chunk_size = gr.Slider(
                        label="最大块大小（字符数）",
                        minimum=100,
                        maximum=2048,
                        value=512,
                        step=64
                    )
                    chunk_overlap = gr.Slider(
                        label="块间重叠（字符数）",
                        minimum=0,
                        maximum=256,
                        value=64,
                        step=16
                    )
                    separators = gr.Textbox(
                        label="分割标识符（多个用逗号隔开，留空则按段落自动切割）",
                        placeholder="例如: \\n,\\n\\n,! 或 ##,---",
                        value="",
                        lines=1
                    )

                upload_btn = gr.Button("📤 上传到知识库", variant="primary")

                gr.Markdown("#### 📋 上传状态")
                upload_status = gr.Textbox(
                    label="上传结果",
                    value="就绪",
                    interactive=False,
                    lines=5
                )

            # 右侧：预览
            with gr.Column(scale=1):
                gr.Markdown("### 📄 文本预览")

                with gr.Row():
                    refresh_preview_btn = gr.Button("🔄 刷新预览")

                preview_output = gr.Markdown(
                    value="> 在左侧选择文件后，立即预览切割效果。调整切割参数会自动刷新预览。"
                )

        # 事件绑定
        delete_kb_btn.click(
            delete_kb_fn,
            inputs=[kb_list],
            outputs=[kb_list, kb_status]
        )

        # 选择文件 → 立即预览（无需点击上传）
        file_upload.change(
            _on_file_selected_fn,
            inputs=[file_upload, chunk_size, chunk_overlap, separators],
            outputs=[preview_output]
        )

        # 切割参数变化 → 自动刷新预览
        chunk_size.change(
            preview_chunks_fn,
            inputs=[chunk_size, chunk_overlap, separators],
            outputs=[preview_output]
        )
        chunk_overlap.change(
            preview_chunks_fn,
            inputs=[chunk_size, chunk_overlap, separators],
            outputs=[preview_output]
        )
        separators.change(
            preview_chunks_fn,
            inputs=[chunk_size, chunk_overlap, separators],
            outputs=[preview_output]
        )

        # 文件上传 → 上传
        upload_btn.click(
            upload_files_fn,
            inputs=[file_upload, chunk_size, chunk_overlap, separators],
            outputs=[upload_status, kb_list]
        )

        # 刷新预览按钮 → 用当前参数重新切割
        refresh_preview_btn.click(
            preview_chunks_fn,
            inputs=[chunk_size, chunk_overlap, separators],
            outputs=[preview_output]
        )

    # 返回需要在页面加载时初始化的组件
    return kb_list


def _get_engine():
    """获取 RAG 引擎"""
    try:
        from rag.rag_engine_chroma import get_rag_engine
        return get_rag_engine()
    except ImportError:
        from rag.rag_engine import get_rag_engine
        return get_rag_engine()


def refresh_kb_list_fn():
    """刷新知识库列表"""
    try:
        engine = _get_engine()
        kbs = engine.list_knowledge_bases()
        return gr.update(choices=kbs, value=kbs[0] if kbs else None)
    except Exception as e:
        print("Get KB list failed: {0}".format(e))
        return gr.update(choices=[])


def delete_kb_fn(kb_name: str):
    """删除知识库"""
    if not kb_name:
        return gr.update(), "⚠️ 请选择要删除的知识库"

    try:
        engine = _get_engine()
        success, message = engine.delete_knowledge_base(kb_name)

        if success:
            kbs = engine.list_knowledge_bases()
            return gr.update(choices=kbs, value=None), "✅ " + message
        else:
            return gr.update(), "❌ " + message
    except Exception as e:
        return gr.update(), "❌ 删除失败: {}".format(str(e))


def _on_file_selected_fn(files, chunk_size, chunk_overlap, separators_str):
    """用户在文件选择器中选好文件后，立即预览切割效果"""
    if not files:
        return "> 在左侧选择文件后，将自动预览切割效果。"

    # 记住选择的第一个文件，供后续参数变化时自动刷新预览
    global _last_selected_file
    _last_selected_file = files[0]

    from rag.rag_engine_chroma import SimpleRagEngine
    seps = SimpleRagEngine._parse_separators(separators_str)

    return _generate_preview(files[0], chunk_size, chunk_overlap, seps)


def upload_files_fn(files, chunk_size, chunk_overlap, separators_str):
    """上传文件到知识库

    自动以文件名（不含后缀）作为知识库名称，
    若知识库不存在则自动创建。
    使用界面设置的切割参数进行分块。
    """
    if not files:
        return "⚠️ 请选择要上传的文件", gr.update()

    # 解析分割标识符
    from rag.rag_engine_chroma import SimpleRagEngine
    seps = SimpleRagEngine._parse_separators(separators_str)

    try:
        engine = _get_engine()
        total_inserted = 0
        results = []
        last_kb_name = None

        for file_path in files:
            # 以文件名（不含后缀）作为知识库名称
            filename = os.path.basename(file_path)
            kb_name = os.path.splitext(filename)[0]
            last_kb_name = kb_name

            # 知识库不存在则自动创建
            if kb_name not in engine.list_knowledge_bases():
                engine.create_knowledge_base(kb_name)

            # 使用用户设置的切割参数上传
            success, message, count = engine.upload_file(
                file_path, kb_name,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                separators=seps if seps else None
            )
            if success:
                results.append("✅ {0} → 知识库「{1}」: {2} 个文档块".format(filename, kb_name, count))
                total_inserted += count
            else:
                results.append("❌ {0}: {1}".format(filename, message))

        status = "\n".join(results) + "\n\n📊 总计上传: {} 个文档块".format(total_inserted)

        # 更新知识库下拉列表
        kbs = engine.list_knowledge_bases()
        kb_dropdown = gr.update(choices=kbs, value=last_kb_name)

        return status, kb_dropdown
    except Exception as e:
        return "❌ 上传失败: {}".format(str(e)), gr.update()


# 记住最后选择的文件路径（选择后即可预览，无需上传）
_last_selected_file: str = ""


def _generate_preview(file_path, chunk_size, chunk_overlap, seps):
    """生成切割预览的 Markdown 文本"""
    try:
        engine = _get_engine()
        chunks = engine.preview_chunks(
            file_path, chunk_size, chunk_overlap,
            separators=seps if seps else None
        )

        if not chunks:
            return "> ⚠️ 未提取到任何内容，请检查文件格式。"

        filename = os.path.basename(file_path)
        lines = ["**文件: {}** | 共 {} 个文档块 | 块大小: {} | 重叠: {}\n".format(
            filename, len(chunks), chunk_size, chunk_overlap
        )]

        for chunk in chunks:
            content = chunk["content"][:500]
            if len(chunk["content"]) > 500:
                content += "..."
            lines.append("---\n**块 #{}** （{} 字符）\n\n```\n{}\n```".format(
                chunk["index"] + 1, chunk["char_count"], content
            ))

        return "\n".join(lines)
    except Exception as e:
        return "> ❌ 预览失败: {}".format(str(e))


def preview_chunks_fn(chunk_size, chunk_overlap, separators_str):
    """刷新预览：用当前切割参数重新切割最后选择的文件"""
    if not _last_selected_file or not os.path.exists(_last_selected_file):
        return "> ⚠️ 请先在左侧选择文件。"

    from rag.rag_engine_chroma import SimpleRagEngine
    seps = SimpleRagEngine._parse_separators(separators_str)

    return _generate_preview(_last_selected_file, chunk_size, chunk_overlap, seps)

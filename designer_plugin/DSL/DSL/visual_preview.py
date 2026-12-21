"""Compute a hosted Function Graph's image in a disposable package copy."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import tempfile
import time
from typing import Any
from uuid import uuid4

from .graph_identity import read_key


MAX_COPY_BYTES = 128 * 1024 * 1024
MAX_THUMBNAIL_SIZE = 512
_CATEGORIES = ("Input", "Output", "Annotation")


class PreviewError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _class_name(obj: Any) -> str:
    try:
        return str(obj.getClassName())
    except Exception:
        return type(obj).__name__


def _find_hosts(package: Any, target_key: str, categories: tuple[Any, ...]) -> list[tuple[Any, Any]]:
    """Find Pixel Processor hosts whose perpixel graph has the target UUID."""
    matches: list[tuple[Any, Any]] = []
    try:
        resources = tuple(package.getChildrenResources(True) or ())
    except Exception as error:
        raise PreviewError("package_unavailable", f"无法枚举工程图：{error}") from error
    if len(resources) > 4096:
        raise PreviewError("host_scan_limit", "工程图资源过多，已停止预览。")
    for resource in resources:
        if _class_name(resource) != "SDSBSCompGraph":
            continue
        try:
            nodes = tuple(resource.getNodes() or ())
        except Exception as error:
            raise PreviewError("host_scan_incomplete", f"无法读取合成图节点：{error}") from error
        for node in nodes:
            try:
                if str(node.getDefinition().getId()) != "sbs::compositing::pixelprocessor":
                    continue
            except Exception:
                continue
            for category in categories:
                try:
                    properties = tuple(node.getProperties(category) or ())
                except Exception:
                    continue
                for prop in properties:
                    if str(prop.getId()) != "perpixel":
                        continue
                    try:
                        child = node.getPropertyGraph(prop)
                        if child is not None and read_key(child) == target_key:
                            matches.append((resource, node))
                    except Exception:
                        continue
    return matches


def capture_graph_preview(graph: Any) -> dict[str, Any]:
    """Run only on Designer's main thread; never insert nodes into the source package."""
    import sd
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
    from sd.api.qtforpythonuimgrwrapper import QtForPythonUIMgrWrapper
    from sd.api.sdproperty import SDPropertyCategory
    from sd.api.sdvaluetexture import SDValueTexture

    target_key = read_key(graph)
    if not target_key:
        raise PreviewError("graph_identity_missing", "函数图缺少 DSL 身份标记，请先打开对应 DSL 标签。")
    package = graph.getPackage()
    categories = tuple(getattr(SDPropertyCategory, name) for name in _CATEGORIES)
    original_matches = _find_hosts(package, target_key, categories)
    if len(original_matches) != 1:
        raise PreviewError("host_not_unique", "无法唯一确定函数图的宿主节点。")
    original_root, original_host = original_matches[0]
    definition_id = str(original_host.getDefinition().getId())
    if definition_id != "sbs::compositing::pixelprocessor":
        raise PreviewError("preview_unsupported_host", "当前仅支持 Pixel Processor 的纹理预览。")
    original_host_id = str(original_host.getIdentifier())
    original_root_count = len(tuple(original_root.getNodes() or ()))
    original_modified = package.isModified()
    manager = sd.getContext().getSDApplication().getPackageMgr()

    temp_dir = Path(tempfile.gettempdir()) / "dsl_visual_preview"
    temp_dir.mkdir(parents=True, exist_ok=True)
    copy_path = temp_dir / f"preview-{uuid4().hex}.sbs"
    copied_package = None
    copy_ms = compute_ms = 0.0
    try:
        started = time.perf_counter()
        manager.saveCopyOfPackageAs(package, str(copy_path))
        copy_ms = round((time.perf_counter() - started) * 1000, 1)
        if copy_path.stat().st_size > MAX_COPY_BYTES:
            raise PreviewError("package_too_large", "临时工程副本超过 128 MiB 预览上限。")
        copied_package = manager.loadUserPackage(str(copy_path), False, False)
        if copied_package is None or copied_package.mHandle == package.mHandle:
            raise PreviewError("copy_not_independent", "Designer 未创建独立工程副本。")
        copied_matches = _find_hosts(copied_package, target_key, categories)
        if len(copied_matches) != 1:
            raise PreviewError("copy_host_not_unique", "临时副本中无法唯一确定宿主节点。")
        copied_root, copied_host = copied_matches[0]
        if (str(copied_host.getIdentifier()) != original_host_id or
                str(copied_host.getDefinition().getId()) != definition_id):
            raise PreviewError("copy_host_mismatch", "临时副本中的宿主节点与原图不一致。")
        outputs = tuple(copied_host.getProperties(SDPropertyCategory.Output) or ())
        if len(outputs) != 1:
            raise PreviewError("output_not_unique", "Pixel Processor 输出端口无法唯一确定。")

        temporary_output = copied_root.newNode("sbs::compositing::output")
        try:
            copied_host.newPropertyConnectionFromId(
                outputs[0].getId(), temporary_output, "inputNodeOutput"
            )
            started = time.perf_counter()
            copied_root.compute()
            compute_ms = round((time.perf_counter() - started) * 1000, 1)
            value = copied_host.getPropertyValue(outputs[0])
            if not isinstance(value, SDValueTexture):
                raise PreviewError("texture_not_computed", "临时副本计算后没有纹理输出。")
            texture = value.get()
            if texture is None:
                raise PreviewError("texture_missing", "Designer 未返回纹理数据。")
            image = QtForPythonUIMgrWrapper.convertSDTextureToQImage(texture)
            if image.isNull():
                raise PreviewError("image_conversion_failed", "纹理无法转换为预览图像。")
            image = image.scaled(MAX_THUMBNAIL_SIZE, MAX_THUMBNAIL_SIZE,
                                 Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            byte_array = QByteArray()
            buffer = QBuffer(byte_array)
            if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
                raise PreviewError("image_encoding_failed", "无法打开 PNG 编码缓冲区。")
            try:
                if not image.save(buffer, "PNG"):
                    raise PreviewError("image_encoding_failed", "无法编码 PNG 预览。")
            finally:
                buffer.close()
            png = bytes(byte_array)
            return {
                "available": True,
                "mime_type": "image/png",
                "width": image.width(),
                "height": image.height(),
                "sha256": hashlib.sha256(png).hexdigest(),
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "host_definition": definition_id,
                "host_identifier": original_host_id,
                "copy_ms": copy_ms,
                "compute_ms": compute_ms,
                "image_base64": base64.b64encode(png).decode("ascii"),
            }
        finally:
            copied_root.deleteNode(temporary_output)
    finally:
        if copied_package is not None and copied_package.mHandle != package.mHandle:
            manager.unloadUserPackage(copied_package)
        if copy_path.is_file():
            copy_path.unlink()
        if (len(tuple(original_root.getNodes() or ())) != original_root_count or
                package.isModified() != original_modified):
            raise PreviewError("original_changed", "预览后原工程状态发生变化，请检查工程。")

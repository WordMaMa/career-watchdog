"""在独立的本机进程中解析求职材料。"""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .ai import redact

LIMIT = 10 * 1024 * 1024


def extract(raw: bytes, ext: str) -> str:
    if ext.lower() in {"txt", "md", "markdown"}:
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("gb18030")
    if ext == "docx":
        from docx import Document

        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if (
                sum(i.file_size for i in z.infolist()) > 50 * 1024**2
                or "word/document.xml" not in z.namelist()
            ):
                raise ValueError
        doc = Document(io.BytesIO(raw))
        return "\n".join(
            [p.text for p in doc.paragraphs]
            + [" ".join(c.text for c in r.cells) for t in doc.tables for r in t.rows]
        )
    if ext == "doc":
        if not raw.startswith(bytes.fromhex("D0CF11E0")) or not shutil.which("antiword"):
            raise ValueError
        return subprocess.check_output(["antiword", "-"], input=raw, timeout=20).decode("utf8")
    if ext == "pdf" and raw.startswith(b"%PDF"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) > 50:
            raise ValueError
        output = []
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            if not text.strip():
                import pypdfium2

                with pypdfium2.PdfDocument(raw) as pdf:
                    part = pdf[i]
                    if part.get_width() * part.get_height() > 8_000_000:
                        raise ValueError
                    text = ocr(part.render(scale=2).to_pil())
            output.append(f"第 {i + 1} 页\n" + text)
        return "\n".join(output)
    if ext in {"png", "jpg", "jpeg", "webp"}:
        from PIL import Image

        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            return ocr(image)
    raise ValueError


def ocr(image) -> str:
    if image.width * image.height > 32_000_000:
        raise ValueError
    b = io.BytesIO()
    image.save(b, format="PNG")
    return subprocess.check_output(
        ["tesseract", "stdin", "stdout", "-l", "chi_sim+eng"], input=b.getvalue(), timeout=25
    ).decode("utf8")


def preview(root: Path, raw: bytes, ext: str) -> str:
    if not 0 < len(raw) <= LIMIT or ext.lower() not in {
        "txt",
        "md",
        "markdown",
        "docx",
        "doc",
        "pdf",
        "png",
        "jpeg",
        "jpg",
        "webp",
    }:
        raise ValueError("请选择有效的 PDF、Word、图片、Markdown 或 TXT 文件")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "PATH", "LANG", "TESSDATA_PREFIX", "WINDIR", "COMSPEC"}
    }
    with tempfile.TemporaryDirectory(dir=root / "data") as folder:
        env.update(
            TEMP=folder, TMPDIR=folder, TMP=folder, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1"
        )
        try:
            out = subprocess.run(
                [sys.executable, "-m", "career_watchdog.materials", ext.lower()],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                input=raw,
                capture_output=True,
                check=True,
                timeout=80,
            )
            text = out.stdout.decode("utf8").strip()
            if not text or "\0" in text:
                raise ValueError
            return redact(text[:40000])
        except (subprocess.SubprocessError, OSError, ValueError):
            raise ValueError(
                "无法识别，请检查格式、密码、页数或本机 OCR / antiword，也可粘贴脱敏文字"
            ) from None


if __name__ == "__main__":
    sys.stdout.buffer.write(extract(sys.stdin.buffer.read(LIMIT + 1), sys.argv[1]).encode("utf8"))

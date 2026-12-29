"""Export docs/BaoCaoKyThuatMang.md to publication-quality DOCX and PDF.

- Generates clean SVG diagrams for M1 (Architecture, Allowed DNS Flow, Blocked DNS Flow)
  saved in docs/evidence/diagrams/ (and embedded into HTML/PDF and DOCX where supported).
- Converts Markdown to DOCX via python-docx (run with `uv run --with python-docx`).
- Converts Markdown to styled HTML and renders PDF via headless Microsoft Edge or Chrome.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = REPO_ROOT / "docs"
DIAGRAMS_DIR = DOCS_DIR / "evidence" / "diagrams"


def generate_m1_svg_diagrams() -> dict[str, Path]:
    """Create crisp technical SVG diagrams for M1 (Network Architecture & DNS Flows)."""
    DIAGRAMS_DIR.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}

    arch_svg = """<svg xmlns="http://www.w3.org/2000/svg" width="880" height="330" viewBox="0 0 880 330">
  <defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#1e3a5f"/>
    </marker>
    <style>
      text { font-family: "Segoe UI", Arial, sans-serif; }
      .title { font-size: 15px; font-weight: 700; fill: #0f172a; }
      .box { fill: #f8fafc; stroke: #0284c7; stroke-width: 2; rx: 10; }
      .box-sec { fill: #eff6ff; stroke: #1d4ed8; stroke-width: 2; rx: 10; }
      .box-warn { fill: #fff7ed; stroke: #ea580c; stroke-width: 2; rx: 10; }
      .label { font-size: 13px; font-weight: 700; fill: #0f172a; text-anchor: middle; }
      .sub { font-size: 11px; fill: #475569; text-anchor: middle; }
      .edge { stroke: #1e3a5f; stroke-width: 2; fill: none; marker-end: url(#arrow); }
      .elabel { font-size: 10.5px; fill: #1e293b; text-anchor: middle; font-weight: 600; }
    </style>
  </defs>
  <rect width="880" height="330" fill="#ffffff"/>
  <text x="440" y="26" class="title" text-anchor="middle">Kiến trúc Mạng OpenGuard Kids (M1)</text>

  <rect x="25" y="55" width="230" height="240" fill="#f1f5f9" stroke="#94a3b8" stroke-dasharray="6,4" rx="12"/>
  <text x="140" y="77" class="sub" font-weight="700">Máy tính Trẻ (Windows 10/11)</text>

  <rect x="45" y="92" width="190" height="52" class="box"/>
  <text x="140" y="114" class="label">Trình duyệt / Ứng dụng</text>
  <text x="140" y="132" class="sub">Windows Stub Resolver</text>

  <rect x="45" y="172" width="190" height="106" class="box-sec"/>
  <text x="140" y="195" class="label">OpenGuard Windows Agent</text>
  <text x="140" y="213" class="sub">Local DNS Proxy (127.0.0.1:53)</text>
  <text x="140" y="229" class="sub">ProcessController + MonotonicClock</text>
  <text x="140" y="245" class="sub">SQLite Cache + Ed25519 Verifier</text>
  <text x="140" y="261" class="sub">Guardy Tray UI (NT1/NT4)</text>

  <rect x="355" y="65" width="215" height="90" class="box-warn"/>
  <text x="462" y="93" class="label">Upstream DNS Resolver</text>
  <text x="462" y="112" class="sub">1.1.1.1 / 8.8.8.8 (UDP 53)</text>
  <text x="462" y="130" class="sub">Chỉ forward domain được phép</text>

  <rect x="355" y="195" width="215" height="95" class="box-sec"/>
  <text x="462" y="221" class="label">OpenGuard Backend API</text>
  <text x="462" y="239" class="sub">FastAPI + SQLite (WAL) + AES-GCM</text>
  <text x="462" y="255" class="sub">Ed25519 Signer + WS /ws/agent</text>
  <text x="462" y="271" class="sub">REST + Heartbeat Fallback</text>

  <rect x="655" y="195" width="200" height="95" class="box"/>
  <text x="755" y="225" class="label">Parent Dashboard</text>
  <text x="755" y="244" class="sub">React 18 + Vite + Tailwind</text>
  <text x="755" y="262" class="sub">Cookie + CSRF + Origin Check</text>

  <path d="M 140 144 L 140 172" class="edge"/>
  <text x="200" y="162" class="elabel">UDP 53</text>

  <path d="M 235 205 L 355 115" class="edge"/>
  <text x="292" y="145" class="elabel">Allowed DNS</text>

  <path d="M 235 242 L 355 242" class="edge"/>
  <text x="295" y="234" class="elabel">Bearer HTTPS / WS</text>

  <path d="M 655 242 L 570 242" class="edge"/>
  <text x="612" y="234" class="elabel">HTTPS API</text>
</svg>
"""
    files["m1_architecture"] = DIAGRAMS_DIR / "m1_architecture.svg"
    files["m1_architecture"].write_text(arch_svg, encoding="utf-8")

    flow_svg = """<svg xmlns="http://www.w3.org/2000/svg" width="880" height="310" viewBox="0 0 880 310">
  <defs>
    <marker id="arrG" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#15803d"/>
    </marker>
    <marker id="arrR" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#b91c1c"/>
    </marker>
    <style>
      text { font-family: "Segoe UI", Arial, sans-serif; }
      .t { font-size: 14px; font-weight: 700; fill: #0f172a; text-anchor: middle; }
      .b { fill: #f8fafc; stroke: #334155; stroke-width: 1.8; rx: 8; }
      .l { font-size: 12px; font-weight: 700; fill: #0f172a; text-anchor: middle; }
      .s { font-size: 10.5px; fill: #334155; text-anchor: middle; }
      .eg { stroke: #15803d; stroke-width: 2; fill: none; marker-end: url(#arrG); }
      .er { stroke: #b91c1c; stroke-width: 2; fill: none; marker-end: url(#arrR); }
    </style>
  </defs>
  <rect width="880" height="310" fill="#ffffff"/>
  <text x="440" y="24" class="t">Luồng gói tin DNS: Domain Được Phép (xanh) vs Domain Bị Chặn (đỏ)</text>

  <rect x="25" y="45" width="130" height="40" class="b"/><text x="90" y="70" class="l">Browser / App</text>
  <rect x="195" y="45" width="145" height="40" class="b"/><text x="267" y="70" class="l">Stub Resolver</text>
  <rect x="380" y="45" width="160" height="40" class="b"/><text x="460" y="70" class="l">Agent DNS Proxy</text>
  <rect x="575" y="45" width="135" height="40" class="b"/><text x="642" y="70" class="l">DNSPolicyFilter</text>
  <rect x="740" y="45" width="120" height="40" class="b"/><text x="800" y="70" class="l">Upstream DNS</text>

  <line x1="90" y1="85" x2="90" y2="290" stroke="#cbd5e1" stroke-dasharray="4,4"/>
  <line x1="267" y1="85" x2="267" y2="290" stroke="#cbd5e1" stroke-dasharray="4,4"/>
  <line x1="460" y1="85" x2="460" y2="290" stroke="#cbd5e1" stroke-dasharray="4,4"/>
  <line x1="642" y1="85" x2="642" y2="290" stroke="#cbd5e1" stroke-dasharray="4,4"/>
  <line x1="800" y1="85" x2="800" y2="290" stroke="#cbd5e1" stroke-dasharray="4,4"/>

  <text x="20" y="108" font-size="11" font-weight="700" fill="#15803d">1. Allowed (vd: vio.edu.vn / example.org)</text>
  <path d="M 90 120 L 265 120" class="eg"/><text x="177" y="115" class="s">DNS Query</text>
  <path d="M 267 132 L 458 132" class="eg"/><text x="362" y="127" class="s">UDP 127.0.0.1:53</text>
  <path d="M 460 144 L 640 144" class="eg"/><text x="550" y="139" class="s">evaluate() -> ALLOW</text>
  <path d="M 460 158 L 798 158" class="eg"/><text x="630" y="153" class="s">Forward UDP 53 (1.1.1.1)</text>
  <path d="M 800 174 L 92 174" class="eg"/><text x="450" y="169" class="s">DNS A/AAAA Response + log event domain_query</text>

  <text x="20" y="205" font-size="11" font-weight="700" fill="#b91c1c">2. Blocked (vd: example.com / sub.example.com)</text>
  <path d="M 90 218 L 265 218" class="er"/><text x="177" y="213" class="s">DNS Query</text>
  <path d="M 267 232 L 458 232" class="er"/><text x="362" y="227" class="s">UDP 127.0.0.1:53</text>
  <path d="M 460 246 L 640 246" class="er"/><text x="550" y="241" class="s">evaluate() -> BLOCK (subdomain match)</text>
  <path d="M 460 266 L 92 266" class="er"/><text x="276" y="261" class="s">NXDOMAIN (RCODE=3) / 0.0.0.0 + log blocked_domain + Guardy Popup (NT4)</text>
</svg>
"""
    files["m1_dns_flow"] = DIAGRAMS_DIR / "m1_dns_flow.svg"
    files["m1_dns_flow"].write_text(flow_svg, encoding="utf-8")
    return files


def markdown_to_html(md_text: str, diagrams: dict[str, Path]) -> str:
    """Minimal reliable Markdown -> HTML converter with Vietnamese UTF-8 & table support."""
    lines = md_text.splitlines()
    out: List[str] = []
    in_code = False
    in_cover = False
    cover_buf: List[str] = []
    code_lang = ""
    code_buf: List[str] = []
    in_table = False
    table_rows: List[List[str]] = []
    in_ul = False

    def flush_ul():
        nonlocal in_ul
        if in_ul:
            out.append("</ul>")
            in_ul = False

    def flush_table():
        nonlocal in_table, table_rows
        if not in_table:
            return
        out.append("<table>")
        for idx, row in enumerate(table_rows):
            if idx == 1 and all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in row):
                continue
            tag = "th" if idx == 0 else "td"
            cells = "".join(f"<{tag}>{inline_fmt(c.strip())}</{tag}>" for c in row)
            out.append(f"<tr>{cells}</tr>")
        out.append("</table>")
        in_table = False
        table_rows = []

    def inline_fmt(s: str) -> str:
        s = html.escape(s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
        return s

    for line in lines:
        if line.strip() == "<!-- COVER_PAGE_START -->":
            in_cover = True
            cover_buf = []
            continue
        if line.strip() == "<!-- COVER_PAGE_END -->":
            in_cover = False
            clines = [c.strip() for c in cover_buf if c.strip()]
            cover_html = '<div style="text-align:center;padding:40px 20px;page-break-after:always;border:2px solid #0c4a6e;border-radius:10px;">'
            for idx, txt in enumerate(clines):
                esc = html.escape(txt)
                if idx in (0, 1):
                    cover_html += f'<p style="font-weight:700;font-size:13pt;color:#0c4a6e;margin:4px 0;">{esc}</p>'
                elif idx == 2:
                    cover_html += f'<p style="font-weight:700;font-size:16pt;color:#0369a1;margin:42px 0 12px;">{esc}</p>'
                elif idx == 3:
                    cover_html += f'<h1 style="border:none;font-size:20pt;color:#0f172a;margin:8px 0;">{esc}</h1>'
                elif idx == 4:
                    cover_html += f'<p style="font-style:italic;font-size:12pt;color:#0369a1;margin:8px 0 42px;">{esc}</p>'
                elif idx == len(clines) - 1:
                    cover_html += f'<p style="font-weight:700;margin-top:52px;color:#334155;">{esc}</p>'
                else:
                    cover_html += f'<p style="text-align:left;max-width:520px;margin:5px auto;font-size:11pt;">{esc}</p>'
            cover_html += "</div>"
            out.append(cover_html)
            continue
        if in_cover:
            cover_buf.append(line)
            continue
        if line.strip() == "<!-- PAGEBREAK -->":
            flush_ul()
            flush_table()
            out.append('<div style="page-break-after:always;"></div>')
            continue
        if line.strip().startswith("```"):
            flush_ul()
            flush_table()
            if not in_code:
                in_code = True
                code_lang = line.strip()[3:].strip()
                code_buf = []
            else:
                in_code = False
                code_html = html.escape("\n".join(code_buf))
                out.append(f'<pre class="code {html.escape(code_lang)}"><code>{code_html}</code></pre>')
            continue
        if in_code:
            code_buf.append(line)
            continue

        # Image / SVG / PNG embed marker: ![caption](path)
        img_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", line.strip())
        if img_match:
            flush_ul()
            flush_table()
            cap, rel = img_match.group(1), img_match.group(2)
            img_path = (DOCS_DIR / rel).resolve()
            if img_path.is_file() and img_path.suffix.lower() == ".svg":
                svg_inline = img_path.read_text(encoding="utf-8")
                out.append(f'<figure class="diagram">{svg_inline}<figcaption>{html.escape(cap)}</figcaption></figure>')
            elif img_path.is_file() and img_path.suffix.lower() in (".png", ".jpg", ".jpeg"):
                import base64 as _b64
                b64_img = _b64.b64encode(img_path.read_bytes()).decode("ascii")
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                out.append(
                    f'<figure class="diagram"><img src="data:{mime};base64,{b64_img}" '
                    f'style="max-width:100%;height:auto;border:1px solid #cbd5e1;border-radius:6px;"/>'
                    f'<figcaption>{html.escape(cap)}</figcaption></figure>'
                )
            else:
                out.append(f'<p class="caption"><em>[{html.escape(cap)}: {html.escape(rel)}]</em></p>')
            continue

        if "|" in line and line.strip().startswith("|") and line.strip().endswith("|"):
            flush_ul()
            in_table = True
            cols = [c for c in line.strip().strip("|").split("|")]
            table_rows.append(cols)
            continue
        else:
            flush_table()

        h_match = re.match(r"^(#{1,4})\s+(.*)$", line)
        if h_match:
            flush_ul()
            lvl = len(h_match.group(1))
            out.append(f"<h{lvl}>{inline_fmt(h_match.group(2).strip())}</h{lvl}>")
            continue

        if re.match(r"^[-*]\s+", line.strip()):
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            item_text = re.sub(r"^[-*]\s+", "", line.strip())
            out.append(f"<li>{inline_fmt(item_text)}</li>")
            continue
        else:
            flush_ul()

        if line.strip().startswith("> "):
            out.append(f"<blockquote>{inline_fmt(line.strip()[2:])}</blockquote>")
            continue

        if line.strip() == "---":
            out.append("<hr/>")
            continue

        if line.strip():
            out.append(f"<p>{inline_fmt(line.strip())}</p>")

    flush_ul()
    flush_table()

    body = "\n".join(out)
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>Báo Cáo Kỹ Thuật Mạng — OpenGuard Kids (M1–M6)</title>
<style>
  @page {{ size: A4; margin: 16mm 14mm; }}
  body {{ font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.5; color: #0f172a; max-width: 900px; margin: 0 auto; }}
  h1 {{ font-size: 20pt; color: #0c4a6e; border-bottom: 2px solid #0284c7; padding-bottom: 6px; margin-top: 0; }}
  h2 {{ font-size: 14pt; color: #0369a1; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; margin-top: 22px; page-break-after: avoid; }}
  h3 {{ font-size: 11.5pt; color: #1e293b; margin-top: 14px; page-break-after: avoid; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0 14px; font-size: 9.2pt; page-break-inside: auto; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #e0f2fe; color: #0c4a6e; font-weight: 700; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  code {{ background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-family: Consolas, monospace; font-size: 9pt; }}
  pre.code {{ background: #0f172a; color: #e2e8f0; padding: 10px 12px; border-radius: 6px; overflow-x: auto; font-size: 8.5pt; line-height: 1.4; }}
  pre.code code {{ background: transparent; color: inherit; padding: 0; }}
  blockquote {{ border-left: 4px solid #0284c7; background: #f0f9ff; margin: 10px 0; padding: 8px 12px; color: #0c4a6e; }}
  figure.diagram {{ margin: 14px 0; text-align: center; page-break-inside: avoid; }}
  figure.diagram svg {{ max-width: 100%; height: auto; border: 1px solid #e2e8f0; border-radius: 8px; }}
  figcaption {{ font-size: 9pt; color: #475569; margin-top: 4px; font-style: italic; }}
  ul {{ margin: 6px 0 10px 18px; }}
  li {{ margin-bottom: 3px; }}
  hr {{ border: none; border-top: 1px solid #cbd5e1; margin: 16px 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def export_docx(md_text: str, out_path: Path) -> None:
    """Export Markdown to publication-grade DOCX using python-docx."""
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(0.9)
        section.right_margin = Inches(0.9)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.paragraph_format.space_after = Pt(4)
    style.paragraph_format.line_spacing = 1.15

    def shade_cell(cell, hex_color: str) -> None:
        tc_pr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), hex_color)
        tc_pr.append(shd)

    lines = md_text.splitlines()
    in_code = False
    in_cover = False
    cover_lines: List[str] = []
    code_buf: List[str] = []
    table_rows: List[List[str]] = []

    def render_cover_page(clines: List[str]) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        # Formal academic cover page (HCMUS style, no tables on page 1)
        cleaned = [ln.strip() for ln in clines if ln.strip()]
        for idx, text in enumerate(cleaned):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(text)
            if idx in (0, 1):
                run.bold = True
                run.font.size = Pt(13)
                run.font.color.rgb = RGBColor(0x0C, 0x4A, 0x6E)
                p.paragraph_format.space_before = Pt(4 if idx == 0 else 2)
                p.paragraph_format.space_after = Pt(2)
            elif idx == 2:
                run.bold = True
                run.font.size = Pt(16)
                run.font.color.rgb = RGBColor(0x03, 0x69, 0xA1)
                p.paragraph_format.space_before = Pt(48)
                p.paragraph_format.space_after = Pt(12)
            elif idx == 3:
                run.bold = True
                run.font.size = Pt(20)
                run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
                p.paragraph_format.space_before = Pt(6)
                p.paragraph_format.space_after = Pt(10)
            elif idx == 4:
                run.italic = True
                run.font.size = Pt(12.5)
                run.font.color.rgb = RGBColor(0x03, 0x69, 0xA1)
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(54)
            elif idx == len(cleaned) - 1:
                run.bold = True
                run.font.size = Pt(11.5)
                run.font.color.rgb = RGBColor(0x33, 0x41, 0x55)
                p.paragraph_format.space_before = Pt(64)
                p.paragraph_format.space_after = Pt(0)
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.left_indent = Inches(1.1)
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(4)
                run.font.size = Pt(11.5)
                if text.startswith(("Giảng viên", "Nhóm thực hiện")):
                    run.bold = True
                    run.font.color.rgb = RGBColor(0x0C, 0x4A, 0x6E)
                else:
                    run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    def flush_table():
        nonlocal table_rows
        if not table_rows:
            return
        cleaned = [
            r for i, r in enumerate(table_rows)
            if not (i == 1 and all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in r))
        ]
        if not cleaned:
            table_rows = []
            return
        num_cols = max(len(r) for r in cleaned)
        tbl = doc.add_table(rows=len(cleaned), cols=num_cols)
        tbl.style = "Table Grid"
        for r_idx, row in enumerate(cleaned):
            for c_idx in range(num_cols):
                val = row[c_idx].strip() if c_idx < len(row) else ""
                val = re.sub(r"\*\*([^*]+)\*\*", r"\1", val).replace("`", "")
                cell = tbl.cell(r_idx, c_idx)
                cell.text = val
                if r_idx == 0:
                    shade_cell(cell, "0C4A6E")
                    for p in cell.paragraphs:
                        p.paragraph_format.space_before = Pt(2)
                        p.paragraph_format.space_after = Pt(2)
                        for run in p.runs:
                            run.bold = True
                            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                            run.font.size = Pt(9.5)
                else:
                    if r_idx % 2 == 0:
                        shade_cell(cell, "F1F5F9")
                    for p in cell.paragraphs:
                        p.paragraph_format.space_before = Pt(2)
                        p.paragraph_format.space_after = Pt(2)
                        for run in p.runs:
                            run.font.size = Pt(9.5)
        spacer = doc.add_paragraph("")
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(4)
        table_rows = []

    for line in lines:
        if line.strip() == "<!-- COVER_PAGE_START -->":
            in_cover = True
            cover_lines = []
            continue
        if line.strip() == "<!-- COVER_PAGE_END -->":
            in_cover = False
            render_cover_page(cover_lines)
            cover_lines = []
            continue
        if in_cover:
            cover_lines.append(line)
            continue
        if line.strip() == "<!-- PAGEBREAK -->":
            flush_table()
            doc.add_page_break()
            continue
        if line.strip().startswith("```"):
            flush_table()
            if not in_code:
                in_code = True
                code_buf = []
            else:
                in_code = False
                p = doc.add_paragraph()
                run = p.add_run("\n".join(code_buf))
                run.font.name = "Consolas"
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
            continue
        if in_code:
            code_buf.append(line)
            continue

        if "|" in line and line.strip().startswith("|") and line.strip().endswith("|"):
            table_rows.append([c for c in line.strip().strip("|").split("|")])
            continue
        else:
            flush_table()

        h_match = re.match(r"^(#{1,4})\s+(.*)$", line)
        if h_match:
            lvl = min(len(h_match.group(1)), 3)
            text = re.sub(r"\*\*([^*]+)\*\*", r"\1", h_match.group(2).strip()).replace("`", "")
            heading = doc.add_heading(text, level=lvl)
            heading.paragraph_format.space_before = Pt(12 if lvl <= 2 else 8)
            heading.paragraph_format.space_after = Pt(4)
            heading.paragraph_format.keep_with_next = True
            for run in heading.runs:
                run.font.color.rgb = RGBColor(0x0C, 0x4A, 0x6E)
            continue

        img_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", line.strip())
        if img_match:
            cap, rel = img_match.group(1), img_match.group(2)
            raw_path = (DOCS_DIR / rel).resolve()
            png_candidate = raw_path if raw_path.suffix.lower() in (".png", ".jpg", ".jpeg") else raw_path.with_suffix(".png")
            if png_candidate.is_file():
                doc.add_picture(str(png_candidate), width=Inches(6.2))
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(8)
                run = p.add_run(f"Hình: {cap}")
                run.italic = True
                run.font.size = Pt(9.5)
                run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
            else:
                p = doc.add_paragraph()
                run = p.add_run(f"[Hình/Sơ đồ: {cap} — xem tệp {rel}]")
                run.italic = True
                run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
            continue

        if re.match(r"^[-*]\s+", line.strip()):
            text = re.sub(r"^[-*]\s+", "", line.strip())
            text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text).replace("`", "")
            doc.add_paragraph(text, style="List Bullet")
            continue

        if line.strip().startswith("> "):
            text = re.sub(r"\*\*([^*]+)\*\*", r"\1", line.strip()[2:]).replace("`", "")
            p = doc.add_paragraph(text)
            if p.runs:
                p.runs[0].italic = True
                p.runs[0].font.color.rgb = RGBColor(0x03, 0x69, 0xA1)
            continue

        if line.strip() == "---" or not line.strip():
            continue

        text = re.sub(r"\*\*([^*]+)\*\*", r"\1", line.strip()).replace("`", "")
        doc.add_paragraph(text)

    flush_table()
    doc.save(str(out_path))


def find_browser() -> Optional[str]:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


def export_pdf(html_path: Path, pdf_path: Path) -> bool:
    browser = find_browser()
    if not browser:
        print("Warning: No Edge/Chrome found for headless PDF export.", file=sys.stderr)
        return False
    cmd = [
        browser,
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        f"--print-to-pdf={pdf_path.resolve()}",
        "--print-to-pdf-no-header",
        html_path.resolve().as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return res.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 0


def render_svgs_to_png(diagrams: dict[str, Path]) -> None:
    """Render SVG diagrams to crisp PNGs via headless Edge/Chrome for DOCX embedding."""
    browser = find_browser()
    if not browser:
        return
    for name, svg_path in diagrams.items():
        png_path = svg_path.with_suffix(".png")
        html_wrapper = svg_path.with_suffix(".wrap.html")
        svg_text = svg_path.read_text(encoding="utf-8")
        html_wrapper.write_text(
            f'<!DOCTYPE html><html><body style="margin:0;padding:8px;background:#fff;">{svg_text}</body></html>',
            encoding="utf-8",
        )
        subprocess.run(
            [
                browser,
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--window-size=920,360",
                f"--screenshot={png_path.resolve()}",
                html_wrapper.resolve().as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        try:
            html_wrapper.unlink()
        except OSError:
            pass


def main() -> int:
    diagrams = generate_m1_svg_diagrams()
    render_svgs_to_png(diagrams)
    all_ok = True

    # 1. Export M1-M6 Technical Network Report (MD -> DOCX + PDF)
    m_md_path = DOCS_DIR / "BaoCaoKyThuatMang.md"
    if m_md_path.is_file():
        m_text = m_md_path.read_text(encoding="utf-8")
        html_text = markdown_to_html(m_text, diagrams)
        html_path = DOCS_DIR / "evidence" / "BaoCaoKyThuatMang.render.html"
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html_text, encoding="utf-8")

        pdf_path = DOCS_DIR / "BaoCaoKyThuatMang.pdf"
        pdf_ok = export_pdf(html_path, pdf_path)
        print(f"PDF export: {'OK' if pdf_ok else 'FAILED'} -> {pdf_path}")
        all_ok = all_ok and pdf_ok

        docx_path = DOCS_DIR / "BaoCaoKyThuatMang.docx"
        export_docx(m_text, docx_path)
        print(f"DOCX export: OK -> {docx_path}")

    # 2. Export Main Submission Report (docs/BaoCao.md -> docs/BaoCao.docx + docs/BaoCao.pdf)
    main_md_path = DOCS_DIR / "BaoCao.md"
    if main_md_path.is_file():
        main_text = main_md_path.read_text(encoding="utf-8")
        main_docx_path = DOCS_DIR / "BaoCao.docx"
        try:
            export_docx(main_text, main_docx_path)
            print(f"MAIN DOCX export: OK -> {main_docx_path}")
        except PermissionError:
            alt_docx_path = DOCS_DIR / "BaoCao_Moi.docx"
            export_docx(main_text, alt_docx_path)
            print(f"MAIN DOCX locked by Word; wrote updated report to -> {alt_docx_path}")

        main_html = markdown_to_html(main_text, diagrams)
        main_html_path = DOCS_DIR / "evidence" / "BaoCao.render.html"
        main_html_path.write_text(main_html, encoding="utf-8")
        main_pdf_path = DOCS_DIR / "BaoCao.pdf"
        main_pdf_ok = export_pdf(main_html_path, main_pdf_path)
        print(f"MAIN PDF export: {'OK' if main_pdf_ok else 'FAILED'} -> {main_pdf_path}")
        all_ok = all_ok and main_pdf_ok

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

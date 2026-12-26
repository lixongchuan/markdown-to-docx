"""Markdown -> Word (.docx) 导出引擎。

支持标题、段落、行内样式、链接、图片、引用、分隔线、列表（含嵌套/任务列表）、
表格、代码块、页码与常用中文排版参数，并对表单输入做范围校验。
"""
from __future__ import annotations

import base64
import io
import ipaddress
import logging
import math
import re
import socket
import urllib.parse
import urllib.request

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import (
    WD_ALIGN_PARAGRAPH,
    WD_LINE_SPACING,
    WD_TAB_ALIGNMENT,
    WD_TAB_LEADER,
)
from docx.image.image import Image as DocxImage
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from markdown_it import MarkdownIt

from config import (
    ALIGNMENT_MAP,
    DEFAULT_EXPORT_CONFIG,
    FONTS_MAP,
    SPECIAL_CENTERED_KEYWORDS,
    settings,
)

logger = logging.getLogger(__name__)

EMU_PER_INCH = 914400
MAX_REMOTE_IMAGE_BYTES = 5 * 1024 * 1024
BULLETS = ('•', '◦', '▪')
BULLET_CHARS = {'dot': '•', 'hollow': '◦', 'square': '▪'}
BULLET_COLOR = RGBColor(0x59, 0x59, 0x59)
BULLET_FONT = {'west': 'Arial', 'east': 'Arial'}
ORDERED_STYLES = (
    'decimal', 'decimal_paren', 'paren_decimal',
    'chinese_dun', 'chinese_paren', 'chinese_hierarchy', 'circled',
)
UNORDERED_STYLES = ('dot', 'hollow', 'square', 'none')
LIST_MARKERS = ('auto',) + ORDERED_STYLES + UNORDERED_STYLES
CIRCLED_NUMBERS = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
LIST_LEVEL_START_IN = 0.06
LIST_LEVEL_STEP_IN = 0.28
LIST_MARKER_GAP_IN = 0.05  # 原生编号后缀为空格时的视觉间距估算
_CHINESE_DIGITS = '零一二三四五六七八九'
CODE_BG = 'F2F2F2'
CODE_HEADER_BG = 'E1E4E8'
TABLE_HEADER_BG = 'E7E6E6'
QUOTE_BORDER_COLOR = 'B0B0B0'
HR_COLOR = 'BFBFBF'


# ---------------------------------------------------------------------------
# 配置校验
# ---------------------------------------------------------------------------
def _to_float(value, default: float, lo: float, hi: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return max(lo, min(hi, number))


def _to_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text == '':
        return default
    return text not in ('0', 'false', 'no', 'off')


def normalize_config(raw: dict | None) -> dict:
    """将前端表单/未知输入收敛为合法配置，非法值回退默认值。"""
    c = raw or {}
    cfg = dict(DEFAULT_EXPORT_CONFIG)
    cfg.update({
        'page_margin_top': _to_float(c.get('page_margin_top'), cfg['page_margin_top'], 0.2, 3.0),
        'page_margin_bottom': _to_float(c.get('page_margin_bottom'), cfg['page_margin_bottom'], 0.2, 3.0),
        'page_margin_left': _to_float(c.get('page_margin_left'), cfg['page_margin_left'], 0.2, 3.0),
        'page_margin_right': _to_float(c.get('page_margin_right'), cfg['page_margin_right'], 0.2, 3.0),
        'line_spacing': _to_float(c.get('line_spacing'), cfg['line_spacing'], 0.8, 3.0),
        'space_before': _to_float(c.get('space_before'), cfg['space_before'], 0.0, 72.0),
        'space_after': _to_float(c.get('space_after'), cfg['space_after'], 0.0, 72.0),
        'font_size': _to_float(c.get('font_size'), cfg['font_size'], 8.0, 36.0),
    })
    for key in ('body_font', 'heading_font', 'code_font'):
        value = c.get(key)
        if value in FONTS_MAP:
            cfg[key] = value
    alignment = str(c.get('alignment', cfg['alignment'])).upper()
    if alignment in ALIGNMENT_MAP:
        cfg['alignment'] = alignment
    orientation = str(c.get('orientation', cfg['orientation'])).upper()
    if orientation in ('PORTRAIT', 'LANDSCAPE'):
        cfg['orientation'] = orientation
    indent_style = str(c.get('indent_style', cfg['indent_style']))
    if indent_style in ('first_line_2', 'none'):
        cfg['indent_style'] = indent_style
    cfg['page_number'] = _to_bool(c.get('page_number'), cfg['page_number'])
    marker = str(c.get('list_marker', '')).strip()
    if marker not in LIST_MARKERS or marker == '':
        # 旧表单/旧 localStorage 兼容迁移
        if 'show_bullets' in c or 'ordered_style' in c:
            show_value = str(c.get('show_bullets', '1')).strip().lower()
            bullets_hidden = show_value in ('0', 'false', 'no', 'off', '')
            old_ordered = str(c.get('ordered_style', 'decimal')).strip()
            if bullets_hidden:
                marker = 'none'
            elif old_ordered in ORDERED_STYLES and old_ordered != 'decimal':
                marker = old_ordered
            else:
                marker = 'auto'
        else:
            marker = 'auto'
    cfg['list_marker'] = marker
    return cfg



def _chinese_numeral(n: int) -> str:
    """把 1-9999 转为常用中文数字（十/十一/二十/一百零一/一百一十）。"""
    if n <= 0:
        return str(n)
    if n < 10:
        return _CHINESE_DIGITS[n]
    if n < 20:
        return '十' + (_CHINESE_DIGITS[n - 10] if n > 10 else '')
    if n < 100:
        tens, ones = divmod(n, 10)
        return _CHINESE_DIGITS[tens] + '十' + (_CHINESE_DIGITS[ones] if ones else '')
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        out = _CHINESE_DIGITS[hundreds] + '百'
        if rest == 0:
            return out
        if rest < 10:
            return out + '零' + _CHINESE_DIGITS[rest]
        if rest < 20:
            return out + '一十' + (_CHINESE_DIGITS[rest - 10] if rest > 10 else '')
        tens, ones = divmod(rest, 10)
        return out + _CHINESE_DIGITS[tens] + '十' + (_CHINESE_DIGITS[ones] if ones else '')
    if n < 10000:
        thousands, rest = divmod(n, 1000)
        out = _CHINESE_DIGITS[thousands] + '千'
        if rest == 0:
            return out
        if rest < 100:
            return out + '零' + _chinese_numeral(rest)
        return out + _chinese_numeral(rest)
    return str(n)


def format_ordered_marker(number: int, style: str = 'decimal', level: int = 0) -> str:
    """按编号风格生成有序列表标记（不含制表符）。"""
    if style == 'chinese_hierarchy':
        cycle = ('chinese_dun', 'chinese_paren', 'decimal', 'paren_decimal', 'circled')
        style = cycle[level % len(cycle)]
    if style == 'decimal_paren':
        return f'{number})'
    if style == 'paren_decimal':
        return f'（{number}）'
    if style == 'chinese_dun':
        return f'{_chinese_numeral(number)}、'
    if style == 'chinese_paren':
        return f'（{_chinese_numeral(number)}）'
    if style == 'circled':
        if 1 <= number <= len(CIRCLED_NUMBERS):
            return CIRCLED_NUMBERS[number - 1]
        return f'（{number}）'
    return f'{number}.'


def ordered_level_format(style: str, level: int) -> tuple[str, str]:
    """返回 Word 原生编号的 (numFmt, lvlText)。"""
    resolved = style
    if style == 'chinese_hierarchy':
        cycle = ('chinese_dun', 'chinese_paren', 'decimal', 'paren_decimal', 'circled')
        resolved = cycle[level % len(cycle)]
    placeholder = f'%{level + 1}'
    if resolved == 'decimal_paren':
        return 'decimal', f'{placeholder})'
    if resolved == 'paren_decimal':
        return 'decimal', f'（{placeholder}）'
    if resolved == 'chinese_dun':
        return 'chineseCounting', f'{placeholder}、'
    if resolved == 'chinese_paren':
        return 'chineseCounting', f'（{placeholder}）'
    if resolved == 'circled':
        return 'decimalEnclosedCircle', placeholder
    return 'decimal', f'{placeholder}.'


def _marker_width_em(marker: str) -> float:
    """估算标记渲染宽度（em），用于让制表位紧贴标记、避免文字间距过大。"""
    width = 0.0
    for ch in marker:
        if ch in '•◦▪':
            width += 0.4
        elif ch in '（）、，。；：·':
            width += 1.0
        elif ch in '.):':
            width += 0.3
        elif ch in '(':
            width += 0.3
        elif ch.isdigit() or ch.isascii() and ch.isalpha():
            width += 0.55
        elif ord(ch) >= 0x2E80:
            width += 1.0
        else:
            width += 0.5
    return width

# ---------------------------------------------------------------------------
# 远程图片安全校验
# ---------------------------------------------------------------------------
def _validate_remote_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ('http', 'https'):
        raise ValueError('仅支持 http/https 图片')
    host = parsed.hostname
    if not host:
        raise ValueError('图片地址缺少主机名')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    if port not in (80, 443):
        raise ValueError('图片端口不受支持')
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError('无法解析图片主机')
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        candidates = [address]
        mapped = getattr(address, 'ipv4_mapped', None)
        if mapped is not None:
            candidates.append(mapped)
        for ip in candidates:
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                raise ValueError('禁止访问内网地址')


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        _validate_remote_url(target)
        return super().redirect_request(req, fp, code, msg, headers, target)


# ---------------------------------------------------------------------------
# 导出器
# ---------------------------------------------------------------------------
class DocxGenerator:
    def __init__(self, markdown_text: str, config: dict | None = None):
        self.md_text = markdown_text or ''
        self.config = normalize_config(config)
        self.doc = Document()
        self.md_parser = MarkdownIt(
            'gfm-like',
            {'html': False, 'linkify': True, 'typographer': False, 'breaks': False},
        )
        self.list_stack: list[dict] = []
        self.quote_depth = 0
        self._content_width_in = 6.0
        self._content_height_in = 9.0
        self._body_font = self._font('body_font')
        self._heading_font = self._font('heading_font')
        self._code_font = self._font('code_font')

        # Word 原生列表编号（numbering.xml）状态
        self._numbering = self.doc.part.numbering_part.element
        abs_ids = [
            int(el.get(qn('w:abstractNumId')))
            for el in self._numbering.findall(qn('w:abstractNum'))
            if el.get(qn('w:abstractNumId')) is not None
        ]
        num_ids = [
            int(el.get(qn('w:numId')))
            for el in self._numbering.findall(qn('w:num'))
            if el.get(qn('w:numId')) is not None
        ]
        self._next_abstract_num_id = max(abs_ids, default=0) + 1
        self._next_num_id = max(num_ids, default=0) + 1
        self._ordered_abstract_cache: dict[str, int] = {}
        self._bullet_abstract_cache: dict[str, int] = {}
        self._bullet_num_cache: dict[str, int] = {}
        self._heading_num_id: int | None = None
        self._heading_num_style: str | None = None
        self._heading_num_used = False

    def _font(self, key: str) -> dict:
        return FONTS_MAP.get(self.config.get(key, ''), FONTS_MAP['song'])

    # ------------------------------------------------------------------
    # 主流程
    # ------------------------------------------------------------------
    def generate(self):
        self._setup_page_layout()
        self._define_styles()
        self._parse_and_build()
        self._finalize_document()
        return self.doc

    def _setup_page_layout(self):
        section = self.doc.sections[0]
        c = self.config
        section.top_margin = Inches(c['page_margin_top'])
        section.bottom_margin = Inches(c['page_margin_bottom'])
        section.left_margin = Inches(c['page_margin_left'])
        section.right_margin = Inches(c['page_margin_right'])

        # 默认 A4 纸张
        page_width, page_height = 8.27, 11.69
        if c['orientation'] == 'LANDSCAPE':
            section.orientation = WD_ORIENT.LANDSCAPE
            page_width, page_height = page_height, page_width
        else:
            section.orientation = WD_ORIENT.PORTRAIT
        section.page_width = Inches(page_width)
        section.page_height = Inches(page_height)

        self._content_width_in = max(
            2.0, page_width - c['page_margin_left'] - c['page_margin_right']
        )
        self._content_height_in = max(
            2.0, page_height - c['page_margin_top'] - c['page_margin_bottom']
        )

    def _define_styles(self):
        c = self.config
        fs = c['font_size']

        # 正文
        normal = self.doc.styles['Normal']
        self._set_style_font(normal, self._body_font, fs)
        pf = normal.paragraph_format
        pf.alignment = ALIGNMENT_MAP[c['alignment']]
        pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        pf.line_spacing = c['line_spacing']
        pf.space_before = Pt(c['space_before'])
        pf.space_after = Pt(c['space_after'])
        pf.first_line_indent = Pt(fs * 2) if c['indent_style'] == 'first_line_2' else Pt(0)

        # 标题 1~6（使用内置样式，保留 Word 大纲级别与导航）
        heading_sizes = (fs + 8, fs + 5, fs + 3, fs + 2, fs + 1, fs)
        heading_before = (18, 16, 14, 12, 10, 8)
        heading_after = (12, 10, 8, 6, 5, 4)
        for level in range(1, 7):
            style = self.doc.styles[f'Heading {level}']
            self._set_style_font(
                style, self._heading_font, heading_sizes[level - 1],
                bold=True, color=RGBColor(0, 0, 0),
            )
            style.font.italic = False
            self._write_rfonts(style.element.get_or_add_rPr(), self._heading_font)
            hpf = style.paragraph_format
            hpf.first_line_indent = Pt(0)
            hpf.alignment = WD_ALIGN_PARAGRAPH.CENTER if level == 1 else WD_ALIGN_PARAGRAPH.LEFT
            hpf.space_before = Pt(heading_before[level - 1])
            hpf.space_after = Pt(heading_after[level - 1])
            hpf.line_spacing = 1.15
            hpf.keep_with_next = True

        # 代码块
        code_style = self._get_or_create_style('CodeBlockText')
        code_style.base_style = self.doc.styles['Normal']
        self._set_style_font(code_style, self._code_font, max(9.0, fs - 2))
        self._write_rfonts(code_style.element.get_or_add_rPr(), self._code_font)
        cpf = code_style.paragraph_format
        cpf.first_line_indent = Pt(0)
        cpf.left_indent = Pt(0)
        cpf.line_spacing_rule = WD_LINE_SPACING.SINGLE
        cpf.space_before = Pt(0)
        cpf.space_after = Pt(0)
        cpf.alignment = WD_ALIGN_PARAGRAPH.LEFT

        header_style = self._get_or_create_style('CodeBlockHeader')
        header_style.base_style = self.doc.styles['Normal']
        self._set_style_font(
            header_style, {'west': 'Arial', 'east': 'Arial'}, 9,
            bold=True, color=RGBColor(60, 60, 60),
        )
        hpf = header_style.paragraph_format
        hpf.first_line_indent = Pt(0)
        hpf.space_before = Pt(0)
        hpf.space_after = Pt(0)
        hpf.line_spacing_rule = WD_LINE_SPACING.SINGLE

        # 列表
        list_style = self._get_or_create_style('ListParagraphVisual')
        list_style.base_style = self.doc.styles['Normal']
        lpf = list_style.paragraph_format
        lpf.first_line_indent = Pt(0)
        lpf.space_before = Pt(0)
        lpf.space_after = Pt(0)
        lpf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        lpf.line_spacing = c['line_spacing']

        # 引用
        quote_style = self._get_or_create_style('QuoteText')
        quote_style.base_style = self.doc.styles['Normal']
        qpf = quote_style.paragraph_format
        qpf.first_line_indent = Pt(0)
        qpf.left_indent = Inches(0.3)
        qpf.right_indent = Inches(0.15)
        qpf.space_before = Pt(4)
        qpf.space_after = Pt(4)

    def _finalize_document(self):
        props = self.doc.core_properties
        match = re.search(r'^#\s+(.+)$', self.md_text, re.MULTILINE)
        if match:
            title = re.sub(r'[*_`\[\]()#]', '', match.group(1)).strip()
            if title:
                props.title = title[:200]
        props.author = 'Markdown Master'
        props.comments = 'Generated by Markdown Master'

        if self.config['page_number']:
            self._add_page_number_footer()

    def _add_page_number_footer(self):
        footer = self.doc.sections[0].footer
        p = footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Pt(0)

        def add_text(text: str):
            run = p.add_run(text)
            self._apply_run_font(run, self._body_font, 9)

        add_text('第 ')
        self._append_field(p, 'PAGE', '1')
        add_text(' 页')

    def _append_field(self, paragraph, field: str, placeholder: str):
        def styled_run():
            run = paragraph.add_run()
            self._apply_run_font(run, self._body_font, 9)
            return run

        run = styled_run()
        begin = OxmlElement('w:fldChar')
        begin.set(qn('w:fldCharType'), 'begin')
        run._r.append(begin)

        run = styled_run()
        instr = OxmlElement('w:instrText')
        instr.set(qn('xml:space'), 'preserve')
        instr.text = f' {field} '
        run._r.append(instr)

        run = styled_run()
        sep = OxmlElement('w:fldChar')
        sep.set(qn('w:fldCharType'), 'separate')
        run._r.append(sep)

        run = styled_run()
        text = OxmlElement('w:t')
        text.text = placeholder
        run._r.append(text)

        run = styled_run()
        end = OxmlElement('w:fldChar')
        end.set(qn('w:fldCharType'), 'end')
        run._r.append(end)

    # ------------------------------------------------------------------
    # 解析与构建
    # ------------------------------------------------------------------
    def _parse_and_build(self):
        tokens = self.md_parser.parse(self.md_text)
        i = 0
        while i < len(tokens):
            token = tokens[i]
            t = token.type

            if t == 'bullet_list_open':
                info = self._begin_list('bullet', len(self.list_stack), start=1)
                self.list_stack.append({
                    'type': 'bullet', 'index': 0, 'first_para': False, **info,
                })
                i += 1
            elif t == 'ordered_list_open':
                try:
                    start = int((token.attrs or {}).get('start', 1))
                except (TypeError, ValueError):
                    start = 1
                info = self._begin_list('ordered', len(self.list_stack), start=start)
                self.list_stack.append({
                    'type': 'ordered', 'index': start - 1, 'first_para': False, **info,
                })
                i += 1
            elif t in ('bullet_list_close', 'ordered_list_close'):
                if self.list_stack:
                    self.list_stack.pop()
                i += 1
            elif t == 'list_item_open':
                if self.list_stack:
                    self.list_stack[-1]['index'] += 1
                    self.list_stack[-1]['first_para'] = True
                i += 1
            elif t == 'list_item_close':
                i += 1
            elif t == 'blockquote_open':
                self.quote_depth += 1
                i += 1
            elif t == 'blockquote_close':
                self.quote_depth = max(0, self.quote_depth - 1)
                i += 1
            elif t == 'heading_open':
                self._start_heading_scope()
                try:
                    level = int(token.tag[1:])
                except (ValueError, IndexError):
                    level = 1
                inline = tokens[i + 1] if i + 1 < len(tokens) else None
                if inline is not None:
                    self._add_heading(inline, level)
                i += 3
            elif t == 'paragraph_open':
                inline = tokens[i + 1] if i + 1 < len(tokens) else None
                if inline is not None:
                    if self.list_stack:
                        self._add_list_paragraph(inline)
                    else:
                        self._add_paragraph(inline)
                i += 3
            elif t == 'table_open':
                i = self._process_table(tokens, i)
            elif t in ('fence', 'code_block'):
                self._add_code_block(token)
                i += 1
            elif t == 'hr':
                self._add_horizontal_rule()
                i += 1
            else:
                i += 1

    # ------------------------------------------------------------------
    # 块级元素
    # ------------------------------------------------------------------
    def _add_heading(self, inline_token, level: int):
        level = max(1, min(6, level))
        p = self.doc.add_paragraph(style=f'Heading {level}')
        # 标题明确不使用项目符号/编号，也不继承悬挂缩进
        pPr = p._p.get_or_add_pPr()
        numPr = pPr.find(qn('w:numPr'))
        if numPr is not None:
            pPr.remove(numPr)
        p.paragraph_format.left_indent = Inches(0)
        p.paragraph_format.first_line_indent = Pt(0)
        self._strip_heading_markers(inline_token)
        content = (inline_token.content or '').strip()
        if content in SPECIAL_CENTERED_KEYWORDS:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._process_inline(p, inline_token, base_bold=True)

    @staticmethod
    def _strip_heading_markers(inline_token):
        """清理标题文字首尾自带的项目符号（如 AI/复制文本常见的 • 标题 •）。"""
        children = inline_token.children or []
        text_children = [c for c in children if c.type == 'text']
        if not text_children:
            return
        first = text_children[0]
        last = text_children[-1]

        # 先去掉首部项目符号 / 字面量 "- "、"* "
        new_first = re.sub(r'^\s*[•●◦▪■□◆◇·・]+\s*', '', first.content)
        if new_first == first.content:
            new_first = re.sub(r'^\s*[-*]\s+', '', first.content)
        # 去掉尾部多余的项目符号
        if first is last:
            new_first = re.sub(r'\s*[•●◦▪■□◆◇·・]+\s*$', '', new_first)
        new_last = re.sub(r'\s*[•●◦▪■□◆◇·・]+\s*$', '', last.content)

        # 防止清理后标题变空
        remaining = []
        for child in children:
            if child is first:
                remaining.append(new_first)
            elif child is last:
                remaining.append(new_last)
            elif child.type == 'text':
                remaining.append(child.content)
        if not ''.join(remaining).strip():
            return
        first.content = new_first
        if last is not first:
            last.content = new_last
        # 同步纯文本内容，供居中关键词等判断使用
        inline_token.content = ''.join(
            c.content for c in children if c.type in ('text', 'code_inline')
        )

    def _add_paragraph(self, inline_token):
        content = (inline_token.content or '').strip()
        if self.quote_depth > 0:
            p = self.doc.add_paragraph(style='QuoteText')
            self._set_quote_paragraph(p, self.quote_depth)
        else:
            p = self.doc.add_paragraph()
        if content in SPECIAL_CENTERED_KEYWORDS:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._process_inline(p, inline_token)

    def _set_quote_paragraph(self, paragraph, depth: int):
        pPr = paragraph._p.get_or_add_pPr()
        pBdr = pPr.find(qn('w:pBdr'))
        if pBdr is None:
            pBdr = OxmlElement('w:pBdr')
            pPr.append(pBdr)
        left = OxmlElement('w:left')
        left.set(qn('w:val'), 'single')
        left.set(qn('w:sz'), '18')
        left.set(qn('w:space'), '8')
        left.set(qn('w:color'), QUOTE_BORDER_COLOR)
        pBdr.append(left)
        paragraph.paragraph_format.left_indent = Inches(0.25 * depth + 0.15)
        paragraph.paragraph_format.right_indent = Inches(0.15)
        paragraph.paragraph_format.first_line_indent = Pt(0)

    def _add_horizontal_rule(self):
        p = self.doc.add_paragraph()
        pPr = p._p.get_or_add_pPr()
        pBdr = OxmlElement('w:pBdr')
        bottom = OxmlElement('w:bottom')
        bottom.set(qn('w:val'), 'single')
        bottom.set(qn('w:sz'), '6')
        bottom.set(qn('w:space'), '1')
        bottom.set(qn('w:color'), HR_COLOR)
        pBdr.append(bottom)
        pPr.append(pBdr)
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(12)
        p.paragraph_format.first_line_indent = Pt(0)

    # ------------------------------------------------------------------
    # 原生列表编号（numbering.xml）与列表项
    # ------------------------------------------------------------------
    def _start_heading_scope(self):
        """每个新标题开启新的序号分组：后续有序列表重新从 1 开始。"""
        self._heading_num_id = None
        self._heading_num_style = None
        self._heading_num_used = False

    def _effective_list_style(self, source_type: str) -> tuple[str, str]:
        marker = self.config['list_marker']
        if marker == 'auto':
            if source_type == 'ordered':
                return 'ordered', 'decimal'
            return 'bullet', 'auto_bullets'
        if marker in ORDERED_STYLES:
            return 'ordered', marker
        if marker in UNORDERED_STYLES:
            return 'bullet', marker
        return ('ordered', 'decimal') if source_type == 'ordered' else ('bullet', 'auto_bullets')

    def _begin_list(self, source_type: str, level: int, start: int) -> dict:
        mode, style = self._effective_list_style(source_type)
        if mode == 'ordered':
            num_id = self._ordered_list_num_id(style, level, start)
        elif style == 'none':
            num_id = None
        else:
            num_id = self._bullet_num_id(style)
        return {
            'effective_mode': mode,
            'effective_style': style,
            'num_id': num_id,
            'level': level,
        }

    def _ordered_list_num_id(self, style: str, level: int, start: int) -> int:
        parent = self.list_stack[-1] if self.list_stack else None
        if parent is not None and parent.get('effective_mode') == 'ordered':
            if start != 1:
                return self._create_num(
                    self._get_ordered_abstract_id(style), start=start, ilvl=level
                )
            return parent['num_id']
        if level == 0:
            if self._heading_num_id is None or self._heading_num_style != style:
                self._heading_num_id = self._create_num(
                    self._get_ordered_abstract_id(style), start=start, ilvl=0
                )
                self._heading_num_style = style
                self._heading_num_used = False
            elif start != 1 and self._heading_num_used:
                # 同一标题作用域内显式重新指定起始值时，切换到新的编号实例
                self._heading_num_id = self._create_num(
                    self._get_ordered_abstract_id(style), start=start, ilvl=0
                )
                self._heading_num_style = style
                self._heading_num_used = False
            return self._heading_num_id
        # 无序父项下的有序子列表：每个列表块单独编号，从而按父项自然重置
        return self._create_num(
            self._get_ordered_abstract_id(style), start=start, ilvl=level
        )

    def _get_ordered_abstract_id(self, style: str) -> int:
        if style in self._ordered_abstract_cache:
            return self._ordered_abstract_cache[style]
        fs = self.config['font_size']
        specs = []
        for level in range(9):
            num_fmt, lvl_text = ordered_level_format(style, level)
            sample = format_ordered_marker(1, style, level)
            hanging = _marker_width_em(sample) * fs / 72.0 + LIST_MARKER_GAP_IN
            left = LIST_LEVEL_START_IN + level * LIST_LEVEL_STEP_IN + hanging
            specs.append({
                'numFmt': num_fmt,
                'lvlText': lvl_text,
                'left': left,
                'hanging': hanging,
            })
        abs_id = self._create_abstract_num(specs, bullet=False)
        self._ordered_abstract_cache[style] = abs_id
        return abs_id

    def _bullet_num_id(self, style: str) -> int:
        if style in self._bullet_num_cache:
            return self._bullet_num_cache[style]
        if style == 'auto_bullets':
            chars = [BULLETS[level % len(BULLETS)] for level in range(9)]
        else:
            chars = [BULLET_CHARS.get(style, BULLETS[0])] * 9
        fs = self.config['font_size']
        specs = []
        for level, char in enumerate(chars):
            hanging = _marker_width_em(char) * fs / 72.0 + LIST_MARKER_GAP_IN
            left = LIST_LEVEL_START_IN + level * LIST_LEVEL_STEP_IN + hanging
            specs.append({
                'numFmt': 'bullet',
                'lvlText': char,
                'left': left,
                'hanging': hanging,
            })
        abs_id = self._create_abstract_num(specs, bullet=True)
        self._bullet_abstract_cache[style] = abs_id
        num_id = self._create_num(abs_id)
        self._bullet_num_cache[style] = num_id
        return num_id

    def _create_abstract_num(self, level_specs: list[dict], bullet: bool) -> int:
        abs_id = self._next_abstract_num_id
        self._next_abstract_num_id += 1
        abs_el = OxmlElement('w:abstractNum')
        abs_el.set(qn('w:abstractNumId'), str(abs_id))
        nsid = OxmlElement('w:nsid')
        nsid.set(qn('w:val'), f'{0x10000000 + abs_id:08X}')
        abs_el.append(nsid)
        multi = OxmlElement('w:multiLevelType')
        multi.set(qn('w:val'), 'multilevel')
        abs_el.append(multi)

        for level, spec in enumerate(level_specs):
            lvl = OxmlElement('w:lvl')
            lvl.set(qn('w:ilvl'), str(level))

            start_el = OxmlElement('w:start')
            start_el.set(qn('w:val'), '1')
            lvl.append(start_el)

            num_fmt = OxmlElement('w:numFmt')
            num_fmt.set(qn('w:val'), spec['numFmt'])
            lvl.append(num_fmt)

            suff = OxmlElement('w:suff')
            suff.set(qn('w:val'), 'space')
            lvl.append(suff)

            lvl_text = OxmlElement('w:lvlText')
            lvl_text.set(qn('w:val'), spec['lvlText'])
            lvl.append(lvl_text)

            jc = OxmlElement('w:lvlJc')
            jc.set(qn('w:val'), 'left')
            lvl.append(jc)

            p_pr = OxmlElement('w:pPr')
            ind = OxmlElement('w:ind')
            ind.set(qn('w:left'), str(int(round(spec['left'] * 1440))))
            ind.set(qn('w:hanging'), str(int(round(spec['hanging'] * 1440))))
            p_pr.append(ind)
            lvl.append(p_pr)

            if bullet:
                r_pr = OxmlElement('w:rPr')
                r_fonts = OxmlElement('w:rFonts')
                for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
                    r_fonts.set(qn(attr), 'Arial')
                r_pr.append(r_fonts)
                color = OxmlElement('w:color')
                color.set(qn('w:val'), '595959')
                r_pr.append(color)
                lvl.append(r_pr)

            abs_el.append(lvl)

        self._append_abstract_num(abs_el)
        return abs_id

    def _append_abstract_num(self, abs_el):
        first_num = self._numbering.find(qn('w:num'))
        if first_num is not None:
            first_num.addprevious(abs_el)
            return
        cleanup = self._numbering.find(qn('w:numIdMacAtCleanup'))
        if cleanup is not None:
            cleanup.addprevious(abs_el)
        else:
            self._numbering.append(abs_el)

    def _create_num(self, abs_id: int, start: int | None = None, ilvl: int = 0) -> int:
        num_id = self._next_num_id
        self._next_num_id += 1
        num_el = OxmlElement('w:num')
        num_el.set(qn('w:numId'), str(num_id))
        abs_ref = OxmlElement('w:abstractNumId')
        abs_ref.set(qn('w:val'), str(abs_id))
        num_el.append(abs_ref)
        if start is not None and start != 1:
            override = OxmlElement('w:lvlOverride')
            override.set(qn('w:ilvl'), str(ilvl))
            start_override = OxmlElement('w:startOverride')
            start_override.set(qn('w:val'), str(start))
            override.append(start_override)
            num_el.append(override)
        cleanup = self._numbering.find(qn('w:numIdMacAtCleanup'))
        if cleanup is not None:
            cleanup.addprevious(num_el)
        else:
            self._numbering.append(num_el)
        return num_id

    def _list_level_metrics(self, mode: str, style: str, level: int) -> tuple[float, float]:
        if mode == 'ordered':
            sample = format_ordered_marker(1, style, level)
        elif style == 'auto_bullets':
            sample = BULLETS[level % len(BULLETS)]
        else:
            sample = BULLET_CHARS.get(style, BULLETS[0])
        hanging = _marker_width_em(sample) * self.config['font_size'] / 72.0 + LIST_MARKER_GAP_IN
        left = LIST_LEVEL_START_IN + level * LIST_LEVEL_STEP_IN + hanging
        return hanging, left

    @staticmethod
    def _apply_num_pr(paragraph, num_id: int, ilvl: int):
        p_pr = paragraph._p.get_or_add_pPr()
        num_pr = p_pr.get_or_add_numPr()
        ilvl_el = num_pr.get_or_add_ilvl()
        ilvl_el.set(qn('w:val'), str(ilvl))
        num_id_el = num_pr.get_or_add_numId()
        num_id_el.set(qn('w:val'), str(num_id))

    def _add_list_paragraph(self, inline_token):
        info = self.list_stack[-1]
        level = len(self.list_stack) - 1
        is_first = info['first_para']
        task_state = self._extract_task_state(inline_token) if is_first else None
        if is_first:
            info['first_para'] = False

        p = self.doc.add_paragraph(style='ListParagraphVisual')
        p.paragraph_format.space_after = Pt(3)
        fs = self.config['font_size']

        # 任务列表：保留复选框语义，不使用普通编号
        if task_state is not None:
            marker = '☑' if task_state else '☐'
            hanging = _marker_width_em(marker) * fs / 72.0 + LIST_MARKER_GAP_IN
            left_indent = LIST_LEVEL_START_IN + level * LIST_LEVEL_STEP_IN + hanging
            p.paragraph_format.left_indent = Inches(left_indent)
            if is_first:
                p.paragraph_format.first_line_indent = Inches(-hanging)
                p.paragraph_format.tab_stops.add_tab_stop(
                    Inches(left_indent), WD_TAB_ALIGNMENT.LEFT, WD_TAB_LEADER.SPACES
                )
                run = p.add_run(marker + '\t')
                self._apply_run_font(run, BULLET_FONT, fs)
                run.font.color.rgb = BULLET_COLOR
            else:
                p.paragraph_format.first_line_indent = Inches(0)
            self._process_inline(p, inline_token)
            return

        mode = info['effective_mode']
        style = info['effective_style']
        num_id = info['num_id']

        # 不显示任何列表标记：保留层级缩进，不写 numPr
        if (mode == 'bullet' and style == 'none') or num_id is None:
            left_indent = LIST_LEVEL_START_IN + level * LIST_LEVEL_STEP_IN
            p.paragraph_format.left_indent = Inches(left_indent)
            p.paragraph_format.first_line_indent = Inches(0)
            self._process_inline(p, inline_token)
            return

        hanging, left_indent = self._list_level_metrics(mode, style, level)
        p.paragraph_format.left_indent = Inches(left_indent)
        if is_first:
            p.paragraph_format.first_line_indent = Inches(-hanging)
            self._apply_num_pr(p, num_id, level)
            if mode == 'ordered' and num_id == self._heading_num_id:
                self._heading_num_used = True
        else:
            # 列表项内的续段与正文对齐，不再重复编号
            p.paragraph_format.first_line_indent = Inches(0)
        self._process_inline(p, inline_token)

    def _extract_task_state(self, inline_token) -> bool | None:
        for child in inline_token.children or []:
            if child.type == 'text':
                match = re.match(r'^\[([ xX])\](?:\s+|$)', child.content)
                if match:
                    child.content = child.content[match.end():]
                    return match.group(1).lower() == 'x'
                return None
            if child.type in ('softbreak', 'hardbreak'):
                continue
            return None
        return None

    def _add_code_block(self, token):
        code = (token.content or '').rstrip('\n')
        info = (token.info or '').strip()
        lang = info.split()[0] if info else 'Code'

        table = self.doc.add_table(rows=2, cols=1)
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        width = Inches(self._content_width_in)
        table.columns[0].width = width
        for row in table.rows:
            row.cells[0].width = width

        header_cell = table.cell(0, 0)
        self._shade_cell(header_cell, CODE_HEADER_BG)
        header_p = header_cell.paragraphs[0]
        header_p.style = 'CodeBlockHeader'
        header_p.paragraph_format.space_before = Pt(2)
        header_p.paragraph_format.space_after = Pt(2)
        header_p.add_run(lang)

        body_cell = table.cell(1, 0)
        self._shade_cell(body_cell, CODE_BG)
        body_p = body_cell.paragraphs[0]
        body_p.style = 'CodeBlockText'
        body_p.paragraph_format.space_before = Pt(4)
        body_p.paragraph_format.space_after = Pt(4)
        run = body_p.add_run(code if code else ' ')
        self._apply_run_font(run, self._code_font, max(9.0, self.config['font_size'] - 2))

    def _process_table(self, tokens, start_index):
        j = start_index + 1
        rows: list[list[dict]] = []
        current_row: list[dict] | None = None

        while j < len(tokens) and tokens[j].type != 'table_close':
            tok = tokens[j]
            if tok.type == 'tr_open':
                current_row = []
            elif tok.type == 'tr_close':
                if current_row is not None:
                    rows.append(current_row)
                current_row = None
            elif tok.type in ('th_open', 'td_open'):
                inline = None
                if j + 1 < len(tokens) and tokens[j + 1].type == 'inline':
                    inline = tokens[j + 1]
                if current_row is not None:
                    current_row.append({
                        'inline': inline,
                        'header': tok.type == 'th_open',
                        'align': self._parse_align(tok.attrs),
                    })
            j += 1

        if not rows:
            return j + 1

        num_cols = max(len(r) for r in rows)
        if num_cols == 0:
            return j + 1

        weights = [4] * num_cols
        for row in rows:
            for col, cell_spec in enumerate(row):
                text = (cell_spec['inline'].content if cell_spec['inline'] else '') or ''
                weights[col] = max(weights[col], min(len(text.strip()), 50))
        widths = self._column_widths(weights, self._content_width_in)

        table = self.doc.add_table(rows=len(rows), cols=num_cols)
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        for col in range(num_cols):
            table.columns[col].width = Inches(widths[col])

        for r_idx, row in enumerate(rows):
            row_is_header = bool(row) and all(cell['header'] for cell in row)
            for c_idx in range(num_cols):
                cell = table.cell(r_idx, c_idx)
                cell.width = Inches(widths[c_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                pf = p.paragraph_format
                pf.first_line_indent = Pt(0)
                pf.space_before = Pt(2)
                pf.space_after = Pt(2)
                pf.line_spacing = 1.15

                if c_idx < len(row):
                    spec = row[c_idx]
                    if spec['inline'] is not None:
                        self._process_inline(p, spec['inline'], base_bold=spec['header'])
                    if spec['header']:
                        self._shade_cell(cell, TABLE_HEADER_BG)
                    if spec['align']:
                        p.alignment = ALIGNMENT_MAP[spec['align']]
                    elif row_is_header:
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    else:
                        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                else:
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT

        self._set_repeat_table_header(table)
        return j + 1

    @staticmethod
    def _parse_align(attrs) -> str | None:
        if not attrs:
            return None
        style = attrs.get('style', '') if isinstance(attrs, dict) else ''
        match = re.search(r'text-align\s*:\s*(left|right|center)', style, re.IGNORECASE)
        if match:
            return match.group(1).upper()
        return None

    @staticmethod
    def _column_widths(weights: list[int], total_width: float) -> list[float]:
        min_width = 0.6
        count = len(weights)
        if count * min_width >= total_width:
            return [total_width / count] * count
        raw = [max(4, w) for w in weights]
        raw_sum = sum(raw)
        widths = [max(min_width, total_width * w / raw_sum) for w in raw]
        # 处理最小宽度导致的总和溢出，从最宽列按比例回收
        overflow = sum(widths) - total_width
        while overflow > 1e-6:
            idx = max(range(count), key=lambda k: widths[k])
            reducible = widths[idx] - min_width
            if reducible <= 1e-9:
                break
            cut = min(reducible, overflow)
            widths[idx] -= cut
            overflow -= cut
        return widths

    @staticmethod
    def _set_repeat_table_header(table):
        if not table.rows:
            return
        tr = table.rows[0]._tr
        trPr = tr.get_or_add_trPr()
        header = OxmlElement('w:tblHeader')
        header.set(qn('w:val'), 'true')
        trPr.append(header)

    # ------------------------------------------------------------------
    # 行内元素
    # ------------------------------------------------------------------
    def _process_inline(self, paragraph, inline_token, base_bold: bool = False):
        if not inline_token.children:
            if inline_token.content:
                run = paragraph.add_run(inline_token.content)
                if base_bold:
                    run.bold = True
            return

        bold = base_bold
        italic = False
        strike = False
        link_url: str | None = None
        link_stack: list[str | None] = []

        for child in inline_token.children:
            ctype = child.type
            if ctype == 'text':
                text = child.content
                if not text:
                    continue
                if link_url:
                    self._add_hyperlink(
                        paragraph, text, link_url,
                        bold=bold, italic=italic, strike=strike,
                    )
                else:
                    run = paragraph.add_run(text)
                    if bold:
                        run.bold = True
                    if italic:
                        run.italic = True
                    if strike:
                        run.font.strike = True
                continue

            if ctype == 'code_inline':
                if link_url:
                    self._add_hyperlink(
                        paragraph, child.content, link_url,
                        bold=bold, italic=italic, strike=strike, code=True,
                    )
                else:
                    run = paragraph.add_run(child.content)
                    self._style_inline_code(run)
                    if bold:
                        run.bold = True
                    if italic:
                        run.italic = True
                    if strike:
                        run.font.strike = True
                continue

            if ctype == 'strong_open':
                bold = True
            elif ctype == 'strong_close':
                bold = base_bold
            elif ctype == 'em_open':
                italic = True
            elif ctype == 'em_close':
                italic = False
            elif ctype == 's_open':
                strike = True
            elif ctype == 's_close':
                strike = False
            elif ctype == 'softbreak':
                paragraph.add_run(' ')
            elif ctype == 'hardbreak':
                run = paragraph.add_run()
                run.add_break()
            elif ctype == 'link_open':
                href = str((child.attrs or {}).get('href', '')).strip()
                link_stack.append(link_url)
                link_url = href if self._is_safe_url(href) else None
            elif ctype == 'link_close':
                link_url = link_stack.pop() if link_stack else None
            elif ctype == 'image':
                attrs = child.attrs or {}
                alt = child.content or attrs.get('alt', '')
                src = str(attrs.get('src', '')).strip()
                self._add_image(paragraph, src, alt)
            elif ctype == 'html_inline':
                run = paragraph.add_run(child.content)
                if bold:
                    run.bold = True
                if italic:
                    run.italic = True
                if strike:
                    run.font.strike = True
            else:
                if child.content:
                    run = paragraph.add_run(child.content)
                    if bold:
                        run.bold = True
                    if italic:
                        run.italic = True
                    if strike:
                        run.font.strike = True

    @staticmethod
    def _is_safe_url(url: str) -> bool:
        if not url or any(ord(ch) < 32 for ch in url):
            return False
        try:
            scheme = urllib.parse.urlsplit(url).scheme.lower()
        except ValueError:
            return False
        return scheme in ('http', 'https', 'mailto', 'tel')

    def _add_hyperlink(
        self, paragraph, text: str, url: str,
        bold: bool = False, italic: bool = False, strike: bool = False,
        code: bool = False,
    ):
        try:
            r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
        except Exception:
            run = paragraph.add_run(text)
            if bold:
                run.bold = True
            if italic:
                run.italic = True
            if strike:
                run.font.strike = True
            return

        hyperlink = OxmlElement('w:hyperlink')
        hyperlink.set(qn('r:id'), r_id)
        run = paragraph.add_run(text)
        if bold:
            run.bold = True
        if italic:
            run.italic = True
        if strike:
            run.font.strike = True
        if code:
            self._style_inline_code(run)
        else:
            run.font.color.rgb = RGBColor(0x05, 0x63, 0xC1)
            run.font.underline = True

        run._r.getparent().remove(run._r)
        hyperlink.append(run._r)
        paragraph._p.append(hyperlink)

    def _style_inline_code(self, run):
        fs = self.config['font_size']
        self._apply_run_font(run, self._code_font, max(8.5, fs - 1.5))
        rpr = run._element.get_or_add_rPr()
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), CODE_BG)
        rpr.append(shd)

    def _add_image(self, paragraph, src: str, alt: str):
        if not src:
            self._add_image_placeholder(paragraph, alt, src)
            return
        try:
            if src.startswith('data:'):
                data = self._decode_data_uri(src)
            elif src.lower().startswith(('http://', 'https://')):
                if not settings.allow_remote_images:
                    raise ValueError('远程图片未启用')
                data = self._fetch_remote_image(src)
            else:
                raise ValueError('仅支持 data URI 与 http(s) 图片')
            image = DocxImage.from_blob(data)
            max_width_emu = int(self._content_width_in * EMU_PER_INCH)
            max_height_emu = int(self._content_height_in * 0.8 * EMU_PER_INCH)
            width_emu, height_emu = image.width, image.height
            scale = 1.0
            if width_emu > max_width_emu:
                scale = min(scale, max_width_emu / width_emu)
            if height_emu > max_height_emu:
                scale = min(scale, max_height_emu / height_emu)
            final_width = int(width_emu * scale)
            paragraph.add_run().add_picture(io.BytesIO(data), width=final_width)
        except Exception as exc:
            logger.info('Image embed failed (%s): %s', alt or src[:80], exc)
            self._add_image_placeholder(paragraph, alt, src)

    def _add_image_placeholder(self, paragraph, alt: str, src: str):
        label = f'[图片: {alt}]' if alt else '[图片]'
        run = paragraph.add_run(label)
        run.italic = True
        run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
        if src and not alt:
            # 保留来源提示但不暴露过长 URL
            pass

    @staticmethod
    def _decode_data_uri(src: str) -> bytes:
        header, sep, payload = src.partition(',')
        if not sep or ';base64' not in header.lower():
            raise ValueError('不支持的 data URI')
        data = base64.b64decode(payload, validate=True)
        if len(data) > MAX_REMOTE_IMAGE_BYTES:
            raise ValueError('图片过大')
        return data

    @staticmethod
    def _fetch_remote_image(url: str) -> bytes:
        _validate_remote_url(url)
        opener = urllib.request.build_opener(_SafeRedirectHandler())
        request = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'MarkdownMaster/1.0',
                'Accept': 'image/*',
            },
        )
        with opener.open(request, timeout=5) as response:
            content_type = response.headers.get_content_type()
            if not content_type.startswith('image/'):
                raise ValueError('返回内容不是图片')
            data = response.read(MAX_REMOTE_IMAGE_BYTES + 1)
        if len(data) > MAX_REMOTE_IMAGE_BYTES:
            raise ValueError('图片过大')
        return data

    # ------------------------------------------------------------------
    # 样式 / OOXML 辅助
    # ------------------------------------------------------------------
    def _set_style_font(
        self, style, font_config: dict, size_pt: float,
        bold: bool = False, color: RGBColor | None = None,
    ):
        style.font.name = font_config['west']
        style.font.size = Pt(size_pt)
        style.font.bold = bold
        if color is not None:
            style.font.color.rgb = color
            # 内置标题样式带 themeColor/themeShade，会覆盖显式颜色，必须清除
            rpr = style.element.get_or_add_rPr()
            color_el = rpr.find(qn('w:color'))
            if color_el is not None:
                for attr in ('themeColor', 'themeShade', 'themeTint'):
                    color_el.attrib.pop(qn('w:' + attr), None)
        self._write_rfonts(style.element.get_or_add_rPr(), font_config)

    @staticmethod
    def _write_rfonts(rpr, font_config: dict):
        rfonts = rpr.find(qn('w:rFonts'))
        if rfonts is None:
            rfonts = OxmlElement('w:rFonts')
            rpr.insert(0, rfonts)
        # 移除主题字体属性，否则 Word 会优先使用模板主题字体而忽略显式字体设置
        for attr in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
            rfonts.attrib.pop(qn('w:' + attr), None)
        rfonts.set(qn('w:ascii'), font_config['west'])
        rfonts.set(qn('w:hAnsi'), font_config['west'])
        rfonts.set(qn('w:eastAsia'), font_config['east'])
        rfonts.set(qn('w:cs'), font_config['west'])

    def _apply_run_font(self, run, font_config: dict, size_pt: float | None = None):
        run.font.name = font_config['west']
        if size_pt is not None:
            run.font.size = Pt(size_pt)
        rpr = run._element.get_or_add_rPr()
        self._write_rfonts(rpr, font_config)

    def _get_or_create_style(self, name: str, style_type=WD_STYLE_TYPE.PARAGRAPH):
        if name not in self.doc.styles:
            return self.doc.styles.add_style(name, style_type)
        return self.doc.styles[name]

    @staticmethod
    def _shade_cell(cell, color: str):
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in tc_pr.findall(qn('w:shd')):
            tc_pr.remove(existing)
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), color)
        tc_pr.append(shd)

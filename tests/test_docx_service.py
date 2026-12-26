import base64
import io
import unittest

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

from services.docx_service import (
    DocxGenerator,
    _chinese_numeral,
    format_ordered_marker,
    normalize_config,
    ordered_level_format,
)

PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nH0AAAAASUVORK5CYII='
)


def build_doc(md: str, config: dict | None = None) -> Document:
    stream = io.BytesIO()
    DocxGenerator(md, config).generate().save(stream)
    stream.seek(0)
    return Document(stream)


def get_numbering(doc, paragraph):
    """解析段落的原生 Word 编号信息（numPr -> num -> abstractNum -> lvl）。"""
    p_pr = paragraph._p.pPr
    if p_pr is None or p_pr.numPr is None:
        return None
    num_pr = p_pr.numPr
    ilvl_el = num_pr.find(qn('w:ilvl'))
    num_id_el = num_pr.find(qn('w:numId'))
    if ilvl_el is None or num_id_el is None:
        return None
    ilvl = int(ilvl_el.get(qn('w:val')))
    num_id = int(num_id_el.get(qn('w:val')))
    numbering = doc.part.numbering_part.element

    num_el = None
    for candidate in numbering.findall(qn('w:num')):
        if int(candidate.get(qn('w:numId'))) == num_id:
            num_el = candidate
            break
    if num_el is None:
        return None
    abs_id = int(num_el.find(qn('w:abstractNumId')).get(qn('w:val')))
    abs_el = None
    for candidate in numbering.findall(qn('w:abstractNum')):
        if int(candidate.get(qn('w:abstractNumId'))) == abs_id:
            abs_el = candidate
            break
    if abs_el is None:
        return None
    lvl = None
    for candidate in abs_el.findall(qn('w:lvl')):
        if int(candidate.get(qn('w:ilvl'))) == ilvl:
            lvl = candidate
            break
    if lvl is None:
        return None
    num_fmt = lvl.find(qn('w:numFmt'))
    lvl_text = lvl.find(qn('w:lvlText'))
    suff = lvl.find(qn('w:suff'))
    ind = lvl.find(qn('w:pPr')).find(qn('w:ind')) if lvl.find(qn('w:pPr')) is not None else None
    override = num_el.find(qn('w:lvlOverride'))
    start_override = None
    if override is not None:
        so = override.find(qn('w:startOverride'))
        if so is not None:
            start_override = int(so.get(qn('w:val')))
    return {
        'ilvl': ilvl,
        'num_id': num_id,
        'abs_id': abs_id,
        'num_el': num_el,
        'abs_el': abs_el,
        'lvl': lvl,
        'numFmt': num_fmt.get(qn('w:val')) if num_fmt is not None else None,
        'lvlText': lvl_text.get(qn('w:val')) if lvl_text is not None else None,
        'suff': suff.get(qn('w:val')) if suff is not None else None,
        'ind': ind,
        'start_override': start_override,
    }


def find_para(doc, text):
    return [p for p in doc.paragraphs if p.text.strip() == text][0]


class DocxServiceTests(unittest.TestCase):
    def test_headings_and_centered_keywords(self):
        md = '# 一级标题\n\n## 二级\n\n### 三级\n\n#### 四级\n\n##### 五级\n\n###### 六级\n\n参考文献\n'
        doc = build_doc(md)
        paragraphs = [p for p in doc.paragraphs if p.text.strip()]
        styles = [p.style.name for p in paragraphs[:6]]
        self.assertEqual(styles, [f'Heading {i}' for i in range(1, 7)])
        self.assertEqual(doc.styles['Heading 1'].paragraph_format.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertTrue(doc.styles['Heading 4'].font.bold)
        ref = [p for p in paragraphs if p.text.strip() == '参考文献'][0]
        self.assertEqual(ref.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        for p in paragraphs[:6]:
            self.assertIsNone(get_numbering(doc, p))

    def test_inline_styles_links_and_breaks(self):
        md = (
            '**粗体** *斜体* ~~删除~~ `行内代码` [链接](https://example.com) '
            '[危险](javascript:alert(1))\n'
            '第一行软换行\n'
            '第二行硬换行  \n'
            '第三行\n'
        )
        doc = build_doc(md, {'font_size': 12, 'code_font': 'cons'})
        p = [p for p in doc.paragraphs if '粗体' in p.text][0]

        runs = {r.text.strip(): r for r in p.runs if r.text.strip()}
        self.assertTrue(runs['粗体'].bold)
        self.assertTrue(runs['斜体'].italic)
        self.assertTrue(runs['删除'].font.strike)
        self.assertIn('Consolas', runs['行内代码'].font.name or 'Consolas')
        self.assertIn('w:shd', runs['行内代码']._element.xml)
        self.assertIn(' 第一行软换行 第二行硬换行', p.text)
        self.assertIn('<w:br/>', p._p.xml)
        self.assertIn('w:hyperlink', p._p.xml)
        self.assertIn('javascript:alert(1)', p.text)

        hyperlink_targets = [
            rel.target_ref for rel in doc.part.rels.values()
            if rel.reltype.endswith('/hyperlink')
        ]
        self.assertIn('https://example.com', hyperlink_targets)
        self.assertNotIn('javascript:alert(1)', hyperlink_targets)

    def test_images_data_uri_and_placeholders(self):
        data_uri = 'data:image/png;base64,' + base64.b64encode(PNG_1X1).decode()
        md = (
            f'![ok]({data_uri})\n\n'
            '![坏图](http://127.0.0.1/secret.png)\n\n'
            '![本地](relative/path.png)\n'
        )
        doc = build_doc(md)
        self.assertEqual(len(doc.inline_shapes), 1)
        texts = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn('[图片: 坏图]', texts)
        self.assertIn('[图片: 本地]', texts)

    def test_quotes_hr_lists_and_task_lists(self):
        md = (
            '> 引用第一段\n'
            '>\n'
            '> 引用第二段\n\n'
            '---\n\n'
            '- 项1\n'
            '  - 子项A\n'
            '  - 子项B\n'
            '- 项2\n\n'
            '3. 有序3\n'
            '4. 有序4\n\n'
            '- [ ] 待办\n'
            '- [x] 完成\n\n'
            '- 多段首\n\n  多段续\n'
        )
        doc = build_doc(md)
        paragraphs = doc.paragraphs

        quotes = [p for p in paragraphs if p.text.startswith('引用')]
        self.assertEqual(len(quotes), 2)
        self.assertTrue(all(p.style.name == 'QuoteText' for p in quotes))
        self.assertIn('w:pBdr', quotes[0]._p.xml)
        self.assertGreater(quotes[0].paragraph_format.left_indent.inches, 0)

        hr = [p for p in paragraphs if p.text == '' and 'w:bottom' in p._p.xml]
        self.assertTrue(hr)

        bullet = find_para(doc, '项1')
        binfo = get_numbering(doc, bullet)
        self.assertIsNotNone(binfo)
        self.assertEqual(binfo['numFmt'], 'bullet')
        self.assertEqual(binfo['lvlText'], '•')
        self.assertEqual(binfo['suff'], 'space')
        self.assertEqual(binfo['ilvl'], 0)
        self.assertIsNotNone(binfo['ind'])

        nested = find_para(doc, '子项A')
        ninfo = get_numbering(doc, nested)
        self.assertEqual(ninfo['numFmt'], 'bullet')
        self.assertEqual(ninfo['lvlText'], '◦')
        self.assertEqual(ninfo['ilvl'], 1)

        ordered3 = find_para(doc, '有序3')
        oinfo = get_numbering(doc, ordered3)
        self.assertIsNotNone(oinfo)
        self.assertEqual(oinfo['numFmt'], 'decimal')
        self.assertEqual(oinfo['lvlText'], '%1.')
        self.assertEqual(oinfo['suff'], 'space')
        self.assertEqual(oinfo['start_override'], 3)
        ordered4 = find_para(doc, '有序4')
        self.assertEqual(get_numbering(doc, ordered4)['num_id'], oinfo['num_id'])

        self.assertTrue(any(p.text.startswith('☐\t待办') for p in paragraphs))
        self.assertTrue(any(p.text.startswith('☑\t完成') for p in paragraphs))
        self.assertFalse(any('[ ]' in p.text or '[x]' in p.text for p in paragraphs))

        first = find_para(doc, '多段首')
        cont = find_para(doc, '多段续')
        self.assertIsNotNone(get_numbering(doc, first))
        self.assertIsNone(get_numbering(doc, cont))
        self.assertAlmostEqual(
            cont.paragraph_format.left_indent.inches,
            first.paragraph_format.left_indent.inches,
            places=3,
        )
        self.assertEqual(cont.paragraph_format.first_line_indent, Pt(0))

    def test_heading_has_no_numbering_and_auto_list_markers(self):
        md = (
            '# 一级标题\n\n'
            '- 并列句子 A\n'
            '- 并列句子 B\n'
            '  - 子项 C\n\n'
            '1. 编号项\n'
        )
        doc = build_doc(md)
        heading = find_para(doc, '一级标题')
        self.assertIsNone(get_numbering(doc, heading))
        self.assertNotIn('numPr', heading._p.xml)

        bullet = find_para(doc, '并列句子 A')
        binfo = get_numbering(doc, bullet)
        self.assertEqual(bullet.text, '并列句子 A')
        self.assertEqual(binfo['numFmt'], 'bullet')
        self.assertEqual(binfo['lvlText'], '•')
        self.assertEqual(binfo['suff'], 'space')
        self.assertIsNotNone(binfo['lvl'].find(qn('w:rPr')))
        self.assertEqual(
            binfo['lvl'].find(qn('w:rPr')).find(qn('w:color')).get(qn('w:val')),
            '595959',
        )
        nested = find_para(doc, '子项 C')
        self.assertEqual(get_numbering(doc, nested)['lvlText'], '◦')
        ordered = find_para(doc, '编号项')
        oinfo = get_numbering(doc, ordered)
        self.assertEqual(oinfo['numFmt'], 'decimal')
        self.assertEqual(oinfo['lvlText'], '%1.')

        # 旧 show_bullets=0 迁移为全局不显示标记
        self.assertEqual(normalize_config({'show_bullets': '0'})['list_marker'], 'none')
        doc_off = build_doc(md, {'list_marker': 'none'})
        for text in ('并列句子 A', '并列句子 B', '子项 C', '编号项'):
            p = find_para(doc_off, text)
            self.assertIsNone(get_numbering(doc_off, p))
            self.assertEqual(p.text, text)

    def test_list_marker_global_override(self):
        # 选无序圆点：有序源也变成圆点
        doc_bullet = build_doc('1. 有序项\n2. 有序项2', {'list_marker': 'hollow'})
        info = get_numbering(doc_bullet, find_para(doc_bullet, '有序项'))
        self.assertEqual(info['numFmt'], 'bullet')
        self.assertEqual(info['lvlText'], '◦')

        # 选有序编号：无序源也变成编号
        doc_ordered = build_doc('- 无序项\n- 无序项2', {'list_marker': 'circled'})
        info2 = get_numbering(doc_ordered, find_para(doc_ordered, '无序项'))
        self.assertEqual(info2['numFmt'], 'decimalEnclosedCircle')
        self.assertEqual(info2['lvlText'], '%1')

        # 选不显示：所有列表都不带标记
        doc_none = build_doc('1. 有序项\n\n- 无序项', {'list_marker': 'none'})
        self.assertIsNone(get_numbering(doc_none, find_para(doc_none, '有序项')))
        self.assertIsNone(get_numbering(doc_none, find_para(doc_none, '无序项')))

    def test_heading_strips_leading_and_trailing_bullet_characters(self):
        doc = build_doc('# • 标题一 •\n\n## ● 标题二\n\n### - 标题三\n\n#### 正常标题')
        texts = [p.text for p in doc.paragraphs if p.text.strip()]
        self.assertEqual(texts, ['标题一', '标题二', '标题三', '正常标题'])
        bullet_doc = build_doc('- 并列项')
        bp = find_para(bullet_doc, '并列项')
        expected_hang = 0.4 * 12 / 72 + 0.05
        self.assertAlmostEqual(
            bp.paragraph_format.left_indent.inches,
            0.06 + expected_hang,
            places=3,
        )
        self.assertAlmostEqual(
            bp.paragraph_format.first_line_indent.inches,
            -expected_hang,
            places=3,
        )

    def test_ordered_number_styles_native_definitions(self):
        md = '1. 第一项\n2. 第二项'
        expected = {
            'decimal': ('decimal', '%1.'),
            'decimal_paren': ('decimal', '%1)'),
            'paren_decimal': ('decimal', '（%1）'),
            'chinese_dun': ('chineseCounting', '%1、'),
            'chinese_paren': ('chineseCounting', '（%1）'),
            'circled': ('decimalEnclosedCircle', '%1'),
        }
        for style, (num_fmt, lvl_text) in expected.items():
            doc = build_doc(md, {'list_marker': style})
            para = find_para(doc, '第一项')
            info = get_numbering(doc, para)
            self.assertIsNotNone(info, style)
            self.assertEqual(info['numFmt'], num_fmt, style)
            self.assertEqual(info['lvlText'], lvl_text, style)
            self.assertEqual(info['suff'], 'space', style)
            self.assertLess(para.paragraph_format.first_line_indent.inches, 0)

    def test_chinese_hierarchy_levels(self):
        md = (
            '1. 一级\n'
            '   1. 二级\n'
            '      1. 三级\n'
            '         1. 四级\n'
            '            1. 五级\n'
        )
        doc = build_doc(md, {'list_marker': 'chinese_hierarchy'})
        expected = [
            ('一级', 0, 'chineseCounting', '%1、'),
            ('二级', 1, 'chineseCounting', '（%2）'),
            ('三级', 2, 'decimal', '%3.'),
            ('四级', 3, 'decimal', '（%4）'),
            ('五级', 4, 'decimalEnclosedCircle', '%5'),
        ]
        for text, ilvl, num_fmt, lvl_text in expected:
            info = get_numbering(doc, find_para(doc, text))
            self.assertIsNotNone(info, text)
            self.assertEqual(info['ilvl'], ilvl, text)
            self.assertEqual(info['numFmt'], num_fmt, text)
            self.assertEqual(info['lvlText'], lvl_text, text)
            self.assertEqual(info['suff'], 'space', text)

        self.assertEqual(ordered_level_format('chinese_hierarchy', 0), ('chineseCounting', '%1、'))
        self.assertEqual(ordered_level_format('chinese_hierarchy', 4), ('decimalEnclosedCircle', '%5'))

    def test_heading_scope_and_nested_numbering(self):
        md = (
            '# 第一章\n\n'
            '1. 甲\n'
            '2. 乙\n\n'
            '中间段落\n\n'
            '1. 丙\n\n'
            '## 第一节\n\n'
            '1. 丁\n'
            '2. 戊\n'
            '   1. 子一\n'
            '   2. 子二\n'
            '3. 己\n\n'
            '# 第二章\n\n'
            '1. 庚\n'
        )
        doc = build_doc(md)
        a = get_numbering(doc, find_para(doc, '甲'))
        b = get_numbering(doc, find_para(doc, '乙'))
        c = get_numbering(doc, find_para(doc, '丙'))
        d = get_numbering(doc, find_para(doc, '丁'))
        e = get_numbering(doc, find_para(doc, '戊'))
        child = get_numbering(doc, find_para(doc, '子一'))
        f = get_numbering(doc, find_para(doc, '己'))
        g = get_numbering(doc, find_para(doc, '庚'))

        # 同一标题下多个有序列表块共享 numId（连续编号）
        self.assertEqual(a['num_id'], b['num_id'])
        self.assertEqual(a['num_id'], c['num_id'])
        self.assertEqual(d['num_id'], f['num_id'])
        # 新标题开启新分组
        self.assertNotEqual(a['num_id'], d['num_id'])
        self.assertEqual(d['num_id'], e['num_id'])
        self.assertNotEqual(a['num_id'], g['num_id'])
        # 嵌套列表复用同一 numId，ilvl 递增，由 Word/WPS 负责标准重置
        self.assertEqual(child['num_id'], d['num_id'])
        self.assertEqual(child['ilvl'], 1)
        self.assertEqual(child['lvlText'], '%2.')
        self.assertIsNone(child['start_override'])

    def test_nested_ordered_under_unordered_parent_restarts(self):
        md = (
            '- 父项一\n'
            '  1. 子项 A\n'
            '  2. 子项 B\n'
            '- 父项二\n'
            '  1. 子项 C\n'
        )
        doc = build_doc(md)
        a = get_numbering(doc, find_para(doc, '子项 A'))
        b = get_numbering(doc, find_para(doc, '子项 B'))
        c = get_numbering(doc, find_para(doc, '子项 C'))
        self.assertEqual(a['numFmt'], 'decimal')
        self.assertEqual(a['ilvl'], 1)
        self.assertEqual(a['lvlText'], '%2.')
        self.assertEqual(a['num_id'], b['num_id'])
        # 不同无序父项下的有序子列表使用不同编号实例，WPS/Word 会各自从 1 开始
        self.assertNotEqual(a['num_id'], c['num_id'])

    def test_chinese_numerals_and_legacy_config_migration(self):
        self.assertEqual(_chinese_numeral(1), '一')
        self.assertEqual(_chinese_numeral(10), '十')
        self.assertEqual(_chinese_numeral(11), '十一')
        self.assertEqual(_chinese_numeral(20), '二十')
        self.assertEqual(_chinese_numeral(21), '二十一')
        self.assertEqual(_chinese_numeral(101), '一百零一')
        self.assertEqual(_chinese_numeral(110), '一百一十')
        self.assertEqual(format_ordered_marker(1, 'chinese_hierarchy', 0), '一、')
        self.assertEqual(format_ordered_marker(1, 'chinese_hierarchy', 1), '（一）')
        self.assertEqual(format_ordered_marker(1, 'chinese_hierarchy', 2), '1.')
        self.assertEqual(format_ordered_marker(1, 'chinese_hierarchy', 3), '（1）')
        self.assertEqual(format_ordered_marker(1, 'chinese_hierarchy', 4), '①')
        self.assertEqual(format_ordered_marker(21, 'circled'), '（21）')

        self.assertEqual(normalize_config({'list_marker': 'circled'})['list_marker'], 'circled')
        self.assertEqual(normalize_config({'list_marker': 'bad'})['list_marker'], 'auto')
        self.assertEqual(normalize_config({'ordered_style': 'circled'})['list_marker'], 'circled')
        self.assertEqual(normalize_config({'ordered_style': 'decimal'})['list_marker'], 'auto')
        self.assertEqual(normalize_config({'show_bullets': '1', 'ordered_style': 'decimal'})['list_marker'], 'auto')
        self.assertEqual(normalize_config({'show_bullets': '0'})['list_marker'], 'none')
        self.assertEqual(normalize_config({'bold_list_as_heading': '1', 'list_marker': 'auto'})['list_marker'], 'auto')
        self.assertNotIn('bold_list_as_heading', normalize_config({}))
        self.assertNotIn('show_bullets', normalize_config({}))
        self.assertNotIn('ordered_style', normalize_config({}))

    def test_bold_bullet_removed_feature(self):
        md = '- **一、项目背景**\n- 并列句子\n'
        doc = build_doc(md)
        heading_like = find_para(doc, '一、项目背景')
        self.assertEqual(heading_like.style.name, 'ListParagraphVisual')
        info = get_numbering(doc, heading_like)
        self.assertIsNotNone(info)
        self.assertEqual(info['numFmt'], 'bullet')
        self.assertEqual(info['lvlText'], '•')
        self.assertNotIn('ListHeadingVisual', doc.styles)

    def test_table_and_code_block(self):
        md = (
            '| 项目 | 数量 | 说明 |\n'
            '|:---|:---:|---:|\n'
            '| 苹果 | 3 | 红色 |\n'
            '| 香蕉 | 5 | 黄色 |\n\n'
            '```python\n'
            'print("hello")\n'
            'print(2)\n'
            '```\n'
        )
        doc = build_doc(md)
        self.assertEqual(len(doc.tables), 2)

        table = doc.tables[0]
        self.assertEqual((len(table.rows), len(table.columns)), (3, 3))
        header_cell = table.cell(0, 0)
        self.assertTrue(any(r.bold for r in header_cell.paragraphs[0].runs))
        self.assertIn('E7E6E6', header_cell._tc.xml)
        self.assertIn('w:tblHeader', table.rows[0]._tr.xml)
        self.assertEqual(table.cell(1, 0).paragraphs[0].alignment, WD_ALIGN_PARAGRAPH.LEFT)
        self.assertEqual(table.cell(1, 1).paragraphs[0].alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertEqual(table.cell(1, 2).paragraphs[0].alignment, WD_ALIGN_PARAGRAPH.RIGHT)

        code_table = doc.tables[1]
        self.assertEqual(code_table.cell(0, 0).text, 'python')
        self.assertEqual(code_table.cell(1, 0).text, 'print("hello")\nprint(2)')
        self.assertEqual(code_table.cell(1, 0).paragraphs[0].style.name, 'CodeBlockText')

    def test_heading_font_setting_removes_theme_overrides(self):
        doc = build_doc('# 大标题\n\n## 二级标题\n\n正文', {
            'heading_font': 'yahei',
            'body_font': 'kai',
        })
        for name in ('Heading 1', 'Heading 2'):
            style = doc.styles[name]
            rfonts = style.element.rPr.rFonts
            attrs = {key.split('}')[-1]: value for key, value in rfonts.attrib.items()}
            self.assertEqual(attrs.get('ascii'), 'Microsoft YaHei')
            self.assertEqual(attrs.get('eastAsia'), '微软雅黑')
            self.assertNotIn('asciiTheme', attrs)
            self.assertNotIn('hAnsiTheme', attrs)
            self.assertNotIn('eastAsiaTheme', attrs)
            self.assertNotIn('cstheme', attrs)
            color = style.element.rPr.find(qn('w:color'))
            self.assertIsNotNone(color)
            self.assertEqual(color.get(qn('w:val')), '000000')
            self.assertIsNone(color.get(qn('w:themeColor')))

        body_style = doc.styles['Normal']
        body_attrs = {key.split('}')[-1]: value for key, value in body_style.element.rPr.rFonts.attrib.items()}
        self.assertEqual(body_attrs.get('eastAsia'), '楷体')

    def test_config_validation_and_orientation(self):
        cfg = normalize_config({
            'font_size': 'abc',
            'page_margin_top': '-5',
            'line_spacing': '99',
            'alignment': 'BAD',
            'body_font': 'nope',
            'orientation': 'LANDSCAPE',
            'page_number': '0',
            'list_marker': 'circled',
        })
        self.assertEqual(cfg['font_size'], 12)
        self.assertEqual(cfg['page_margin_top'], 0.2)
        self.assertEqual(cfg['line_spacing'], 3.0)
        self.assertEqual(cfg['alignment'], 'JUSTIFY')
        self.assertEqual(cfg['body_font'], 'song')
        self.assertEqual(cfg['orientation'], 'LANDSCAPE')
        self.assertFalse(cfg['page_number'])
        self.assertEqual(cfg['list_marker'], 'circled')

        doc = build_doc('# 标题\n\n正文', cfg)
        section = doc.sections[0]
        self.assertEqual(section.orientation, WD_ORIENT.LANDSCAPE)
        self.assertGreater(section.page_width, section.page_height)
        self.assertEqual(doc.styles['Normal'].font.size, Pt(12))
        self.assertEqual(doc.styles['Normal'].font.name, 'Times New Roman')

    def test_page_number_footer_and_metadata(self):
        doc = build_doc('# 我的论文\n\n正文内容')
        self.assertEqual(doc.core_properties.title, '我的论文')
        footer_xml = doc.sections[0].footer.paragraphs[0]._p.xml
        self.assertIn('PAGE', footer_xml)
        self.assertIn('第', doc.sections[0].footer.paragraphs[0].text)
        self.assertIn('页', doc.sections[0].footer.paragraphs[0].text)

        no_num = build_doc('# 标题\n\n正文', {'page_number': '0'})
        self.assertNotIn('PAGE', no_num.sections[0].footer.paragraphs[0]._p.xml)

    def test_raw_html_and_empty_markdown(self):
        doc = build_doc('<div>hello</div>')
        self.assertIn('<div>hello</div>', '\n'.join(p.text for p in doc.paragraphs))

        empty = build_doc('')
        self.assertIsNotNone(empty)


if __name__ == '__main__':
    unittest.main()

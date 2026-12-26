import base64
import io
import unittest

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from docx.oxml.ns import qn

from services.docx_service import (
    DocxGenerator,
    _chinese_numeral,
    format_ordered_marker,
    normalize_config,
)

PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nH0AAAAASUVORK5CYII='
)


def build_doc(md: str, config: dict | None = None) -> Document:
    stream = io.BytesIO()
    DocxGenerator(md, config).generate().save(stream)
    stream.seek(0)
    return Document(stream)


class DocxServiceTests(unittest.TestCase):
    def test_headings_and_centered_keywords(self):
        md = '# 一级标题\n\n## 二级\n\n### 三级\n\n#### 四级\n\n##### 五级\n\n###### 六级\n\n参考文献\n'
        doc = build_doc(md)
        paragraphs = [p for p in doc.paragraphs if p.text.strip()]
        styles = [p.style.name for p in paragraphs[:6]]
        self.assertEqual(styles, [f'Heading {i}' for i in range(1, 7)])
        self.assertEqual(doc.styles['Heading 1'].paragraph_format.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertTrue(doc.styles['Heading 4'].font.bold)
        # 参考文献段落居中
        ref = [p for p in paragraphs if p.text.strip() == '参考文献'][0]
        self.assertEqual(ref.alignment, WD_ALIGN_PARAGRAPH.CENTER)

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
        self.assertIn('javascript:alert(1)', p.text)  # 危险链接退化为纯文本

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

        texts = [p.text for p in paragraphs if p.text.strip()]
        self.assertTrue(any(t.startswith('•\t项1') for t in texts))
        self.assertTrue(any(t.startswith('◦\t子项A') for t in texts))
        self.assertTrue(any(t.startswith('3.\t有序3') for t in texts))
        self.assertTrue(any(t.startswith('4.\t有序4') for t in texts))
        self.assertTrue(any(t.startswith('☐\t待办') for t in texts))
        self.assertTrue(any(t.startswith('☑\t完成') for t in texts))
        self.assertFalse(any('[ ]' in t or '[x]' in t for t in texts))
        self.assertIn('多段续', '\n'.join(texts))
        cont = [p for p in paragraphs if p.text == '多段续'][0]
        self.assertAlmostEqual(cont.paragraph_format.left_indent.inches, 0.06 + 0.4 * 12 / 72 + 0.06, places=3)
        self.assertEqual(cont.paragraph_format.first_line_indent, Pt(0))

    def test_heading_has_no_bullet_and_show_bullets_toggle(self):
        md = (
            '# 一级标题\n\n'
            '## 二级标题\n\n'
            '- 并列句子 A\n'
            '- 并列句子 B\n'
            '  - 子项 C\n\n'
            '1. 编号项\n'
        )
        # 默认：标题无符号，列表使用更轻的圆点
        doc = build_doc(md)
        heading = [p for p in doc.paragraphs if p.text == '一级标题'][0]
        self.assertFalse(heading.text.startswith(('•', '●', '◦', '▪')))
        self.assertNotIn('numPr', heading._p.xml)
        list_items = [p for p in doc.paragraphs if '并列句子' in p.text]
        self.assertEqual(list_items[0].text, '•\t并列句子 A')
        marker_run = list_items[0].runs[0]
        self.assertEqual(marker_run.font.color.rgb, RGBColor(0x59, 0x59, 0x59))
        self.assertEqual(marker_run.font.name, 'Arial')
        nested = [p for p in doc.paragraphs if '子项 C' in p.text][0]
        self.assertEqual(nested.text, '◦\t子项 C')

        # 关闭圆点：无序列表项不再输出符号，仍保留层级缩进；有序编号保留
        doc_off = build_doc(md, {'show_bullets': '0'})
        texts = [p.text for p in doc_off.paragraphs if p.text.strip()]
        self.assertIn('并列句子 A', texts)
        self.assertIn('并列句子 B', texts)
        self.assertIn('子项 C', texts)
        self.assertIn('1.\t编号项', texts)
        self.assertFalse(any(t.startswith(('•', '●', '◦', '▪')) for t in texts))
        bullet_para = [p for p in doc_off.paragraphs if p.text == '并列句子 A'][0]
        self.assertAlmostEqual(bullet_para.paragraph_format.left_indent.inches, 0.06 + 0.4 * 12 / 72 + 0.06, places=3)
        self.assertEqual(bullet_para.paragraph_format.first_line_indent, Pt(0))
        self.assertEqual(normalize_config({'show_bullets': '0'})['show_bullets'], False)

    def test_heading_strips_leading_and_trailing_bullet_characters(self):
        doc = build_doc('# • 标题一 •\n\n## ● 标题二\n\n### - 标题三\n\n#### 正常标题')
        texts = [p.text for p in doc.paragraphs if p.text.strip()]
        self.assertEqual(texts, ['标题一', '标题二', '标题三', '正常标题'])
        # 悬空间距按标记宽度动态计算
        bullet_doc = build_doc('- 并列项')
        bp = [p for p in bullet_doc.paragraphs if '并列项' in p.text][0]
        expected_hang = 0.4 * 12 / 72 + 0.06
        self.assertAlmostEqual(bp.paragraph_format.left_indent.inches, 0.06 + expected_hang, places=3)
        self.assertAlmostEqual(bp.paragraph_format.first_line_indent.inches, -expected_hang, places=3)

    def test_ordered_number_styles(self):
        md = '1. 第一项\n2. 第二项'
        expected = {
            'decimal': ('1.', '2.'),
            'decimal_paren': ('1)', '2)'),
            'paren_decimal': ('（1）', '（2）'),
            'chinese_dun': ('一、', '二、'),
            'chinese_paren': ('（一）', '（二）'),
            'chinese_hierarchy': ('一、', '二、'),
            'circled': ('①', '②'),
        }
        for style, prefixes in expected.items():
            doc = build_doc(md, {'ordered_style': style})
            texts = [p.text for p in doc.paragraphs if p.text.strip()]
            self.assertEqual(texts, [f'{prefixes[0]}\t第一项', f'{prefixes[1]}\t第二项'], style)
            para = [p for p in doc.paragraphs if '第一项' in p.text][0]
            self.assertLess(para.paragraph_format.first_line_indent.inches, 0)
            self.assertGreater(para.paragraph_format.left_indent.inches, 0.15)

    def test_chinese_numerals_and_hierarchy(self):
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
        self.assertEqual(normalize_config({'ordered_style': 'circled'})['ordered_style'], 'circled')
        self.assertEqual(normalize_config({'ordered_style': 'bad'})['ordered_style'], 'decimal')

    def test_bold_bullet_item_becomes_unbulleted_subheading(self):
        md = '- **一、项目背景**\n- 并列句子\n  - **（一）子项标题**\n'
        doc = build_doc(md)
        by_text = {p.text: p for p in doc.paragraphs if p.text.strip()}
        heading = by_text['一、项目背景']
        self.assertEqual(heading.style.name, 'ListHeadingVisual')
        self.assertFalse(heading.text.startswith('•'))
        self.assertAlmostEqual(heading.paragraph_format.left_indent.inches, 0.06, places=2)
        self.assertIn('•\t并列句子', by_text)
        self.assertIn('（一）子项标题', by_text)
        self.assertFalse(by_text['（一）子项标题'].text.startswith(('•', '◦')))

        doc_off = build_doc(md, {'bold_list_as_heading': '0'})
        texts = [p.text for p in doc_off.paragraphs if p.text.strip()]
        self.assertIn('•\t一、项目背景', texts)
        self.assertIn('◦\t（一）子项标题', texts)
        self.assertEqual(normalize_config({'bold_list_as_heading': '0'})['bold_list_as_heading'], False)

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
        })
        self.assertEqual(cfg['font_size'], 12)
        self.assertEqual(cfg['page_margin_top'], 0.2)
        self.assertEqual(cfg['line_spacing'], 3.0)
        self.assertEqual(cfg['alignment'], 'JUSTIFY')
        self.assertEqual(cfg['body_font'], 'song')
        self.assertEqual(cfg['orientation'], 'LANDSCAPE')
        self.assertFalse(cfg['page_number'])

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

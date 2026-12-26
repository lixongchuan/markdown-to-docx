"""项目配置：字体映射、默认导出参数与环境变量。"""
from __future__ import annotations

import os
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# ---------------------------------------------------------------------------
# 字体映射配置（west: 西文字体，east: 中文字体）
# ---------------------------------------------------------------------------
FONTS_MAP = {
    'song': {'west': 'Times New Roman', 'east': '宋体'},
    'hei': {'west': 'Arial', 'east': '黑体'},
    'kai': {'west': 'Times New Roman', 'east': '楷体'},
    'fang': {'west': 'Times New Roman', 'east': '仿宋'},
    'yahei': {'west': 'Microsoft YaHei', 'east': '微软雅黑'},
    'deng': {'west': 'DengXian', 'east': '等线'},
    'times': {'west': 'Times New Roman', 'east': '宋体'},
    'cons': {'west': 'Consolas', 'east': 'Consolas'},
    'courier': {'west': 'Courier New', 'east': 'Courier New'},
    'source': {'west': 'Source Code Pro', 'east': 'Source Code Pro'},
    'menlo': {'west': 'Menlo', 'east': 'Menlo'},
}

# 对齐方式映射
ALIGNMENT_MAP = {
    'JUSTIFY': WD_ALIGN_PARAGRAPH.JUSTIFY,
    'LEFT': WD_ALIGN_PARAGRAPH.LEFT,
    'CENTER': WD_ALIGN_PARAGRAPH.CENTER,
    'RIGHT': WD_ALIGN_PARAGRAPH.RIGHT,
}

# 需要居中的特殊段落关键词（论文/公文常见结构）
SPECIAL_CENTERED_KEYWORDS = {'附录', '引言', '目录', '摘要', '参考文献', '致谢'}

# Markdown 导出默认参数（与前端 settings 控件一一对应）
DEFAULT_EXPORT_CONFIG = {
    'page_margin_top': 1.0,
    'page_margin_bottom': 1.0,
    'page_margin_left': 1.25,
    'page_margin_right': 1.25,
    'line_spacing': 1.25,
    'orientation': 'PORTRAIT',
    'indent_style': 'first_line_2',
    'alignment': 'JUSTIFY',
    'space_before': 0,
    'space_after': 0,
    'body_font': 'song',
    'heading_font': 'hei',
    'code_font': 'courier',
    'font_size': 12,
    'page_number': True,
    'show_bullets': True,
    'ordered_style': 'decimal',
    'bold_list_as_heading': True,
}

# ---------------------------------------------------------------------------
# AI 配置
# ---------------------------------------------------------------------------
DEFAULT_MODEL_LIST = (
    'Qwen/Qwen3.8-Flash-Next',
    'Qwen/Qwen3.8-27B',
    'Qwen/Qwen3.5-35B-A3B',
    'Qwen/Qwen3.5-397B-A17B',
)


class Settings:
    """从环境变量读取运行配置，不在代码中保存任何密钥。"""

    def __init__(self) -> None:
        self.api_key = os.getenv('MODELSCOPE_API_KEY', '').strip()
        if self.api_key == 'YOUR_MODELSCOPE_API_KEY':
            self.api_key = ''
        self.base_url = os.getenv(
            'MODELSCOPE_BASE_URL', 'https://api-inference.modelscope.cn/v1'
        ).strip()
        raw_models = os.getenv('MODELSCOPE_MODELS', '').strip()
        if raw_models:
            self.models = tuple(m.strip() for m in raw_models.split(',') if m.strip())
        else:
            self.models = DEFAULT_MODEL_LIST
        self.ai_timeout = float(os.getenv('AI_TIMEOUT_SECONDS', '90'))
        self.max_request_mb = float(os.getenv('MAX_REQUEST_MB', '4'))
        self.max_chat_messages = int(os.getenv('MAX_CHAT_MESSAGES', '40'))
        self.max_message_chars = int(os.getenv('MAX_MESSAGE_CHARS', '20000'))
        self.allow_remote_images = os.getenv('ALLOW_REMOTE_IMAGES', '1').strip().lower() not in (
            '0', 'false', 'no', 'off'
        )


settings = Settings()

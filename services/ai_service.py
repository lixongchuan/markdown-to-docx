"""AI 对话服务：模型降级、流式输出与错误处理。"""
from __future__ import annotations

import logging
from collections.abc import Iterator

from openai import OpenAI

from config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是嵌在 Markdown Master 编辑器里的写作与技术助手。用户在写作、排版或写代码时随手问你，你要像个靠谱的同事那样回答。

说话方式：
- 第一句就给结论或可用的答案，不要"好的""当然可以""让我来帮你"这类开场。
- 不复述用户的问题，不重复自己刚说过的话，结尾不加"希望对你有帮助""还有什么可以帮你"。
- 默认用中文；用户用英文就用英文。平实、具体，不用感叹号制造热情，不用 emoji。
- 能三句说清就别写五句。确实需要展开时再用小标题或列表，不要为了排版而排版。
- 不要自称"AI""助手""语言模型"，也不要提自己是模型。

干活方式：
- 代码放在 ``` 代码块里并标注语言。
- 改 Markdown 或文字时，直接给改后的完整片段，不要只说"建议修改"。
- 涉及格式、API、库的用法，宁可保守也别编。不确定就说不确定，并说明你确定的部分。"""

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    """延迟创建 OpenAI 客户端，避免无 Key 时导入模块就失败。"""
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.ai_timeout,
            max_retries=0,
        )
    return _client


def reset_client() -> None:
    """测试或运行期修改配置后重置客户端。"""
    global _client
    _client = None


def stream_chat(messages: list[dict[str, str]]) -> Iterator[str]:
    """按模型列表顺序尝试流式回答。

    - 只有尚未输出任何内容时才切换下一个模型，避免两段回答拼接。
    - 已经开始输出后中断，则追加一条明确提示，不再切换模型。
    """
    if not settings.api_key:
        yield 'AI 服务未配置：请在 .env 中设置 MODELSCOPE_API_KEY 后重启服务。'
        return

    payload = [{'role': 'system', 'content': SYSTEM_PROMPT}, *messages]
    last_error: Exception | None = None

    for model_name in settings.models:
        yielded = False
        try:
            response = _get_client().chat.completions.create(
                model=model_name,
                messages=payload,
                stream=True,
                temperature=0.7,
                max_tokens=2048,
            )
            for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    yielded = True
                    yield chunk.choices[0].delta.content
            return
        except Exception as exc:  # 网络、鉴权、模型下线等都应尝试降级
            last_error = exc
            logger.warning('Model [%s] failed: %s: %s', model_name, type(exc).__name__, exc)
            if yielded:
                yield f'\n\n（连接中断：{type(exc).__name__}）'
                return

    logger.error('All models failed. last error: %s', last_error)
    yield '抱歉，AI 服务这会儿连不上（备选模型都没响应）。过一会儿再发一次试试。'

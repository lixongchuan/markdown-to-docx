"""Markdown Master Flask 入口。"""
from __future__ import annotations

import datetime
import io
import logging
import os

from flask import (
    Flask,
    Response,
    jsonify,
    render_template,
    request,
    send_file,
    stream_with_context,
)
from werkzeug.exceptions import RequestEntityTooLarge

from config import settings
from services.ai_service import stream_chat
from services.docx_service import DocxGenerator

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s [%(name)s] %(message)s',
)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = int(settings.max_request_mb * 1024 * 1024)
app.config['JSON_AS_ASCII'] = False


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/healthz')
def healthz():
    return jsonify({'status': 'ok'})


@app.route('/convert', methods=['POST'])
def convert():
    try:
        md_text = request.form.get('markdown', '').strip()
        if not md_text:
            return jsonify({'error': '内容为空'}), 400

        # 表单字段较多，服务层会做类型校验与范围收敛
        config = request.form.to_dict()
        doc = DocxGenerator(md_text, config).generate()

        file_stream = io.BytesIO()
        doc.save(file_stream)
        file_stream.seek(0)

        filename = f'Markdown_Export_{datetime.datetime.now().strftime("%Y%m%d_%H%M%S")}.docx'
        return send_file(
            file_stream,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )
    except RequestEntityTooLarge:
        raise
    except Exception:
        app.logger.exception('Convert failed')
        return jsonify({'error': '导出失败，请稍后重试'}), 500


@app.route('/chat_stream', methods=['POST'])
def chat_stream():
    data = request.get_json(silent=True) or {}
    raw_messages = data.get('messages')

    if not isinstance(raw_messages, list):
        return Response('请求内容为空', status=400, content_type='text/plain; charset=utf-8')

    # 只保留 user/assistant；system 提示词一律由服务端注入，前端无法覆盖
    messages: list[dict[str, str]] = []
    for item in raw_messages:
        if not isinstance(item, dict):
            continue
        role = item.get('role')
        content = item.get('content')
        if role not in ('user', 'assistant') or not isinstance(content, str):
            continue
        content = content.strip()
        if not content:
            continue
        messages.append({'role': role, 'content': content[:settings.max_message_chars]})

    messages = messages[-settings.max_chat_messages:]
    if not messages:
        return Response('请求内容为空', status=400, content_type='text/plain; charset=utf-8')

    return Response(
        stream_with_context(stream_chat(messages)),
        content_type='text/plain; charset=utf-8',
    )


@app.errorhandler(413)
def too_large(_error):
    if request.path == '/chat_stream':
        return Response('请求体过大', status=413, content_type='text/plain; charset=utf-8')
    return jsonify({'error': '请求体过大'}), 413


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', '5000')), debug=False, threaded=True)

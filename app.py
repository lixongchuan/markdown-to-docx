import io, os, datetime, json
from flask import Flask, request, send_file, render_template, jsonify, Response, stream_with_context
from services.docx_service import DocxGenerator
from openai import OpenAI, APIError

app = Flask(__name__)
# --- 🚀 配置区：模型自动切换策略 ---
# ModelScope Token：优先读环境变量，方便轮换而不改代码
API_KEY = os.getenv("MODELSCOPE_API_KEY", "YOUR_MODELSCOPE_API_KEY")
BASE_URL = os.getenv("MODELSCOPE_BASE_URL", "https://api-inference.modelscope.cn/v1")

# 📋 模型备选列表 (优先级从上到下，均已实测可流式调用；前一个失败自动降级)
MODEL_LIST = [
    "Qwen/Qwen3.8-Flash-Next",   # 首选：Qwen3.8 Flash，延迟低、答得干脆
    "Qwen/Qwen3.8-27B",          # 备选1：同代稠密版，回答风格一致
    "Qwen/Qwen3.5-35B-A3B",      # 备选2：A3B 稀疏激活，快
    "Qwen/Qwen3.5-397B-A17B",    # 备选3：最强兜底，只在前几个全挂时使用
]

# 🗣️ 系统提示词：说人话、不寒暄、不端着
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

# 初始化 Client 
client = OpenAI(
    api_key=API_KEY,
    base_url=BASE_URL
)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/convert', methods=['POST'])
def convert():
    try:
        md_text = request.form.get('markdown', '').strip()
        if not md_text:
            return jsonify({'error': '内容为空'}), 400

        # 从 form 提取所有配置
        config = request.form.to_dict()
        
        # 调用服务层
        generator = DocxGenerator(md_text, config)
        doc = generator.generate()

        file_stream = io.BytesIO()
        doc.save(file_stream)
        file_stream.seek(0)

        filename = f'Markdown_Export_{datetime.datetime.now().strftime("%Y%m%d_%H%M%S")}.docx'
        return send_file(
            file_stream, 
            as_attachment=True, 
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
    except Exception as e:
        app.logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500

# 配置 OpenAI Client
client = OpenAI(
    api_key="YOUR_MODELSCOPE_API_KEY", 
    base_url="https://api-inference.modelscope.cn/v1/"
)

@app.route('/chat_stream', methods=['POST'])
def chat_stream():
    # 获取前端历史记录
    data = request.get_json(silent=True) or {}
    raw_messages = data.get('messages') or []

    # 只保留 user/assistant；system 提示词一律由服务端注入，前端无法覆盖
    messages = [m for m in raw_messages if m.get('role') in ('user', 'assistant') and m.get('content')]
    if not messages:
        return Response('请求内容为空', status=400, content_type='text/plain; charset=utf-8')
    messages.insert(0, {'role': 'system', 'content': SYSTEM_PROMPT})

    def generate():
        last_error = None

        # 🔄 核心逻辑：模型轮询重试（只在"还没输出任何内容"时切换）
        for model_name in MODEL_LIST:
            yielded = False
            try:
                response = client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    stream=True,
                    temperature=0.7,
                    max_tokens=2048,
                )

                for chunk in response:
                    if chunk.choices and chunk.choices[0].delta.content:
                        yielded = True
                        yield chunk.choices[0].delta.content

                return  # 完整跑完，收工

            except Exception as e:
                last_error = e
                print(f"❌ Model [{model_name}] failed: {e}", flush=True)

                # 关键：已经开始往外吐字了就不能换模型，
                # 否则两段回答会拼在一起，用户看到重复内容
                if yielded:
                    yield f"\n\n（连接中断：{type(e).__name__}）"
                    return
                continue

        print(f"❌ All models failed. last error: {last_error}", flush=True)
        yield "抱歉，AI 服务这会儿连不上（备选模型都没响应）。过一会儿再发一次试试。"

    return Response(stream_with_context(generate()), content_type='text/plain; charset=utf-8')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
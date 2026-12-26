import unittest
from types import SimpleNamespace
from unittest import mock

import services.ai_service as ai_service
from config import settings


def chunk(text):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


class FakeClient:
    def __init__(self, behavior):
        self.behavior = behavior
        self.calls = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create)
        )

    def create(self, model, messages, stream, temperature, max_tokens):
        self.calls.append((model, messages))
        return self.behavior(model)


class AIServiceTests(unittest.TestCase):
    def test_missing_key_returns_friendly_message(self):
        with mock.patch.object(settings, 'api_key', ''):
            output = ''.join(ai_service.stream_chat([{'role': 'user', 'content': 'hi'}]))
        self.assertIn('未配置', output)

    def test_fallback_before_any_output(self):
        def behavior(model):
            if model == 'm1':
                raise RuntimeError('down')
            return iter([chunk('你'), chunk('好')])

        fake = FakeClient(behavior)
        with mock.patch.object(settings, 'api_key', 'test'), \
             mock.patch.object(settings, 'models', ('m1', 'm2')), \
             mock.patch.object(ai_service, '_get_client', return_value=fake):
            output = ''.join(ai_service.stream_chat([{'role': 'user', 'content': 'hi'}]))

        self.assertEqual(output, '你好')
        self.assertEqual([c[0] for c in fake.calls], ['m1', 'm2'])
        # 系统提示词由服务端注入，且不包含前端伪造的 system 消息
        sent = fake.calls[-1][1]
        self.assertEqual(sent[0]['role'], 'system')
        self.assertEqual(sent[1:], [{'role': 'user', 'content': 'hi'}])

    def test_no_fallback_after_partial_output(self):
        def behavior(model):
            if model == 'm1':
                def stream():
                    yield chunk('部分')
                    raise RuntimeError('cut')
                return stream()
            self.fail('不应该在已输出内容后切换模型')

        fake = FakeClient(behavior)
        with mock.patch.object(settings, 'api_key', 'test'), \
             mock.patch.object(settings, 'models', ('m1', 'm2')), \
             mock.patch.object(ai_service, '_get_client', return_value=fake):
            output = ''.join(ai_service.stream_chat([{'role': 'user', 'content': 'hi'}]))

        self.assertTrue(output.startswith('部分'))
        self.assertIn('连接中断：RuntimeError', output)
        self.assertEqual([c[0] for c in fake.calls], ['m1'])

    def test_all_models_fail(self):
        def behavior(model):
            raise RuntimeError(model)

        fake = FakeClient(behavior)
        with mock.patch.object(settings, 'api_key', 'test'), \
             mock.patch.object(settings, 'models', ('m1', 'm2')), \
             mock.patch.object(ai_service, '_get_client', return_value=fake):
            output = ''.join(ai_service.stream_chat([{'role': 'user', 'content': 'hi'}]))

        self.assertIn('AI 服务这会儿连不上', output)
        self.assertEqual([c[0] for c in fake.calls], ['m1', 'm2'])


if __name__ == '__main__':
    unittest.main()

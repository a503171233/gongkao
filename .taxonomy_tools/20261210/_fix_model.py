"""通过管理端 API 把两位老师的模型切到可用模型，并修正注册表默认项。"""
import json
import sqlite3
import urllib.request

BASE = 'http://127.0.0.1:3100/api'
USER, PWD = 'admin', 'DqPysXgCNd7S'
TARGET = 'junie-lite'
APPLY = __import__('os').environ.get('APPLY') == '1'


def call(path, data=None, token=None, method=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(f'{BASE}{path}', data=body, headers=headers,
                                 method=method or ('POST' if body else 'GET'))
    return json.load(urllib.request.urlopen(req, timeout=60))


tok = call('/login', {'username': USER, 'password': PWD})['token']
print('登录成功')

teachers = call('/admin/teachers', token=tok)['teachers']
for t in teachers:
    tid = t['teacher_id']
    print(tid, t.get('teacher_name'), '当前 llm_model =', t.get('llm_model'))
    if APPLY and t.get('llm_model') != TARGET:
        r = call(f'/admin/teachers/{tid}', {'llm_model': TARGET}, token=tok, method='PUT')
        print('  已改为:', r.get('llm_model', r))

print('\n== ai_models ==')
for m in call('/admin/ai-models', token=tok).get('models', []):
    print(' ', m.get('model_id'), '| enabled=', m.get('enabled'), '| default=', m.get('is_default'))

if APPLY:
    print('\n设置全局默认:', call(f'/admin/ai-models/{TARGET}/default', token=tok, method='POST'))

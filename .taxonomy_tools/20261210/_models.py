"""列出渠道可用模型，并实测 gpt-5.6-luna / junie-lite 是否可用。"""
import json
import urllib.request

KEY = 'sk-a2a-58e6391211f99105bcada745a0ed0725'
BASE = 'http://38.76.193.40:3065/v1'

req = urllib.request.Request(f'{BASE}/models', headers={'Authorization': f'Bearer {KEY}'})
data = json.load(urllib.request.urlopen(req, timeout=30))
ids = sorted({m['id'] for m in data['data']})
print('渠道模型数:', len(ids))
for i in ids:
    print('  ', i)

for model in ids:
    body = json.dumps({'model': model, 'messages': [{'role': 'user', 'content': '回答两个字：可用'}],
                       'max_tokens': 40}).encode()
    req = urllib.request.Request(f'{BASE}/chat/completions', data=body, headers={
        'Authorization': f'Bearer {KEY}', 'Content-Type': 'application/json'})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=60))
        txt = (r['choices'][0]['message'].get('content') or '').strip()
        print(f'{model} -> {txt!r}')
    except Exception as e:
        print(f'{model} 异常: {e}')

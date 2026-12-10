"""端到端验收：分类路径、按考点筛题、模型连通性。"""
import json
import urllib.parse
import urllib.request

BASE = 'http://127.0.0.1:3100/api'


def call(path, data=None, token=None, method=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(f'{BASE}{path}', data=body, headers=headers,
                                 method=method or ('POST' if body else 'GET'))
    return json.load(urllib.request.urlopen(req, timeout=120))


tok = call('/login', {'username': 'admin', 'password': 'DqPysXgCNd7S'})['token']

paths = call('/admin/knowledge/paths?teacher_id=T001&tree_type=qtype', token=tok)['paths']
lvl4 = {nid: p for nid, p in paths.items() if p.count('/') == 3}
print('路径总数:', len(paths), '| 四层路径（考点）:', len(lvl4))
for p in list(sorted(lvl4.values()))[:5]:
    print('  ', p)


def count(cat_id):
    url = f'/admin/questions?teacher_id=T001&category_id={urllib.parse.quote(cat_id)}&limit=500'
    r = call(url, token=tok)
    return r.get('total') or len(r['questions'])


by_name = {p.split('/')[-1]: nid for nid, p in lvl4.items()}
root = next(nid for nid, p in paths.items() if p == '言语理解')
print('\n按分类筛题（接口实测）:')
print('  言语理解(整模块):', count(root))
print('  语句填空(子题型):', count(next(nid for nid, p in paths.items() if p == '言语理解/语句表达/语句填空')))
for name in ('中空衔接句', '首空总起句', '尾空总结句', '无中生有', '近义成语对比', '搭配对象'):
    print(f'  {name}(考点):', count(by_name[name]))

print('\n模型连通性测试:')
r = call('/admin/ai-models/test', {'model_id': 'junie-lite', 'prompt': '回答两个字：可用'}, token=tok)
print(' ', {k: r.get(k) for k in ('ok', 'status', 'latency_ms', 'reply', 'content', 'error') if k in r} or r)

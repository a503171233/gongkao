"""接口验收：路径总数、按考点筛题。"""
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
l4 = {nid: p for nid, p in paths.items() if p.count('/') == 3}
print('路径总数:', len(paths), '| 四层路径:', len(l4))
print('示例:', sorted(l4.values())[0], '|', sorted(l4.values())[-1])


def count(cat_id):
    url = f'/admin/questions?teacher_id=T001&category_id={urllib.parse.quote(cat_id)}&limit=600'
    r = call(url, token=tok)
    return r.get('total') or len(r['questions'])


by_name = {p.split('/')[-1]: nid for nid, p in l4.items()}
checks = ['平移规律', '截面与三视图', '立体拼合', '图形间关系',
          '搭桥法', '种属与组成',
          '倍数替代法比较', '选项逐一验证', '计数与排序型',
          '相遇与追及', '捆绑与插空',
          '中国式现代化', '监察法与党纪', '机关与器物' if False else '建筑与器物',
          '航天线']
for name in checks:
    print(f'  {name}: {count(by_name[name])}')

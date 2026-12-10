"""接口层校验：树深度、改名生效、教师模型配置。"""
import json
import os
import sqlite3
import urllib.request


def depth(node):
    kids = node.get('children') or []
    return 1 + (max(depth(k) for k in kids) if kids else 0)


def walk(n, d, lv):
    lv[d] = lv.get(d, 0) + 1
    for c in n.get('children') or []:
        walk(c, d + 1, lv)


def collect(n, names):
    names.add(n['name'])
    for c in n.get('children') or []:
        collect(c, names)


base = os.environ.get('API_BASE', 'http://127.0.0.1:3100')
AUTH_DB = os.environ.get('AUTH_DB', '/root/gongkao/data/auth.db')
for tid in ('T001', 'T002'):
    url = f'{base}/api/public/knowledge/tree?teacher_id={tid}&tree_type=qtype'
    data = json.load(urllib.request.urlopen(url, timeout=20))
    lv = {}
    for r in data['nodes']:
        walk(r, 1, lv)
    print(f'{tid} 接口层级分布 {lv} 最大深度 {max(depth(r) for r in data["nodes"])}')
    if tid == 'T001':
        names = set()
        for r in data['nodes']:
            collect(r, names)
        print('  含“强加因果时态”:', '强加因果时态' in names, '| 旧名残留:', '强加因果/时态' in names)
        print('  含“中空衔接句”:', '中空衔接句' in names)

print('\n== 教师模型配置（auth.db） ==')
try:
    for r in sqlite3.connect(AUTH_DB).execute(
            "select teacher_id, teacher_name, llm_model from teachers"):
        print(' ', r)
except Exception as e:
    print('  读取失败:', e)

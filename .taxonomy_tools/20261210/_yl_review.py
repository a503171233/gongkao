"""复核：打印全部 188 题的归属与题干开头，便于人工扫读。"""
import collections
import json
import sqlite3

res = json.load(open('/data/_yl_result.json'))
db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

rows = {r['id']: dict(r) for r in db.execute(
    "select id, question, options, analysis from question_bank")}

order = ['实词辨析', '成语辨析', '关联关系', '语境分析', '主旨概括', '意图判断', '细节理解',
         '标题选择题', '态度观点', '词句理解', '语句填空', '语句排序', '接语选择', '篇章阅读策略']

for lv3 in order:
    ids = [int(k) for k, v in res.items() if v['lv3'] == lv3]
    ids.sort()
    print(f'\n===== {lv3}（{len(ids)}）=====')
    for i in ids:
        kp = res[str(i)]['kp']
        q = (rows[i]['question'] or '').replace('\n', ' ')
        print(f"#{i} [{kp}] {q[:46]}")

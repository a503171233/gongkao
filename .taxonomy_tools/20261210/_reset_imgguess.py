"""把“无解析 + 题干无文字 + 选项无内容”的题从结果中退回 skip（纠正模型硬判）。"""
import json
import re
import sqlite3

res = json.load(open('/data/_all_result.json'))
db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

reverted = []
for qid, v in res.items():
    r = db.execute("select question, options, analysis from question_bank where id=?",
                   (int(qid),)).fetchone()
    if not r or (r['analysis'] or '').strip():
        continue
    body = re.sub(r'!\[.*?\]\(.*?\)', '', r['question'] or '')
    body = re.sub(r'\s+', '', body)
    try:
        arr = json.loads(r['options']) if r['options'] else []
    except Exception:
        arr = []
    real = [o for o in arr if len(re.sub(r'^[A-D][.、]\s*', '', str(o)).strip()) >= 4]
    if len(body) < 25 and len(real) < 2 and v.get('src') != 'skip':
        reverted.append((int(qid), v['lv3'], v['kp']))
        res[qid] = {'lv3': v['lv3'], 'kp': '', 'src': 'skip'}

print('退回未分类:', len(reverted))
for i, lv3, kp in reverted:
    print(f'  #{i} {lv3} (原判 {kp})')

json.dump(res, open('/data/_all_result.json', 'w'), ensure_ascii=False, indent=1)

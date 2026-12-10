"""看被跳过的题到底长什么样。"""
import json
import sqlite3

res = json.load(open('/data/_all_result.json'))
db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
ids = [int(k) for k, v in res.items() if v['src'] == 'skip']

for i in ids:
    r = db.execute("select id, question, options, material from question_bank where id=?",
                   (i,)).fetchone()
    print(f"#{i} q={(r['question'] or '')[:100]!r}")
    print(f"     opt={(r['options'] or '')[:80]} mat_len={len(r['material'] or '')}")

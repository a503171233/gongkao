"""确认纯图片题的判定依据。"""
import json
import re
import sqlite3

res = json.load(open('/data/_all_result.json'))
db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
for i in (731, 732, 734, 735, 1099, 824, 673):
    r = db.execute("select question, options, analysis from question_bank where id=?", (i,)).fetchone()
    body = re.sub(r'!\[.*?\]\(.*?\)', '', r['question'] or '')
    body = re.sub(r'\s+', '', body)
    print(f"#{i} -> {res.get(str(i))}")
    print(f"   body({len(body)})={body!r} opt={r['options'][:60]}")

"""看某组分类结果与题干，人工抽检。"""
import json
import sqlite3

res = json.load(open('/data/_all_result_特殊规律.json'))
db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
for qid, v in sorted(res.items(), key=lambda x: int(x[0])):
    r = db.execute("select question, analysis, knowledge_point from question_bank where id=?",
                   (int(qid),)).fetchone()
    print(f"#{qid} [{v['kp']}]({v['src']}) kp原={r['knowledge_point']}")
    print('   ', (r['analysis'] or '')[:110].replace('\n', ' '))

"""看几道成语题全文，人工判断设错类型是否真的都是近义辨析。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
for i in (34, 46, 128, 244):
    r = db.execute("select id, question, options, answer, analysis from question_bank where id=?",
                   (i,)).fetchone()
    print(f"\n===== #{r['id']} 答案={r['answer']}")
    print('题干:', r['question'][-260:])
    print('选项:', ' | '.join(r['options'] or []))
    print('解析:', (r['analysis'] or '（空）')[:400])

"""为 #667（排序题，无解析）单独判定考点，并列出两套树的根节点名。"""
import json
import sqlite3

from poc.config import Config
from poc.llm import call_llm

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

print('== qtype 根节点 ==')
for r in db.execute("select teacher_id, node_id, name from knowledge_nodes "
                    "where tree_type='qtype' and parent_id='' order by teacher_id"):
    print(dict(r))

r = db.execute("select id, question, options from question_bank where id=667").fetchone()
prompt = f"""题型：语句表达·语句排序
考点只能选一个：首句排除法 / 捆绑集团 / 逻辑顺序验证

题干：{r['question']}
选项：{r['options']}
参考答案：B

只输出一个考点名称。"""
raw = call_llm([{'role': 'user', 'content': prompt}],
               Config().get_teacher('T001'), max_tokens=20, temperature=0, model='junie-lite')
print('LLM>', repr(raw))
for c in ('首句排除法', '捆绑集团', '逻辑顺序验证'):
    if c in (raw or ''):
        json.dump({'667': c}, open('/data/_yl_667.json', 'w'), ensure_ascii=False)
        print('采用:', c)
        break

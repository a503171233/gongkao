"""统计各模块“无解析 + 题干无文字信号”的题量。"""
import collections
import re
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

q = """
select root.name mod, n.name lv3, q.id, q.question, q.analysis, q.options
  from question_bank q
  join knowledge_nodes n on q.category_id=n.node_id
  join knowledge_nodes parent on n.parent_id=parent.node_id
  join knowledge_nodes root on parent.parent_id=root.node_id
 where q.enabled=1 and root.name in ('判断推理','资料分析','数量关系','常识判断')
"""
stat = collections.defaultdict(lambda: [0, 0, 0])   # total, no_ana, no_ana_short
for r in db.execute(q):
    body = re.sub(r'!\[.*?\]\(.*?\)', '', r['question'] or '')
    body = re.sub(r'从所给.*?规律性：|把下面的六个图形.*?：|左边为.*?：|下图为.*?：', '', body)
    body = re.sub(r'\s+', '', body)
    s = stat[(r['mod'], r['lv3'])]
    s[0] += 1
    if not (r['analysis'] or '').strip():
        s[1] += 1
        if len(body) < 25:
            s[2] += 1

print(f"{'模块/子题型':<24}{'总数':>5}{'无解析':>7}{'无解析且无文字':>10}")
tot = [0, 0, 0]
for (mod, lv3), s in sorted(stat.items()):
    if s[1] or s[2]:
        print(f'{mod}/{lv3:<18}{s[0]:>5}{s[1]:>7}{s[2]:>10}')
    for i in range(3):
        tot[i] += s[i]
print(f'\n合计 {tot[0]}，无解析 {tot[1]}，无解析且无文字 {tot[2]}')

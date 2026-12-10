"""导出知识树里所有模块的三级→四级结构，可生成 TREE 字典。"""
import collections
import json
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
rows = db.execute("select node_id, parent_id, name from knowledge_nodes "
                  "where tree_type='knowledge' and teacher_id='T001'").fetchall()
by_id = {r['node_id']: dict(r) for r in rows}


def path(nid):
    out = []
    while nid:
        out.append(by_id[nid]['name'])
        nid = by_id[nid]['parent_id']
    return list(reversed(out))


tree = collections.OrderedDict()
for nid, r in by_id.items():
    p = path(nid)
    if len(p) == 4:
        tree.setdefault(p[0], collections.OrderedDict()).setdefault(p[1], collections.OrderedDict()) \
            .setdefault(p[2], []).append(p[3])

for mod in tree:
    print(f'\n### {mod}')
    for lv2, lv3s in tree[mod].items():
        for lv3, leaves in lv3s.items():
            print(f'  {lv2} / {lv3} ({len(leaves)}): ' + '、'.join(leaves))

json.dump(tree, open('/root/gongkao/.taxonomy_tools/20261210/_lvl4_tree.json', 'w'),
          ensure_ascii=False, indent=1)

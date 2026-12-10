"""言语理解下沉到第四层考点（模块/题型/子题型/考点）。

默认 dry-run 只打印方案；APPLY=1 才写库（写前自动备份 study.db）。
"""
import collections
import datetime
import json
import os
import sqlite3
import uuid

DB = '/data/study.db'
APPLY = os.environ.get('APPLY') == '1'

# 与 knowledge 树 T001 的四级节点一致（顺序即 sort_order）
TREE = {
    '实词辨析': ['语素分析法', '搭配对象', '程度轻重', '呼应点定位'],
    '成语辨析': ['望文生义黑名单', '褒贬误用黑名单', '对象错配黑名单', '近义成语对比'],
    '关联关系': ['转折关系', '因果关系', '递进关系', '并列关系'],
    '语境分析': ['解释关系', '反对关系', '隐性呼应'],
    '多空综合策略': ['先易后难排除', '多空联动验证', '跳过标记法'],
    '主旨概括': ['总分结构', '转折结构', '因果结构', '并列结构', '干扰项三特征'],
    '意图判断': ['对策优先原则', '主旨同义原则', '呼吁引导识别'],
    '细节理解': ['偷换概念', '无中生有', '绝对化陷阱', '强加因果时态'],
    '词句理解': ['代词就近指代', '词语语境义', '句子含义还原'],
    '态度观点': ['观点引导词', '隐含态度判断', '引用观点区分', '未表态选项'],
    '标题选择题': ['新闻类标题', '议论文标题', '说明文标题'],
    '语句排序': ['首句排除法', '捆绑集团', '逻辑顺序验证'],
    '语句填空': ['首空总起句', '中空衔接句', '尾空总结句'],
    '接语选择': ['尾句话题延续', '回头话排除', '新话题无关排除'],
    '篇章阅读策略': ['按题定位法', '路标信息利用', '末题全局处理'],
}

RENAME = {'强加因果/时态': '强加因果时态'}

# 与言语理解无关、需要改挂到正确模块的题（模块, 题型, 目标叶子）
MOVES = {
    751: ('常识判断', '科技与地理', '物理化学生活常识'),
    1099: ('判断推理', '类比推理', '语义关系'),
    1024: ('资料分析', '增长问题', '增长量计算与比较'),
    658: ('资料分析', '速算技巧', '综合分析策略'),
    837: ('资料分析', '速算技巧', '综合分析策略'),
}
TEST_IDS = list(range(634, 645))   # 测试夹具题（题干含“测试题/测试题干”）


def node_paths(db, teacher, tree_type):
    rows = db.execute("select node_id, parent_id, name from knowledge_nodes "
                      "where teacher_id=? and tree_type=?", (teacher, tree_type)).fetchall()
    by_id = {r['node_id']: (r['parent_id'], r['name']) for r in rows}
    out = {}
    for nid in by_id:
        parts, cur, seen = [], nid, set()
        while cur and cur in by_id and cur not in seen:
            seen.add(cur)
            parts.append(by_id[cur][1])
            cur = by_id[cur][0]
        out[nid] = '/'.join(reversed(parts))
    return out


def main():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row

    # 1) 读取分类结果并合并成语精修
    res = json.load(open('/data/_yl_result.json'))
    cy = json.load(open('/data/_yl_cy.json')) if os.path.exists('/data/_yl_cy.json') else {}
    skip = set(MOVES) | set(TEST_IDS)
    assign = {}
    for qid, v in res.items():
        i = int(qid)
        if i in skip:
            continue
        kp = cy.get(qid, v['kp']) if v['lv3'] == '成语辨析' else v['kp']
        kp = RENAME.get(kp, kp)      # 旧名（带斜杠）归一为新名
        if kp not in TREE[v['lv3']]:
            raise SystemExit(f'考点非法: #{qid} {v["lv3"]} -> {kp}')
        assign[i] = (v['lv3'], kp)
    assign[667] = ('语句排序', '逻辑顺序验证')   # 原挂在“词句理解”下的排序题，解析为空，按通用顺序验证归类

    print('待归属言语理解题目:', len(assign))
    dist = collections.Counter(v[0] for v in assign.values())
    for k in TREE:
        print(f'  {k}: {dist.get(k, 0)}')

    # 2) 检查树与节点
    paths = node_paths(db, 'T001', 'qtype')
    lvl3_node = {p.split('/')[-1]: nid for nid, p in paths.items()
                 if p.startswith('言语理解/') and p.count('/') == 2}
    missing = [k for k in TREE if k not in lvl3_node]
    if missing:
        raise SystemExit(f'题型节点缺失: {missing}')

    need = []
    for lvl3, kps in TREE.items():
        have = {paths[n].split('/')[-1] for n, p in paths.items()
                if p.startswith(f'言语理解/{lvl3}/') and p.count('/') == 3}
        for kp in kps:
            if kp not in have:
                need.append((lvl3, kp))
    print('需要新建的考点节点(T001/T002 各一份):', len(need))
    for lvl3, kp in need:
        print(f'  + {lvl3} / {kp}')

    # 3) 校验改挂目标存在
    targets = {}
    for qid, (mod, lvl3, leaf) in MOVES.items():
        nid = next((n for n, p in paths.items() if p == f'{mod}/{lvl3}/{leaf}'), None)
        if not nid:
            raise SystemExit(f'改挂目标不存在: {mod}/{lvl3}/{leaf}')
        targets[qid] = (nid, mod, leaf)

    print('\n改挂到其他模块:', len(MOVES))
    for qid, (nid, mod, leaf) in targets.items():
        print(f'  #{qid} -> {mod}/{leaf}')
    print('停用测试夹具题:', len(TEST_IDS))

    if not APPLY:
        print('\n[dry-run] 未写库。加 APPLY=1 执行。')
        return

    # 4) 备份
    ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    bak = f'{DB}.bak.{ts}'
    with sqlite3.connect(bak) as b:
        db.backup(b)
    print('\n已备份:', bak)

    now = datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
    created = 0
    with db:   # 单事务
        # 4.1 重命名带斜杠的考点（路径展示更清晰）
        for old, new in RENAME.items():
            db.execute("update knowledge_nodes set name=?, description=replace(description, ?, ?), "
                       "updated_at=? where name=?", (new, old, new, now, old))

        # 4.2 建考点节点（T001 真实使用，T002 保持结构镜像）
        for teacher in ('T001', 'T002'):
            p2 = node_paths(db, teacher, 'qtype')
            l3 = {p.split('/')[-1]: nid for nid, p in p2.items()
                  if p.startswith('言语理解/') and p.count('/') == 2}
            l3_path = {p.split('/')[-1]: p for p in p2.values()
                       if p.startswith('言语理解/') and p.count('/') == 2}
            for lvl3, kps in TREE.items():
                for idx, kp in enumerate(kps, 1):
                    exists = any(p == f'{l3_path[lvl3]}/{kp}' for p in p2.values())
                    if exists:
                        continue
                    db.execute(
                        "insert into knowledge_nodes (node_id, teacher_id, parent_id, name, category, "
                        "description, sort_order, tree_type, created_at, updated_at) "
                        "values (?,?,?,?,?,?,?,?,?,?)",
                        ('KN' + uuid.uuid4().hex[:12], teacher, l3[lvl3], kp, lvl3,
                         f'言语理解·{lvl3}·{kp}', idx, 'qtype', now, now))
                    created += 1

        # 4.3 下沉题目分类
        p3 = node_paths(db, 'T001', 'qtype')
        leaf_id = {p: nid for nid, p in p3.items()}
        l3_path3 = {p.split('/')[-1]: p for p in p3.values()
                    if p.startswith('言语理解/') and p.count('/') == 2}
        updated = 0
        for qid, (lvl3, kp) in assign.items():
            nid = leaf_id[f'{l3_path3[lvl3]}/{kp}']
            db.execute("update question_bank set category_id=?, category='言语理解', "
                       "knowledge_point=? where id=?", (nid, kp, qid))
            updated += 1

        # 4.4 跨模块改挂 + 停用夹具题
        for qid, (nid, mod, leaf) in targets.items():
            db.execute("update question_bank set category_id=?, category=?, knowledge_point=? "
                       "where id=?", (nid, mod, leaf, qid))
        db.executemany("update question_bank set enabled=0 where id=?",
                       [(i,) for i in TEST_IDS])

    print(f'新建节点 {created} 个，下沉题目 {updated} 道，改挂 {len(targets)} 道，停用夹具 {len(TEST_IDS)} 道')


if __name__ == '__main__':
    main()

"""把 ONLY 子集结果合并回总结果文件。"""
import json

base = json.load(open('/data/_all_result.json'))
for name in ('文化常识', '其他高频法律'):
    part = json.load(open(f'/data/_all_result_{name}.json'))
    for qid, v in part.items():
        base[qid] = v
    print(f'{name}: 合并 {len(part)} 条')

json.dump(base, open('/data/_all_result.json', 'w'), ensure_ascii=False, indent=1)
print('合并后总数:', len(base))

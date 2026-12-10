"""容器内自检：环境变量 + 一次最小 LLM 调用。"""
import os

print('API_BASE_URL=', os.environ.get('API_BASE_URL'))
print('API_KEY_len=', len(os.environ.get('API_KEY') or ''))
print('LLM_MODEL=', os.environ.get('LLM_MODEL'))

import sqlite3

db = sqlite3.connect('/data/aimodels.db')
db.row_factory = sqlite3.Row
print('\n== ai_models 表结构 ==')
print([r[1] for r in db.execute('pragma table_info(ai_models)')])
print('\n== 已注册模型 ==')
for r in db.execute("select * from ai_models"):
    d = dict(r)
    d.pop('api_key', None)
    print(d)

from poc.config import Config
from poc.llm import call_llm

cfg = Config()
tcfg = cfg.get_teacher('T001')
print('tcfg model=', tcfg.llm_model)
for m in ('junie-lite', None):
    try:
        res = call_llm([{'role': 'user', 'content': '回答两个字：可用'}],
                       tcfg, max_tokens=50, temperature=0, model=m)
        print(f'LLM[{m}]>', repr(res)[:200])
    except Exception as e:
        print(f'LLM[{m}] 异常:', type(e).__name__, e)

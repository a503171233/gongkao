"""找出存 teachers 配置的库表。"""
import glob
import sqlite3

for path in glob.glob('/root/gongkao/data/*.db'):
    try:
        con = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        for t in tables:
            cols = [c[1] for c in con.execute(f'pragma table_info("{t}")')]
            if 'llm_model' in cols:
                rows = con.execute(f'select * from "{t}"').fetchall()
                print(f'{path} :: {t} ({cols})')
                for r in rows:
                    d = dict(zip(cols, r))
                    print('   ', {k: d.get(k) for k in
                                  ('teacher_id', 'teacher_name', 'llm_model', 'temperature', 'enabled')})
    except Exception as e:
        print(path, '跳过:', e)

import sqlite3
conn = sqlite3.connect('forum.db')
cur = conn.cursor()
print('PRAGMA table_info(users):')
for row in cur.execute('PRAGMA table_info(users)'):
    print(row)
print('\n---- users ----')
try:
    for u in cur.execute("SELECT id,username,is_admin FROM users"):
        print(u)
except Exception as e:
    print('select error', e)
conn.close()

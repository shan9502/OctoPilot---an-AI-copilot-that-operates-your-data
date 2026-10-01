import sqlite3, json

conn = sqlite3.connect('data/platform.db')
cur = conn.cursor()
cur.execute("SELECT id, name, database_type, connection_metadata FROM connections")
for row in cur.fetchall():
    print("Connection:", row[0], row[1], row[2], json.loads(row[3]))

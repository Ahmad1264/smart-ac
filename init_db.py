import sqlite3

def init_db():
    conn = sqlite3.connect('smart_ac.db')
    cursor = conn.cursor()
    
    # Skema tabel sensor_log
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sensor_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            suhu REAL,
            kelembaban REAL,
            motion INTEGER,
            ac_status TEXT
        )
    ''')
    
    # Skema tabel ac_events
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ac_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            perintah TEXT,
            waktu_perintah TEXT
        )
    ''')
    
    conn.commit()
    conn.close()
    print("Database SQLite berhasil diinisialisasi.")

if __name__ == '__main__':
    init_db()
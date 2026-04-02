import sqlite3
import os
import pathlib
from datetime import datetime, timedelta

DB_NAME = "history.db"

def get_db_path():
    return pathlib.Path(__file__).parent.parent.resolve() / DB_NAME

def init_db():
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clips_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT,
            clip_filename TEXT UNIQUE,
            title TEXT,
            caption TEXT,
            upload_link TEXT,
            upload_link_ig TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Migration: Check if upload_link_ig exists, if not add it
    cursor.execute("PRAGMA table_info(clips_history)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'upload_link_ig' not in columns:
        print("  [DB] Migrating: Adding upload_link_ig column...")
        cursor.execute("ALTER TABLE clips_history ADD COLUMN upload_link_ig TEXT")
        
    conn.commit()
    conn.close()

def add_clip(video_id, clip_filename, title, caption, upload_link=None, upload_link_ig=None):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO clips_history (video_id, clip_filename, title, caption, upload_link, upload_link_ig)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (video_id, clip_filename, title, caption, upload_link, upload_link_ig))
        conn.commit()
        return cursor.lastrowid
    except sqlite3.IntegrityError:
        # Already exists, update maybe?
        cursor.execute('''
            UPDATE clips_history SET title = ?, caption = ?, upload_link = ?, upload_link_ig = ?
            WHERE clip_filename = ?
        ''', (title, caption, upload_link, upload_link_ig, clip_filename))
        conn.commit()
    finally:
        conn.close()

def get_history():
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM clips_history ORDER BY created_at DESC')
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def update_upload_link(clip_filename, upload_link, platform='youtube'):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    column = 'upload_link_ig' if platform == 'instagram' else 'upload_link'
    
    cursor.execute(f'''
        UPDATE clips_history SET {column} = ? WHERE clip_filename = ?
    ''', (upload_link, clip_filename))
    conn.commit()
    conn.close()

def delete_clip(clip_id):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('SELECT clip_filename FROM clips_history WHERE id = ?', (clip_id,))
    row = cursor.fetchone()
    if row:
        filename = row[0]
        cursor.execute('DELETE FROM clips_history WHERE id = ?', (clip_id,))
        conn.commit()
        conn.close()
        return filename
    conn.close()
    return None

def cleanup_stale_data(days=7):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cutoff_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')
    cursor.execute('SELECT clip_filename FROM clips_history WHERE created_at < ?', (cutoff_date,))
    rows = cursor.fetchall()
    
    deleted_filenames = [row[0] for row in rows]
    cursor.execute('DELETE FROM clips_history WHERE created_at < ?', (cutoff_date,))
    
    conn.commit()
    conn.close()
    return deleted_filenames

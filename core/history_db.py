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
    
    # Clips history table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clips_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT,
            clip_filename TEXT UNIQUE,
            title TEXT,
            caption TEXT,
            upload_link TEXT,
            upload_link_ig TEXT,
            management_id TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Account sets table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS account_sets (
            management_id TEXT PRIMARY KEY,
            yt_client_secret_path TEXT,
            yt_token_path TEXT,
            ig_username_var TEXT,
            ig_password_var TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Migration: Check if upload_link_ig exists, if not add it
    cursor.execute("PRAGMA table_info(clips_history)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'upload_link_ig' not in columns:
        print("  [DB] Migrating: Adding upload_link_ig column to clips_history...")
        cursor.execute("ALTER TABLE clips_history ADD COLUMN upload_link_ig TEXT")
    
    if 'management_id' not in columns:
        print("  [DB] Migrating: Adding management_id column to clips_history...")
        cursor.execute("ALTER TABLE clips_history ADD COLUMN management_id TEXT")
    
    # Themes table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS themes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            config_json TEXT,
            is_default INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Default theme if none exists
    cursor.execute("SELECT count(*) FROM themes")
    if cursor.fetchone()[0] == 0:
        default_config = {
            "titleColor": "#800000",
            "titleBgColor": "#FFFF00",
            "titleFontSize": 96,
            "titlePosition": "middle",
            "subtitleStyle": "popup",
            "subtitleColor": "#00FFFF",
            "subtitleBgColor": "#000000",
            "subtitleFontSize": 40,
            "subtitlePosition": "bottom",
            "cropMode": "auto_track",
            "hookLanguage": "en",
            "subtitleLanguage": "mixed",
            "whisperModel": "tiny",
            "voiceId": ""
        }
        import json
        cursor.execute("INSERT INTO themes (name, config_json, is_default) VALUES (?, ?, ?)", ("Default Viral", json.dumps(default_config), 1))

    # Discovery management tables
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS video_discovery (
            video_id TEXT PRIMARY KEY,
            title TEXT,
            last_discovered DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS discovered_segments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT,
            start_time FLOAT,
            duration FLOAT,
            score FLOAT,
            topic_summary TEXT,
            status TEXT DEFAULT 'pending', -- pending, clipped, uploaded_yt, uploaded_ig, failed
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (video_id) REFERENCES video_discovery(video_id)
        )
    ''')

    conn.commit()
    conn.close()

def add_clip(video_id, clip_filename, title, caption, upload_link=None, upload_link_ig=None, management_id=None):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO clips_history (video_id, clip_filename, title, caption, upload_link, upload_link_ig, management_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (video_id, clip_filename, title, caption, upload_link, upload_link_ig, management_id))
        conn.commit()
        return cursor.lastrowid
    except sqlite3.IntegrityError:
        # Already exists, update maybe?
        cursor.execute('''
            UPDATE clips_history SET title = ?, caption = ?, upload_link = ?, upload_link_ig = ?, management_id = ?
            WHERE clip_filename = ?
        ''', (title, caption, upload_link, upload_link_ig, management_id, clip_filename))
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

def add_account_set(management_id, yt_client_secret_path, yt_token_path, ig_username_var, ig_password_var):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO account_sets (management_id, yt_client_secret_path, yt_token_path, ig_username_var, ig_password_var)
        VALUES (?, ?, ?, ?, ?)
    ''', (management_id, yt_client_secret_path, yt_token_path, ig_username_var, ig_password_var))
    conn.commit()
    conn.close()

def get_account_sets():
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM account_sets ORDER BY created_at DESC')
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def get_account_set(management_id):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM account_sets WHERE management_id = ?', (management_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def delete_account_set(management_id):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM account_sets WHERE management_id = ?', (management_id,))
    conn.commit()
    conn.close()

def update_account_set_id(old_id, new_id):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        # Update account_sets (primary key)
        cursor.execute('UPDATE account_sets SET management_id = ? WHERE management_id = ?', (new_id, old_id))
        # Update clips_history
        cursor.execute('UPDATE clips_history SET management_id = ? WHERE management_id = ?', (new_id, old_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"DB Error renaming niche: {e}")
        conn.rollback()
        raise e
    finally:
        conn.close()

# ─────────────────────────────────────────────────────────────────────────────
# Theme Management
# ─────────────────────────────────────────────────────────────────────────────

def add_theme(name, config_dict, is_default=0):
    import json
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    if is_default:
        cursor.execute('UPDATE themes SET is_default = 0')
        
    # Check if exists by name
    cursor.execute('SELECT id FROM themes WHERE name = ?', (name,))
    row = cursor.fetchone()
    
    if row:
        theme_id = row[0]
        cursor.execute('''
            UPDATE themes SET config_json = ?, is_default = ? WHERE id = ?
        ''', (json.dumps(config_dict), is_default, theme_id))
    else:
        cursor.execute('''
            INSERT INTO themes (name, config_json, is_default)
            VALUES (?, ?, ?)
        ''', (name, json.dumps(config_dict), is_default))
        theme_id = cursor.lastrowid
        
    conn.commit()
    conn.close()
    return theme_id

def get_themes():
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM themes ORDER BY is_default DESC, name ASC')
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def get_theme(theme_id_or_name):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    if isinstance(theme_id_or_name, int) or (isinstance(theme_id_or_name, str) and theme_id_or_name.isdigit()):
        cursor.execute('SELECT * FROM themes WHERE id = ?', (theme_id_or_name,))
    else:
        cursor.execute('SELECT * FROM themes WHERE name = ?', (theme_id_or_name,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def delete_theme(theme_id):
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM themes WHERE id = ? AND is_default = 0', (theme_id,))
    conn.commit()
    conn.close()

# ─────────────────────────────────────────────────────────────────────────────
# Discovery Management
# ─────────────────────────────────────────────────────────────────────────────

def save_discovery_results(video_id, title, segments):
    """
    Save or update discovery results for a video.
    """
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT OR REPLACE INTO video_discovery (video_id, title, last_discovered) VALUES (?, ?, CURRENT_TIMESTAMP)", (video_id, title))
        
        # Fresh discovery: Clear old segments and add new ones
        cursor.execute("DELETE FROM discovered_segments WHERE video_id = ?", (video_id,))
        
        for seg in segments:
            cursor.execute('''
                INSERT INTO discovered_segments (video_id, start_time, duration, score, topic_summary)
                VALUES (?, ?, ?, ?, ?)
            ''', (video_id, seg.get('start'), seg.get('duration'), seg.get('score', 0.5), seg.get('topic_summary', '')))
        conn.commit()
    finally:
        conn.close()

def get_discovery_results(video_id):
    """
    Fetch cached discovery segments for a video.
    """
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, video_id, start_time AS start, duration, score, topic_summary, status, created_at 
        FROM discovered_segments 
        WHERE video_id = ? 
        ORDER BY score DESC, start_time ASC
    ''', (video_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def update_segment_status(segment_id, status):
    """
    Update the status of a specific segment (e.g. 'clipped').
    """
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('UPDATE discovered_segments SET status = ? WHERE id = ?', (status, segment_id))
    conn.commit()
    conn.close()

def delete_segment(segment_id):
    """
    Delete a specific discovery segment.
    """
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM discovered_segments WHERE id = ?', (segment_id,))
    conn.commit()
    conn.close()

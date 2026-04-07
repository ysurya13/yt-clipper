import os
import pathlib
from dotenv import load_dotenv, set_key, unset_key
from google_auth_oauthlib.flow import InstalledAppFlow
import google.auth.transport.requests
from .history_db import add_account_set, delete_account_set, get_account_set

TOKEN_DIR = pathlib.Path(__file__).parent.parent.resolve() / "tokens"
ENV_PATH = pathlib.Path(__file__).parent.parent.resolve() / ".env"

class AccountManager:
    @staticmethod
    def add_niche(management_id, ig_username, ig_password, client_secret_path=None):
        """
        Registers a new niche, saves IG credentials to .env, and moves client_secret.
        """
        os.makedirs(TOKEN_DIR, exist_ok=True)
        
        # 1. Handle Instagram Credentials in .env
        u_var = f"IG_VAR_{management_id.upper()}_USER"
        p_var = f"IG_VAR_{management_id.upper()}_PASS"
        
        set_key(str(ENV_PATH), u_var, ig_username)
        set_key(str(ENV_PATH), p_var, ig_password)
        
        # 2. Handle YouTube Client Secret
        secret_filename = None
        if client_secret_path and os.path.exists(client_secret_path):
            secret_filename = f"{management_id}_client_secret.json"
            target_path = TOKEN_DIR / secret_filename
            import shutil
            shutil.copy(client_secret_path, target_path)
        
        # 3. Update Database
        add_account_set(
            management_id=management_id,
            yt_client_secret_path=secret_filename,
            yt_token_path=None, # Not connected yet
            ig_username_var=u_var,
            ig_password_var=p_var
        )
        return True

    @staticmethod
    def connect_youtube(management_id):
        """
        Triggers OAuth flow for a specific niche.
        """
        account = get_account_set(management_id)
        if not account or not account['yt_client_secret_path']:
            raise Exception("Client secret not found for this niche.")
            
        secret_path = TOKEN_DIR / account['yt_client_secret_path']
        scopes = ["https://www.googleapis.com/auth/youtube.upload"]
        
        flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), scopes)
        creds = flow.run_local_server(port=0)
        
        token_filename = f"{management_id}_token.json"
        token_path = TOKEN_DIR / token_filename
        
        with open(token_path, 'w') as f:
            f.write(creds.to_json())
            
        # Update DB with token path
        add_account_set(
            management_id=management_id,
            yt_client_secret_path=account['yt_client_secret_path'],
            yt_token_path=token_filename,
            ig_username_var=account['ig_username_var'],
            ig_password_var=account['ig_password_var']
        )
        return True

    @staticmethod
    def clear_instagram_session(management_id):
        """
        Clears the cached Instagram session file for a specific niche.
        """
        session_file = TOKEN_DIR / f"{management_id}_instagram_session.json"
        if session_file.exists():
            session_file.unlink()
            return True
        return False

    @staticmethod
    def delete_niche(management_id):
        """
        Full cleanup: DB, Files, and .env.
        """
        account = get_account_set(management_id)
        if not account:
            return False
            
        # 1. Remove from .env
        unset_key(str(ENV_PATH), account['ig_username_var'])
        unset_key(str(ENV_PATH), account['ig_password_var'])
        
        # 2. Delete Files
        if account['yt_client_secret_path']:
            p = TOKEN_DIR / account['yt_client_secret_path']
            if p.exists(): p.unlink()
            
        if account['yt_token_path']:
            p = TOKEN_DIR / account['yt_token_path']
            if p.exists(): p.unlink()
            
        # 3. Delete from DB
        delete_account_set(management_id)
        return True

    @staticmethod
    def rename_niche(old_id, new_id):
        """
        Rename niche: updates DB, moves files, and updates .env.
        """
        from .history_db import get_account_set, update_account_set_id, add_account_set
        
        account = get_account_set(old_id)
        if not account:
            raise Exception("Niche not found.")
            
        # 1. Update Associated Files
        # Client Secret
        updated_secret_path = account['yt_client_secret_path']
        if account['yt_client_secret_path']:
            old_secret = TOKEN_DIR / account['yt_client_secret_path']
            new_secret_name = f"{new_id}_client_secret.json"
            new_secret = TOKEN_DIR / new_secret_name
            if old_secret.exists():
                os.rename(old_secret, new_secret)
            updated_secret_path = new_secret_name
            
        # Token
        updated_token_path = account['yt_token_path']
        if account['yt_token_path']:
            old_token = TOKEN_DIR / account['yt_token_path']
            new_token_name = f"{new_id}_token.json"
            new_token = TOKEN_DIR / new_token_name
            if old_token.exists():
                os.rename(old_token, new_token)
            updated_token_path = new_token_name
        
        # Instagram Session
        old_ig_session = TOKEN_DIR / f"{old_id}_instagram_session.json"
        new_ig_session = TOKEN_DIR / f"{new_id}_instagram_session.json"
        if old_ig_session.exists():
            os.rename(old_ig_session, new_ig_session)
            
        # 2. Update .env
        u_var_old = f"IG_VAR_{old_id.upper()}_USER"
        p_var_old = f"IG_VAR_{old_id.upper()}_PASS"
        u_var_new = f"IG_VAR_{new_id.upper()}_USER"
        p_var_new = f"IG_VAR_{new_id.upper()}_PASS"
        
        # Reload env to get latest values
        load_dotenv(str(ENV_PATH), override=True)
        ig_user = os.getenv(u_var_old)
        ig_pass = os.getenv(p_var_old)
        
        if ig_user:
            set_key(str(ENV_PATH), u_var_new, ig_user)
            unset_key(str(ENV_PATH), u_var_old)
        if ig_pass:
            set_key(str(ENV_PATH), p_var_new, ig_pass)
            unset_key(str(ENV_PATH), p_var_old)
            
        # 3. Update Database (ID renaming across tables)
        update_account_set_id(old_id, new_id)
        
        # 4. Final metadata update for the new record
        add_account_set(
            management_id=new_id,
            yt_client_secret_path=updated_secret_path,
            yt_token_path=updated_token_path,
            ig_username_var=u_var_new,
            ig_password_var=p_var_new
        )
        
        return True

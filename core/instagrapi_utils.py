import threading
from typing import Dict
from instagrapi import Client

class ChallengeManager:
    """
    Caches active instagrapi clients that are currently in a 'Challenge Required' state.
    This is necessary because the challenge resolution must occur on the SAME client instance.
    """
    def __init__(self):
        self._clients: Dict[str, Client] = {}
        self._lock = threading.Lock()

    def set_client(self, management_id: str, client: Client):
        with self._lock:
            self._clients[management_id] = client

    def get_client(self, management_id: str) -> Client:
        with self._lock:
            return self._clients.get(management_id)

    def remove_client(self, management_id: str):
        with self._lock:
            if management_id in self._clients:
                del self._clients[management_id]

# Singleton instance
challenge_manager = ChallengeManager()

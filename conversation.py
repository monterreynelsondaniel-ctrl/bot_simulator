from datetime import datetime
import threading
import json

_lock = threading.Lock()

class InMemoryConversationStore:
    def _init_(self):
        self._store = {}

    def get_state(self, phone):
        with _lock:
            entry = self._store.get(phone)
            if not entry:
                entry = {"state": "start", "temp_order": [], "started_at": datetime.utcnow()}
                self._store[phone] = entry
            return entry.copy()  # return a shallow copy to avoid external mutation

    def set_state(self, phone, state_dict):
        with _lock:
            # ensure started_at exists
            if "started_at" not in state_dict:
                state_dict["started_at"] = datetime.utcnow()
            # deep-copy JSON serializable parts if needed
            self._store[phone] = {
                "state": state_dict.get("state", "start"),
                "temp_order": list(state_dict.get("temp_order", [])),
                "started_at": state_dict.get("started_at", datetime.utcnow())
            }

    def reset_state(self, phone):
        with _lock:
            self._store.pop(phone, None)

# Factory so later we can swap to DB-backed store without touching app.py
_current_store = InMemoryConversationStore()

def get_store():
    return _current_store

def set_store(store):
    global _current_store
    _current_store = store
import json
import os
from pathlib import Path


def get_slot_path(saves_dir, slot):
    """Returns the JSON Path for a given 1-based save slot number."""
    return Path(saves_dir) / f"slot_{int(slot)}.json"


def has_save(save_path):
    """Returns True if a save file exists."""
    return Path(save_path).exists()


def save_game(save_path, save_data):
    """Safely writes a dictionary to a JSON file using a temp file swap."""
    path = Path(save_path)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(json.dumps(save_data, indent=2), encoding="utf-8")
        os.replace(tmp_path, path)
        return True
    except OSError as err:
        print(f"[Error] Could not save game to {path}: {err}")
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def load_game(save_path):
    """Loads and returns saved dictionary data, or None if missing/invalid."""
    path = Path(save_path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError) as err:
        print(f"[Error] Could not load save from {path}: {err}")
        return None


def delete_save(save_path):
    """Deletes a save file if it exists. Returns True on success."""
    path = Path(save_path)
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError as err:
        print(f"[Error] Could not delete save {path}: {err}")
        return False


def list_slots(saves_dir, num_slots=3):
    """Returns metadata dictionaries for slots 1..num_slots."""
    slots = []
    for slot in range(1, num_slots + 1):
        path = get_slot_path(saves_dir, slot)
        data = load_game(path)
        slots.append(
            {
                "slot": slot,
                "path": path,
                "exists": data is not None,
                "data": data,
            }
        )
    return slots


def format_playtime(seconds):
    """Formats elapsed seconds as MM:SS or Hh MMm."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes:02d}:{secs:02d}"
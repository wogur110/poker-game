"""Persistence: game save/resume and bookmarked hand histories (offline JSON)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


def data_dir() -> Path:
    """Per-user data dir that also works from a frozen (PyInstaller) build."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    d = base / "PokerNight"
    (d / "hands").mkdir(parents=True, exist_ok=True)
    return d


SAVE_FILE = "savegame.json"


def save_game(game) -> Path:
    path = data_dir() / SAVE_FILE
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(game.to_dict(), f)
    tmp.replace(path)
    return path


def load_game():
    from .game import Game
    path = data_dir() / SAVE_FILE
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return Game.from_dict(json.load(f))
    except Exception:
        return None


def has_save() -> bool:
    return (data_dir() / SAVE_FILE).exists()


def delete_save():
    path = data_dir() / SAVE_FILE
    if path.exists():
        path.unlink()


# ----------------------------------------------------------- hand bookmarks

def save_hand(record: list[dict], meta: dict) -> Path:
    """Persist one bookmarked hand. meta: hand_no, hero_cards, winners, pot..."""
    ts = time.strftime("%Y%m%d_%H%M%S")
    path = data_dir() / "hands" / f"hand_{ts}_{meta.get('hand_no', 0)}.json"
    doc = {"version": 1, "saved_at": time.time(), "meta": meta, "events": record}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    return path


def list_hands() -> list[dict]:
    """Return saved hands, newest first: {path, meta, saved_at}."""
    out = []
    for p in sorted((data_dir() / "hands").glob("hand_*.json"), reverse=True):
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            out.append({"path": p, "meta": doc.get("meta", {}),
                        "saved_at": doc.get("saved_at", 0)})
        except Exception:
            continue
    return out


def load_hand(path) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def delete_hand(path):
    Path(path).unlink(missing_ok=True)


# -------------------------------------------------------------- study stats

STUDY_FILE = "study_stats.json"
DEFAULT_STUDY_STATS: dict = {"categories": {}, "best_streak": 0}


def load_study_stats() -> dict:
    path = data_dir() / STUDY_FILE
    stats = json.loads(json.dumps(DEFAULT_STUDY_STATS))  # deep copy of defaults
    try:
        with open(path, encoding="utf-8") as f:
            stats |= json.load(f)
    except Exception:
        pass
    stats.setdefault("categories", {})
    return stats


def save_study_stats(stats: dict):
    with open(data_dir() / STUDY_FILE, "w", encoding="utf-8") as f:
        json.dump(stats, f)


def record_study_result(category: str, correct: bool, streak: int = 0) -> dict:
    """Add one answered spot to the persistent study stats."""
    stats = load_study_stats()
    cat = stats["categories"].setdefault(category, {"asked": 0, "correct": 0})
    cat["asked"] += 1
    cat["correct"] += int(correct)
    stats["best_streak"] = max(stats.get("best_streak", 0), streak)
    save_study_stats(stats)
    return stats


# ----------------------------------------------------------------- settings

SETTINGS_FILE = "settings.json"
DEFAULT_SETTINGS = {"sound": True}


def load_settings() -> dict:
    path = data_dir() / SETTINGS_FILE
    try:
        with open(path, encoding="utf-8") as f:
            s = DEFAULT_SETTINGS | json.load(f)
            return s
    except Exception:
        return dict(DEFAULT_SETTINGS)


def save_settings(settings: dict):
    with open(data_dir() / SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f)

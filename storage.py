import json
import os
import time
from config import logger

ADMINS_FILE = "admins.json"
HASHTAGS_FILE = "hashtags.json"

if not os.path.exists(ADMINS_FILE):
    raise FileNotFoundError(f"{ADMINS_FILE} не найден")
if not os.path.exists(HASHTAGS_FILE):
    raise FileNotFoundError(f"{HASHTAGS_FILE} не найден")

# Временные метки файлов для hot-reload
last_admins_mtime = os.path.getmtime(ADMINS_FILE)
last_hashtags_mtime = os.path.getmtime(HASHTAGS_FILE)
last_check_time = time.time()

def load_admins():
    with open(ADMINS_FILE, "r", encoding="utf-8") as f:
        admins = json.load(f)
    logger.info("Загружено %d администраторов", len(admins))
    return admins

def save_admins(admin_list):
    with open(ADMINS_FILE, "w", encoding="utf-8") as f:
        json.dump(admin_list, f, ensure_ascii=False, indent=2)

def load_hashtags():
    with open(HASHTAGS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    logger.info("Хештеги загружены: %d групп", len(data))
    return data

def save_hashtags(data):
    with open(HASHTAGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def _update_mtimes():
    """Обновляет метки времени последнего изменения файлов конфигурации."""
    global last_admins_mtime, last_hashtags_mtime
    if os.path.exists(ADMINS_FILE):
        last_admins_mtime = os.path.getmtime(ADMINS_FILE)
    if os.path.exists(HASHTAGS_FILE):
        last_hashtags_mtime = os.path.getmtime(HASHTAGS_FILE)

def check_and_reload_configs(admins_list, hashtags_dict):
    global last_admins_mtime, last_hashtags_mtime, last_check_time
    from config import RELOAD_CHECK_INTERVAL
    now = time.time()
    if now - last_check_time < RELOAD_CHECK_INTERVAL:
        return
    last_check_time = now
    reload_needed = False
    if os.path.getmtime(ADMINS_FILE) > last_admins_mtime:
        reload_needed = True
    if os.path.getmtime(HASHTAGS_FILE) > last_hashtags_mtime:
        reload_needed = True
    if reload_needed:
        logger.info("Обнаружены изменения файлов, перезагружаем...")
        new_admins = load_admins()
        new_hashtags = load_hashtags()
        admins_list[:] = new_admins
        hashtags_dict.clear()
        hashtags_dict.update(new_hashtags)
        _update_mtimes()
        logger.info("Готово. Админов: %d, хештегов: %d", len(admins_list), len(hashtags_dict))
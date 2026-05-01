import re
import json
import os
import logging
import time
import vk_api
from dotenv import load_dotenv
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.utils import get_random_id
from vk_api.exceptions import VkApiError

# ---------- НАСТРОЙКА ЛОГИРОВАНИЯ ----------
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

load_dotenv()

# ===== НАСТРОЙКИ (из .env) =====
GROUP_ID = int(os.getenv("GROUP_ID"))
GROUP_TOKEN = os.getenv("GROUP_TOKEN")
RELOAD_CHECK_INTERVAL = int(os.getenv("RELOAD_CHECK_INTERVAL", "30"))

if not GROUP_ID or not GROUP_TOKEN:
    logger.critical("GROUP_ID и GROUP_TOKEN должны быть заданы в .env файле")
    raise ValueError("GROUP_ID и GROUP_TOKEN не найдены в переменных окружения")

ADMINS_FILE = "admins.json"
HASHTAGS_FILE = "hashtags.json"

# ===== ПРОВЕРКА ФАЙЛОВ ПРИ СТАРТЕ =====
if not os.path.exists(ADMINS_FILE):
    raise FileNotFoundError(f"Файл администраторов {ADMINS_FILE} не найден. Создайте его со списком ID.")
if not os.path.exists(HASHTAGS_FILE):
    raise FileNotFoundError(f"Файл хештегов {HASHTAGS_FILE} не найден. Создайте его с привязками.")

# ===== ВРЕМЯ ПОСЛЕДНЕГО ИЗМЕНЕНИЯ ФАЙЛОВ (для hot-reload) =====
last_admins_mtime = os.path.getmtime(ADMINS_FILE)
last_hashtags_mtime = os.path.getmtime(HASHTAGS_FILE)
last_check_time = time.time()

# ===== ЗАГРУЗКА АДМИНИСТРАТОРОВ =====
def load_admins():
    with open(ADMINS_FILE, "r", encoding="utf-8") as f:
        admins = json.load(f)
    logger.info(f"Загружено {len(admins)} администраторов")
    return admins

def save_admins(admin_list):
    with open(ADMINS_FILE, "w", encoding="utf-8") as f:
        json.dump(admin_list, f, ensure_ascii=False, indent=2)

ADMIN_IDS = load_admins()
logger.debug("Текущий список администраторов: %s", ADMIN_IDS)

# ===== РАБОТА С ХЕШТЕГАМИ =====
def load_hashtags():
    with open(HASHTAGS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Приводим все ключи к нижнему регистру
    normalized = {tag.lower(): users for tag, users in data.items()}
    logger.info("Хештеги загружены и нормализованы: %d групп (ключи: %s)", len(normalized), list(normalized.keys()))
    return normalized

def save_hashtags(data):
    with open(HASHTAGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

hashtags = load_hashtags()

# ===== ОТПРАВКА УВЕДОМЛЕНИЯ АДМИНУ =====
def notify_admin(message):
    if ADMIN_IDS:
        try:
            vk.messages.send(
                user_id=ADMIN_IDS[0],
                random_id=get_random_id(),
                message=message
            )
            logger.info("Уведомление отправлено администратору %s", ADMIN_IDS[0])
        except Exception as e:
            logger.error("Не удалось отправить уведомление админу: %s", e)

# ===== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ =====
def extract_mentions(text):
    mentions = []
    pattern = re.findall(r'\[id(\d+)\|([^\]]+)\]', text)
    pattern2 = re.findall(r'@id(\d+)\s*\(([^)]+)\)', text)
    for user_id, name in pattern + pattern2:
        mentions.append({"id": int(user_id), "name": name})
    return mentions

def send_message(peer_id, text, reply_to=None):
    try:
        kwargs = {
            "peer_id": peer_id,
            "random_id": get_random_id(),
            "message": text,
        }
        if reply_to:
            kwargs["reply_to"] = reply_to
        vk.messages.send(**kwargs)
        logger.info("Сообщение отправлено (reply_to=%s): %s", reply_to, text[:80])
    except Exception as e:
        logger.error("Ошибка при отправке сообщения в чат %s: %s", peer_id, e, exc_info=True)

# ===== КОМАНДЫ ДЛЯ ЛИЧНЫХ СООБЩЕНИЙ (только админы) =====
def handle_admin_commands(from_id, peer_id, text, message_id):
    if from_id not in ADMIN_IDS:
        logger.info("Попытка команды от неадмина (id=%s): %s", from_id, text[:50])
        return False

    # /reload
    if text.strip().lower() == "/reload":
        reload_configs()
        send_message(peer_id, "✅ Конфигурация перезагружена.")
        return True

    cmd_match = re.match(r'/(add|remove|list)\s+(#\w+)\s*(.*)', text, re.IGNORECASE)
    if not cmd_match:
        return False

    action = cmd_match.group(1).lower()
    tag = cmd_match.group(2).lower()
    rest = cmd_match.group(3).strip()
    logger.debug("Команда от админа %s: %s %s", from_id, action, tag)

    if action == "list":
        if tag in hashtags and hashtags[tag]:
            names = "\n".join(f"• @id{u['id']} ({u['name']})" for u in hashtags[tag])
            response = f"📋 Участники {tag}:\n{names}"
        else:
            response = f"ℹ️ Хештег {tag} пуст или не существует"
        send_message(peer_id, response)
        return True

    mentions = extract_mentions(rest)
    if not mentions:
        send_message(peer_id, "❌ Укажите хотя бы одно упоминание пользователя (вставкой ссылки через @)")
        return True

    if action == "add":
        if tag not in hashtags:
            hashtags[tag] = []
        added = []
        for m in mentions:
            if not any(u["id"] == m["id"] for u in hashtags[tag]):
                hashtags[tag].append(m)
                added.append(m["name"])
        if added:
            save_hashtags(hashtags)
            logger.info("Админ %s добавил к %s: %s", from_id, tag, ", ".join(added))
            send_message(peer_id, f"✅ Добавлены к {tag}: {', '.join(added)}")
        else:
            send_message(peer_id, "🤷 Все уже были в списке")
        return True

    if action == "remove":
        if tag not in hashtags:
            send_message(peer_id, f"❌ Хештег {tag} не найден")
            return True
        removed = []
        for m in mentions:
            before = len(hashtags[tag])
            hashtags[tag] = [u for u in hashtags[tag] if u["id"] != m["id"]]
            if len(hashtags[tag]) < before:
                removed.append(m["name"])
        if removed:
            save_hashtags(hashtags)
            logger.info("Админ %s удалил из %s: %s", from_id, tag, ", ".join(removed))
            send_message(peer_id, f"🗑 Удалены из {tag}: {', '.join(removed)}")
        else:
            send_message(peer_id, "🤷 Никого не удалили (не найдены)")
        return True

    return False

# ===== ГОРЯЧАЯ ПЕРЕЗАГРУЗКА КОНФИГУРАЦИИ =====
def reload_configs():
    global ADMIN_IDS, hashtags, last_admins_mtime, last_hashtags_mtime
    logger.info("Запущена перезагрузка конфигурации...")
    try:
        new_admins = load_admins()
        new_hashtags = load_hashtags()
        ADMIN_IDS[:] = new_admins
        hashtags.clear()
        hashtags.update(new_hashtags)
        if os.path.exists(ADMINS_FILE):
            last_admins_mtime = os.path.getmtime(ADMINS_FILE)
        if os.path.exists(HASHTAGS_FILE):
            last_hashtags_mtime = os.path.getmtime(HASHTAGS_FILE)
        logger.info("Конфигурация обновлена. Админов: %d, Хештегов: %d", len(ADMIN_IDS), len(hashtags))
    except Exception as e:
        logger.error("Ошибка перезагрузки: %s", e, exc_info=True)
        raise

def check_and_reload_configs():
    global last_admins_mtime, last_hashtags_mtime, last_check_time
    now = time.time()
    if now - last_check_time < RELOAD_CHECK_INTERVAL:
        return
    last_check_time = now

    reload_needed = False
    if os.path.exists(ADMINS_FILE):
        mtime = os.path.getmtime(ADMINS_FILE)
        if mtime > last_admins_mtime:
            logger.info("admins.json изменён")
            reload_needed = True
    if os.path.exists(HASHTAGS_FILE):
        mtime = os.path.getmtime(HASHTAGS_FILE)
        if mtime > last_hashtags_mtime:
            logger.info("hashtags.json изменён")
            reload_needed = True

    if reload_needed:
        reload_configs()

# ===== РЕАКЦИЯ НА ХЕШТЕГИ В БЕСЕДЕ =====
def handle_group_hashtags(from_id, peer_id, text, message_id):
    found_tags = re.findall(r'#\w+', text.lower())
    logger.debug("Найдены теги: %s", found_tags)
    if not found_tags:
        return
    users_to_ping = {}
    for tag in found_tags:
        if tag in hashtags:
            for user in hashtags[tag]:
                users_to_ping[user["id"]] = user
    if users_to_ping:
        mentions = " ".join(f"@id{u['id']} ({u['name']})" for u in users_to_ping.values())
        logger.info("Хештеги %s в беседе %s от %s -> тегаем: %s", found_tags, peer_id, from_id,
                    ", ".join(u["name"] for u in users_to_ping.values()))
        send_message(peer_id, f"🔔 Запрос на {found_tags}\n{mentions}", reply_to=message_id)

# ===== ПЕРЕПОДКЛЮЧЕНИЕ LONG POLL =====
def create_longpoll():
    vk_session = vk_api.VkApi(token=GROUP_TOKEN)
    vk = vk_session.get_api()
    longpoll = VkBotLongPoll(vk_session, group_id=GROUP_ID)
    return vk_session, vk, longpoll

# ===== ОСНОВНОЙ ЦИКЛ =====
def main():
    global vk
    vk_session, vk, longpoll = create_longpoll()
    logger.info("Бот инициализирован. Жду сообщений...")

    while True:
        try:
            for event in longpoll.listen():
                try:
                    check_and_reload_configs()

                    if event.type == VkBotEventType.MESSAGE_NEW:
                        msg = event.object.message
                        logger.info("Получено событие MESSAGE_NEW: peer_id=%s, from_id=%s, text=%s...", msg.get("peer_id"), msg.get("from_id"), msg.get("text", "")[:50])
                        text = msg.get("text", "")
                        peer_id = msg.get("peer_id")
                        from_id = msg.get("from_id")
                        message_id = msg.get("id")

                        if from_id < 0:
                            continue

                        if peer_id < 2000000000:          # ЛС
                            if handle_admin_commands(from_id, peer_id, text, message_id):
                                continue
                        else:                             # Беседа
                            handle_group_hashtags(from_id, peer_id, text, message_id)

                except Exception as e:
                    logger.error("Ошибка обработки события: %s", e, exc_info=True)

        except VkApiError as api_err:
            logger.error("Ошибка VK API: %s", api_err)
            if "Permission" in str(api_err) or "Access denied" in str(api_err):
                logger.critical("Нет прав доступа. Остановка.")
                notify_admin("❌ Бот остановлен: ошибка доступа VK API.")
                raise
            logger.info("Переподключение через 5 сек...")
            notify_admin("⚠️ Ошибка VK API. Переподключение через 5 сек.")
            time.sleep(5)
            try:
                vk_session, vk, longpoll = create_longpoll()
                logger.info("Переподключение успешно.")
            except Exception as re_er:
                logger.critical("Не удалось переподключиться: %s", re_er)
                notify_admin("❌ Бот не смог переподключиться.")
                raise

        except Exception as e:
            logger.error("Критическая ошибка Long Poll: %s", e)
            notify_admin(f"⚠️ Ошибка Long Poll: {e}. Переподключение через 5 сек.")
            time.sleep(5)
            try:
                vk_session, vk, longpoll = create_longpoll()
                logger.info("Переподключение успешно.")
            except Exception as re_er:
                logger.critical("Не удалось переподключиться: %s", re_er)
                notify_admin("❌ Бот остановлен.")
                raise

if __name__ == "__main__":
    main()
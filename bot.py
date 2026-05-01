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
    raise FileNotFoundError(f"Файл администраторов {ADMINS_FILE} не найден.")
if not os.path.exists(HASHTAGS_FILE):
    raise FileNotFoundError(f"Файл хештегов {HASHTAGS_FILE} не найден.")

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

# ===== РАБОТА С ХЕШТЕГАМИ =====
def load_hashtags():
    with open(HASHTAGS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    logger.info("Хештеги загружены: %d групп", len(data))
    return data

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
        except Exception as e:
            logger.error("Не удалось отправить уведомление админу: %s", e)

# ===== ОТПРАВКА СООБЩЕНИЙ =====
def send_message(peer_id, text, reply_to=None):
    try:
        kwargs = {
            "peer_id": peer_id,
            "random_id": get_random_id(),
            "message": text,
        }
        
        if reply_to and int(reply_to) > 0:
            # Для личных сообщений (peer_id < 2e9) используем reply_to
            if peer_id < 2000000000:
                kwargs["reply_to"] = reply_to
            else:
                # Для бесед используем forward с is_reply
                kwargs["forward"] = json.dumps({
                    "peer_id": peer_id,
                    "conversation_message_ids": [reply_to],
                    "is_reply": True
                })
                
        vk.messages.send(**kwargs)
        logger.info("Отправлено в %s (reply_to=%s): %s", peer_id, reply_to, text[:100])
    except Exception as e:
        logger.error("Ошибка при отправке: %s", e, exc_info=True)

# ===== ФОРМИРОВАНИЕ УПОМИНАНИЯ =====
def format_mention(user):
    uid = str(user["id"])
    name = user["name"]
    if uid.isdigit():
        return f"@id{uid} ({name})"
    else:
        return f"@{uid} ({name})"

# ===== КОМАНДЫ (только в ЛС, только админы) =====
def handle_admin_commands(from_id, peer_id, text, message_id):
    if from_id not in ADMIN_IDS:
        logger.info("Отказ в команде: пользователь id=%s не админ", from_id)
        return False

    logger.debug("Обрабатываю команду от %s: %s", from_id, text.strip())

    # /reload
    if text.strip().lower() == "/reload":
        reload_configs()
        send_message(peer_id, "✅ Конфигурация перезагружена.")
        return True

    # /update старый_ID новый_ID
    update_match = re.match(r'^/update\s+(?P<old>[a-zA-Z0-9_.]{5,32})\s+(?P<new>[a-zA-Z0-9_.]{5,32})\s*$', text)
    if update_match:
        old_id = update_match.group("old")
        new_id = update_match.group("new")
        updated_count = 0
        for tag, users in hashtags.items():
            for user in users:
                if str(user["id"]) == old_id:
                    user["id"] = new_id
                    updated_count += 1
        if updated_count > 0:
            save_hashtags(hashtags)
            logger.info("Админ %s обновил ID %s -> %s в %d хештегах", from_id, old_id, new_id, updated_count)
            send_message(peer_id, f"✅ ID обновлён: {old_id} → {new_id} (затронуто {updated_count} хештегов)")
        else:
            send_message(peer_id, f"ℹ️ Пользователь с ID {old_id} не найден ни в одном хештеге")
        return True

    # /list #тег
    list_match = re.match(r'^/list\s+(#\w+)\s*$', text, re.IGNORECASE)
    if list_match:
        tag = list_match.group(1).lower()
        if tag in hashtags and hashtags[tag]:
            names = "\n".join(f"• {format_mention(u)}" for u in hashtags[tag])
            response = f"📋 Участники {tag}:\n{names}"
        else:
            response = f"ℹ️ Хештег {tag} пуст или не существует"
        send_message(peer_id, response)
        return True

    # /add или /remove
    cmd_match = re.match(r'^/(add|remove)\s+(#\w+)\s+([a-zA-Z0-9_.]{5,32})\s*(.*)', text, re.IGNORECASE)
    if cmd_match:
        action = cmd_match.group(1).lower()
        tag = cmd_match.group(2).lower()
        user_id = cmd_match.group(3).strip()
        user_name = cmd_match.group(4).strip()

        if action == "add":
            if not user_name:
                send_message(peer_id, "❌ Укажите имя. Пример: /add #ок username Иван Петров")
                return True
            if tag not in hashtags:
                hashtags[tag] = []
            if any(str(u["id"]) == user_id for u in hashtags[tag]):
                send_message(peer_id, f"ℹ️ Пользователь с ID {user_id} уже в {tag}")
                return True
            hashtags[tag].append({"id": user_id, "name": user_name})
            save_hashtags(hashtags)
            logger.info("Админ %s добавил в %s: %s (id=%s)", from_id, tag, user_name, user_id)
            send_message(peer_id, f"✅ Добавлен в {tag}: {user_name} ({user_id})")
            return True

        if action == "remove":
            if tag not in hashtags:
                send_message(peer_id, f"❌ Хештег {tag} не найден")
                return True
            before = len(hashtags[tag])
            hashtags[tag] = [u for u in hashtags[tag] if str(u["id"]) != user_id]
            if len(hashtags[tag]) < before:
                save_hashtags(hashtags)
                logger.info("Админ %s удалил из %s пользователя с ID %s", from_id, tag, user_id)
                send_message(peer_id, f"🗑 Удалён из {tag} пользователь с ID {user_id}")
            else:
                send_message(peer_id, f"ℹ️ Пользователь с ID {user_id} не найден в {tag}")
            return True

    # Если команда не распознана
    logger.info("Неизвестная команда от %s: %s", from_id, text.strip())
    send_message(peer_id, "⚠️ Неизвестная команда. Доступные: /add, /remove, /list, /update, /reload")
    return True   # всё равно считаем обработанным, чтобы не отвечать повторно

# ===== ГОРЯЧАЯ ПЕРЕЗАГРУЗКА =====
def reload_configs():
    global ADMIN_IDS, hashtags, last_admins_mtime, last_hashtags_mtime
    logger.info("Перезагрузка конфигурации...")
    try:
        new_admins = load_admins()
        new_hashtags = load_hashtags()
        ADMIN_IDS[:] = new_admins
        hashtags.clear()
        hashtags.update(new_hashtags)
        last_admins_mtime = os.path.getmtime(ADMINS_FILE)
        last_hashtags_mtime = os.path.getmtime(HASHTAGS_FILE)
        logger.info("Готово. Админов: %d, хештегов: %d", len(ADMIN_IDS), len(hashtags))
    except Exception as e:
        logger.error("Ошибка перезагрузки: %s", e, exc_info=True)

def check_and_reload_configs():
    global last_admins_mtime, last_hashtags_mtime, last_check_time
    now = time.time()
    if now - last_check_time < RELOAD_CHECK_INTERVAL:
        return
    last_check_time = now
    reload_needed = False
    if os.path.exists(ADMINS_FILE):
        if os.path.getmtime(ADMINS_FILE) > last_admins_mtime:
            reload_needed = True
    if os.path.exists(HASHTAGS_FILE):
        if os.path.getmtime(HASHTAGS_FILE) > last_hashtags_mtime:
            reload_needed = True
    if reload_needed:
        reload_configs()

# ===== РЕАКЦИЯ НА ХЕШТЕГИ В БЕСЕДЕ =====
def handle_group_hashtags(from_id, peer_id, text, message_id):
    found_tags = re.findall(r'#\w+', text.lower())
    if not found_tags:
        return

    users_to_ping = {}
    for tag in found_tags:
        if tag in hashtags:
            for user in hashtags[tag]:
                users_to_ping[str(user["id"])] = user

    if users_to_ping:
        mentions = " ".join(format_mention(u) for u in users_to_ping.values())
        logger.info("Хештеги %s -> упоминания: %s (reply_to=%s, type=%s)",
            found_tags, [u["name"] for u in users_to_ping.values()],
            message_id, type(message_id))
        send_message(peer_id, f"🔔 Запрос на {found_tags}\n{mentions}", reply_to=message_id)

# ===== ПЕРЕПОДКЛЮЧЕНИЕ =====
def create_longpoll():
    vk_session = vk_api.VkApi(token=GROUP_TOKEN)
    vk = vk_session.get_api()
    return vk_session, vk, VkBotLongPoll(vk_session, group_id=GROUP_ID)

def main():
    global vk
    vk_session, vk, longpoll = create_longpoll()
    logger.info("Бот запущен. Ожидание...")
    while True:
        try:
            for event in longpoll.listen():
                try:
                    check_and_reload_configs()
                    if event.type == VkBotEventType.MESSAGE_NEW:
                        msg = event.object.message
                        text = msg.get("text", "")
                        peer_id = msg.get("peer_id")
                        from_id = msg.get("from_id")

                        # Правильно выбираем идентификатор сообщения для ответа
                        if peer_id < 2000000000:            # Личные сообщения
                            message_id = msg.get("id")
                        else:                               # Беседа
                            message_id = msg.get("conversation_message_id")

                        logger.debug("Получено сообщение: text='%s', peer_id=%s, message_id=%s",
                                     text, peer_id, message_id)

                        if from_id < 0:
                            continue

                        if peer_id < 2000000000:        # ЛС
                            if handle_admin_commands(from_id, peer_id, text, message_id):
                                continue
                        else:                           # Беседа
                            handle_group_hashtags(from_id, peer_id, text, message_id)

                except Exception as e:
                    logger.error("Ошибка в событии: %s", e, exc_info=True)
        except VkApiError as api_err:
            logger.error("VK API: %s", api_err)
            if "Permission" in str(api_err) or "Access denied" in str(api_err):
                logger.critical("Нет прав. Завершение.")
                notify_admin("❌ Бот остановлен (нет прав).")
                raise
            time.sleep(5)
            vk_session, vk, longpoll = create_longpoll()
            logger.info("Переподключено после VK API ошибки.")
        except Exception as e:
            logger.error("LongPoll упал: %s", e)
            notify_admin(f"⚠️ LongPoll ошибка: {e}")
            time.sleep(5)
            try:
                vk_session, vk, longpoll = create_longpoll()
                logger.info("Переподключено.")
            except Exception as re_er:
                logger.critical("Не могу переподключиться: %s", re_er)
                notify_admin("❌ Бот остановлен.")
                raise

if __name__ == "__main__":
    main()
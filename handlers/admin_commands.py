import re
from config import logger
from vk_utils import send_message
from storage import save_hashtags, load_admins, load_hashtags, _update_mtimes

def format_mention(user):
    uid = str(user["id"])
    name = user["name"]
    if uid.isdigit():
        return f"@id{uid} ({name})"
    else:
        return f"@{uid} ({name})"

def handle_admin_commands(from_id, peer_id, text, message_id, hashtags, admin_ids, vk):
    if from_id not in admin_ids:
        logger.info("Отказ в команде: пользователь id=%s не админ", from_id)
        return False

    logger.debug("Обрабатываю команду от %s: %s", from_id, text.strip())

    # /reload
    if text.strip().lower() == "/reload":
        new_admins = load_admins()
        new_hashtags = load_hashtags()
        admin_ids[:] = new_admins
        hashtags.clear()
        hashtags.update(new_hashtags)
        _update_mtimes()
        send_message(vk, peer_id, "✅ Конфигурация перезагружена.")
        return True

    # /update старый_ID новый_ID
    update_match = re.match(r'^/update\s+(?P<old>[a-zA-Z0-9_.]{5,32})\s+(?P<new>[a-zA-Z0-9_.]{5,32})\s*$', text)
    if update_match:
        old_id = update_match.group("old")
        new_id = update_match.group("new")
        updated_count = 0
        for users in hashtags.values():
            for user in users:
                if str(user["id"]) == old_id:
                    user["id"] = new_id
                    updated_count += 1
        if updated_count > 0:
            save_hashtags(hashtags)
            logger.info("Админ %s обновил ID %s -> %s в %d хештегах", from_id, old_id, new_id, updated_count)
            send_message(vk, peer_id, f"✅ ID обновлён: {old_id} → {new_id} (затронуто {updated_count} хештегов)")
        else:
            send_message(vk, peer_id, f"ℹ️ Пользователь с ID {old_id} не найден ни в одном хештеге")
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
        send_message(vk, peer_id, response)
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
                send_message(vk, peer_id, "❌ Укажите имя. Пример: /add #ок username Иван Петров")
                return True
            if tag not in hashtags:
                hashtags[tag] = []
            if any(str(u["id"]) == user_id for u in hashtags[tag]):
                send_message(vk, peer_id, f"ℹ️ Пользователь с ID {user_id} уже в {tag}")
                return True
            hashtags[tag].append({"id": user_id, "name": user_name})
            save_hashtags(hashtags)
            logger.info("Админ %s добавил в %s: %s (id=%s)", from_id, tag, user_name, user_id)
            send_message(vk, peer_id, f"✅ Добавлен в {tag}: {user_name} ({user_id})")
            return True

        if action == "remove":
            if tag not in hashtags:
                send_message(vk, peer_id, f"❌ Хештег {tag} не найден")
                return True
            before = len(hashtags[tag])
            hashtags[tag] = [u for u in hashtags[tag] if str(u["id"]) != user_id]
            if len(hashtags[tag]) < before:
                save_hashtags(hashtags)
                logger.info("Админ %s удалил из %s пользователя с ID %s", from_id, tag, user_id)
                send_message(vk, peer_id, f"🗑 Удалён из {tag} пользователь с ID {user_id}")
            else:
                send_message(vk, peer_id, f"ℹ️ Пользователь с ID {user_id} не найден в {tag}")
            return True

    # Если команда не распознана
    logger.info("Неизвестная команда от %s: %s", from_id, text.strip())
    send_message(vk, peer_id, "⚠️ Неизвестная команда. Доступные: /add, /remove, /list, /update, /reload")
    return True
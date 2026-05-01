import re
from config import logger
from vk_utils import send_message
from handlers.admin_commands import format_mention

def handle_group_hashtags(from_id, peer_id, text, message_id, hashtags, vk):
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
        send_message(vk, peer_id, f"🔔 Запрос на {found_tags}\n{mentions}", reply_to=message_id)
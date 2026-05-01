import json
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll
from vk_api.utils import get_random_id
from config import GROUP_TOKEN, GROUP_ID, logger

def create_longpoll():
    vk_session = vk_api.VkApi(token=GROUP_TOKEN)
    vk = vk_session.get_api()
    longpoll = VkBotLongPoll(vk_session, group_id=GROUP_ID)
    return vk_session, vk, longpoll

def send_message(vk, peer_id, text, reply_to=None):
    try:
        kwargs = {
            "peer_id": peer_id,
            "random_id": get_random_id(),
            "message": text,
        }
        if reply_to and int(reply_to) > 0:
            if peer_id < 2000000000:       # личные сообщения
                kwargs["reply_to"] = reply_to
            else:                          # беседа
                kwargs["forward"] = json.dumps({
                    "peer_id": peer_id,
                    "conversation_message_ids": [reply_to],
                    "is_reply": True
                })
        vk.messages.send(**kwargs)
        logger.info("Отправлено в %s (reply_to=%s): %s", peer_id, reply_to, text[:100])
    except Exception as e:
        logger.error("Ошибка при отправке: %s", e, exc_info=True)

def notify_admin(vk, admin_id, message):
    try:
        if admin_id:
            send_message(vk, admin_id, message)
    except Exception as e:
        logger.error("Не удалось уведомить администратора: %s", e)
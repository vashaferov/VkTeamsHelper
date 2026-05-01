import time
from vk_api.exceptions import VkApiError
from vk_api.bot_longpoll import VkBotEventType
from config import logger
from vk_utils import create_longpoll, notify_admin
from storage import load_admins, load_hashtags, check_and_reload_configs
from handlers.admin_commands import handle_admin_commands
from handlers.hashtags import handle_group_hashtags

def main():
    admins = load_admins()
    hashtags = load_hashtags()

    vk_session, vk, longpoll = create_longpoll()
    logger.info("Бот запущен. Ожидание...")

    while True:
        try:
            for event in longpoll.listen():
                try:
                    # Горячая перезагрузка при изменении файлов
                    check_and_reload_configs(admins, hashtags)

                    if event.type == VkBotEventType.MESSAGE_NEW:
                        msg = event.object.message
                        text = msg.get("text", "")
                        peer_id = msg.get("peer_id")
                        from_id = msg.get("from_id")

                        # Идентификатор сообщения для ответа
                        if peer_id < 2000000000:
                            message_id = msg.get("id")
                        else:
                            message_id = msg.get("conversation_message_id")

                        logger.debug("Получено сообщение: text='%s', peer_id=%s, message_id=%s",
                                     text, peer_id, message_id)

                        if from_id < 0:
                            continue

                        if peer_id < 2000000000:        # Личные сообщения
                            if handle_admin_commands(from_id, peer_id, text, message_id, hashtags, admins, vk):
                                continue
                        else:                           # Беседа
                            handle_group_hashtags(from_id, peer_id, text, message_id, hashtags, vk)

                except Exception as e:
                    logger.error("Ошибка в событии: %s", e, exc_info=True)

        except VkApiError as api_err:
            logger.error("VK API: %s", api_err)
            if "Permission" in str(api_err) or "Access denied" in str(api_err):
                logger.critical("Нет прав. Завершение.")
                notify_admin(vk, admins[0] if admins else None, "❌ Бот остановлен (нет прав).")
                raise
            time.sleep(5)
            vk_session, vk, longpoll = create_longpoll()
            logger.info("Переподключено после VK API ошибки.")
        except Exception as e:
            logger.error("LongPoll упал: %s", e)
            if admins:
                notify_admin(vk, admins[0], f"⚠️ LongPoll ошибка: {e}")
            time.sleep(5)
            try:
                vk_session, vk, longpoll = create_longpoll()
                logger.info("Переподключено.")
            except Exception as re_er:
                logger.critical("Не могу переподключиться: %s", re_er)
                if admins:
                    notify_admin(vk, admins[0], "❌ Бот остановлен.")
                raise

if __name__ == "__main__":
    main()
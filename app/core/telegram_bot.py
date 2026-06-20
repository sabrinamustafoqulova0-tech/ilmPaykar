"""
Telegram Bot handlers and initialization.
"""

import logging
from typing import Optional
from contextlib import asynccontextmanager

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

from app.core.config import settings
from app.core.database import async_session_maker
from app.services.telegram_service import TelegramService

logger = logging.getLogger(__name__)

# Bot application instance
bot_app: Optional[Application] = None


@asynccontextmanager
async def get_telegram_service():
    """Get TelegramService with async session."""
    async with async_session_maker() as session:
        yield TelegramService(session)


# ============ Command Handlers ============

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command."""
    user = update.effective_user
    chat_id = update.effective_chat.id

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)

        if telegram_user:
            # User is already linked
            stats = await service.get_user_stats(telegram_user.user_id)
            lang = telegram_user.language

            if lang == "tj":
                welcome = f"""Салом, {user.first_name}! 👋

Шумо ба системаи Paykar ILM пайваст ҳастед.

{service.format_stats_message(stats, lang)}

Фармонҳо:
/mycourses - Курсҳои ман
/daily - Челленҷи имрӯз
/stats - Омор
/settings - Танзимот
/help - Кӯмак"""
            else:
                welcome = f"""Привет, {user.first_name}! 👋

Вы подключены к системе Paykar ILM.

{service.format_stats_message(stats, lang)}

Команды:
/mycourses - Мои курсы
/daily - Ежедневный челлендж
/stats - Статистика
/settings - Настройки
/help - Помощь"""

            await update.message.reply_text(welcome, parse_mode="HTML")
        else:
            # User not linked - show linking instructions
            keyboard = [
                [InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru")],
                [InlineKeyboardButton("🇹🇯 Тоҷикӣ", callback_data="lang_tj")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                "Выберите язык / Забонро интихоб кунед:",
                reply_markup=reply_markup
            )


async def mycourses_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /mycourses command."""
    user = update.effective_user

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)

        if not telegram_user:
            await _send_not_linked_message(update)
            return

        await service.update_last_interaction(user.id)

        courses = await service.get_user_courses(telegram_user.user_id)
        message = service.format_courses_message(courses, telegram_user.language)

        # Add button to open app
        keyboard = [[
            InlineKeyboardButton(
                "📱 Открыть приложение" if telegram_user.language == "ru" else "📱 Барномаро кушоед",
                url=settings.FRONTEND_URL
            )
        ]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(message, parse_mode="HTML", reply_markup=reply_markup)


async def daily_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /daily command."""
    user = update.effective_user

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)

        if not telegram_user:
            await _send_not_linked_message(update)
            return

        await service.update_last_interaction(user.id)

        challenge = await service.get_daily_challenge_info(telegram_user.user_id)
        lang = telegram_user.language

        if challenge:
            message = service.format_daily_challenge_message(challenge, lang)
        else:
            if lang == "tj":
                message = "Челленҷи имрӯз ҳанӯз нест. Баъдтар санҷед!"
            else:
                message = "Сегодняшний челлендж ещё не готов. Проверьте позже!"

        keyboard = [[
            InlineKeyboardButton(
                "🎯 Участвовать" if lang == "ru" else "🎯 Иштирок кардан",
                url=f"{settings.FRONTEND_URL}/daily"
            )
        ]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(message, parse_mode="HTML", reply_markup=reply_markup)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /stats command."""
    user = update.effective_user

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)

        if not telegram_user:
            await _send_not_linked_message(update)
            return

        await service.update_last_interaction(user.id)

        stats = await service.get_user_stats(telegram_user.user_id)
        message = service.format_stats_message(stats, telegram_user.language)

        await update.message.reply_text(message, parse_mode="HTML")


async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /settings command."""
    user = update.effective_user

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)

        if not telegram_user:
            await _send_not_linked_message(update)
            return

        await service.update_last_interaction(user.id)

        lang = telegram_user.language
        notif_status = "✅" if telegram_user.notifications_enabled else "❌"
        digest_status = "✅" if telegram_user.daily_digest_enabled else "❌"

        if lang == "tj":
            message = f"""<b>⚙️ Танзимот:</b>

🔔 Огоҳиномаҳо: {notif_status}
📊 Хулосаи ҳаррӯза: {digest_status}
🌐 Забон: {"Тоҷикӣ" if lang == "tj" else "Русский"}"""
        else:
            message = f"""<b>⚙️ Настройки:</b>

🔔 Уведомления: {notif_status}
📊 Ежедневный дайджест: {digest_status}
🌐 Язык: {"Тоҷикӣ" if lang == "tj" else "Русский"}"""

        keyboard = [
            [InlineKeyboardButton(
                f"{'🔕' if telegram_user.notifications_enabled else '🔔'} "
                f"{'Выкл.' if telegram_user.notifications_enabled else 'Вкл.'} уведомления"
                if lang == "ru" else
                f"{'🔕' if telegram_user.notifications_enabled else '🔔'} "
                f"{'Хомӯш' if telegram_user.notifications_enabled else 'Фаъол'} огоҳиномаҳо",
                callback_data="toggle_notifications"
            )],
            [InlineKeyboardButton(
                f"{'❌' if telegram_user.daily_digest_enabled else '✅'} "
                f"{'Выкл.' if telegram_user.daily_digest_enabled else 'Вкл.'} дайджест"
                if lang == "ru" else
                f"{'❌' if telegram_user.daily_digest_enabled else '✅'} "
                f"{'Хомӯш' if telegram_user.daily_digest_enabled else 'Фаъол'} хулоса",
                callback_data="toggle_digest"
            )],
            [InlineKeyboardButton(
                "🇹🇯 Тоҷикӣ" if lang == "ru" else "🇷🇺 Русский",
                callback_data=f"set_lang_{'tj' if lang == 'ru' else 'ru'}"
            )],
            [InlineKeyboardButton(
                "🔓 Отвязать аккаунт" if lang == "ru" else "🔓 Ҳисобро ҷудо кардан",
                callback_data="unlink_account"
            )]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(message, parse_mode="HTML", reply_markup=reply_markup)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help command."""
    user = update.effective_user

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)
        lang = telegram_user.language if telegram_user else "ru"

        if lang == "tj":
            message = """<b>❓ Кӯмак</b>

Фармонҳои дастрас:

/start - Оғоз
/mycourses - Курсҳои фаъоли ман
/daily - Челленҷи имрӯз
/stats - Омори ман
/settings - Танзимот
/link - Пайваст кардани ҳисоб
/help - Ин паём

Агар саволе дошта бошед, ба дастгирии Paykar ILM нависед."""
        else:
            message = """<b>❓ Помощь</b>

Доступные команды:

/start - Начать
/mycourses - Мои активные курсы
/daily - Ежедневный челлендж
/stats - Моя статистика
/settings - Настройки
/link - Привязать аккаунт
/help - Это сообщение

Если у вас есть вопросы, напишите в поддержку Paykar ILM."""

        await update.message.reply_text(message, parse_mode="HTML")


async def link_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /link command with code."""
    user = update.effective_user
    args = context.args

    if not args:
        await update.message.reply_text(
            "Укажите код привязки: /link КОД\n\n"
            "Получите код в приложении Paykar ILM в разделе Настройки → Telegram."
        )
        return

    code = args[0].upper()

    async with get_telegram_service() as service:
        # Check if already linked
        existing = await service.get_telegram_user_by_telegram_id(user.id)
        if existing:
            await update.message.reply_text(
                "Ваш Telegram уже привязан к аккаунту Paykar ILM.\n"
                "Используйте /settings чтобы отвязать."
            )
            return

        user_id = await service.verify_link_code(
            code=code,
            telegram_id=user.id,
            telegram_username=user.username,
            telegram_first_name=user.first_name,
            telegram_last_name=user.last_name
        )

        if user_id:
            await update.message.reply_text(
                "✅ Аккаунт успешно привязан!\n\n"
                "Теперь вы будете получать уведомления в Telegram.\n"
                "Используйте /mycourses чтобы увидеть ваши курсы."
            )
        else:
            await update.message.reply_text(
                "❌ Неверный или истёкший код.\n\n"
                "Получите новый код в приложении Paykar ILM."
            )


# ============ Callback Query Handlers ============

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline button callbacks."""
    query = update.callback_query
    await query.answer()

    data = query.data
    user = update.effective_user

    async with get_telegram_service() as service:
        telegram_user = await service.get_telegram_user_by_telegram_id(user.id)

        # Language selection for new users
        if data.startswith("lang_"):
            lang = data.replace("lang_", "")

            if lang == "ru":
                message = """Для привязки аккаунта:

1. Откройте приложение Paykar ILM
2. Перейдите в Настройки → Telegram
3. Нажмите «Получить код привязки»
4. Отправьте код сюда: /link КОД

Или введите код прямо сейчас, если он у вас есть."""
            else:
                message = """Барои пайваст кардани ҳисоб:

1. Барномаи Paykar ILM-ро кушоед
2. Ба Танзимот → Telegram равед
3. «Гирифтани рамзи пайваст»-ро пахш кунед
4. Рамзро ин ҷо фиристед: /link РАМЗ

Ё ҳозир рамзро ворид кунед, агар он дошта бошед."""

            await query.edit_message_text(message)
            return

        if not telegram_user:
            await query.edit_message_text("Сначала привяжите аккаунт с помощью /link")
            return

        lang = telegram_user.language

        if data == "toggle_notifications":
            new_value = not telegram_user.notifications_enabled
            await service.update_telegram_settings(
                telegram_user.user_id,
                notifications_enabled=new_value
            )
            status = "включены ✅" if new_value else "выключены ❌"
            if lang == "tj":
                status = "фаъол ✅" if new_value else "хомӯш ❌"
            await query.edit_message_text(f"🔔 Уведомления {status}")

        elif data == "toggle_digest":
            new_value = not telegram_user.daily_digest_enabled
            await service.update_telegram_settings(
                telegram_user.user_id,
                daily_digest_enabled=new_value
            )
            status = "включён ✅" if new_value else "выключен ❌"
            if lang == "tj":
                status = "фаъол ✅" if new_value else "хомӯш ❌"
            await query.edit_message_text(f"📊 Дайджест {status}")

        elif data.startswith("set_lang_"):
            new_lang = data.replace("set_lang_", "")
            await service.update_telegram_settings(
                telegram_user.user_id,
                language=new_lang
            )
            if new_lang == "tj":
                await query.edit_message_text("🌐 Забон ба тоҷикӣ иваз шуд")
            else:
                await query.edit_message_text("🌐 Язык изменён на русский")

        elif data == "unlink_account":
            keyboard = [[
                InlineKeyboardButton("✅ Да, отвязать" if lang == "ru" else "✅ Ҳа, ҷудо кунед",
                                     callback_data="confirm_unlink"),
                InlineKeyboardButton("❌ Отмена" if lang == "ru" else "❌ Бекор",
                                     callback_data="cancel_unlink")
            ]]
            reply_markup = InlineKeyboardMarkup(keyboard)

            if lang == "tj":
                msg = "Оё мутмаин ҳастед, ки мехоҳед ҳисоби Telegram-ро ҷудо кунед?"
            else:
                msg = "Вы уверены, что хотите отвязать Telegram аккаунт?"

            await query.edit_message_text(msg, reply_markup=reply_markup)

        elif data == "confirm_unlink":
            await service.unlink_telegram(telegram_user.user_id)
            if lang == "tj":
                await query.edit_message_text("🔓 Ҳисоб ҷудо карда шуд. Барои пайвасти нав /link истифода баред.")
            else:
                await query.edit_message_text("🔓 Аккаунт отвязан. Используйте /link для повторной привязки.")

        elif data == "cancel_unlink":
            if lang == "tj":
                await query.edit_message_text("❌ Ҷудокунӣ бекор карда шуд.")
            else:
                await query.edit_message_text("❌ Отвязка отменена.")


# ============ Helper Functions ============

async def _send_not_linked_message(update: Update) -> None:
    """Send message that user is not linked."""
    await update.message.reply_text(
        "❌ Ваш Telegram не привязан к аккаунту Paykar ILM.\n\n"
        "Для привязки:\n"
        "1. Получите код в приложении (Настройки → Telegram)\n"
        "2. Отправьте: /link КОД"
    )


# ============ Bot Initialization ============

def create_bot_application() -> Optional[Application]:
    """Create and configure bot application."""
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN not set, bot disabled")
        return None

    application = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()

    # Add handlers
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("mycourses", mycourses_command))
    application.add_handler(CommandHandler("daily", daily_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("settings", settings_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("link", link_command))

    # Callback query handler for inline buttons
    application.add_handler(CallbackQueryHandler(button_callback))

    return application


async def start_bot_polling():
    """Start bot with polling (for development)."""
    global bot_app

    bot_app = create_bot_application()
    if bot_app:
        await bot_app.initialize()
        await bot_app.start()
        await bot_app.updater.start_polling()
        logger.info("Telegram bot started with polling")


async def stop_bot():
    """Stop bot."""
    global bot_app

    if bot_app:
        await bot_app.updater.stop()
        await bot_app.stop()
        await bot_app.shutdown()
        logger.info("Telegram bot stopped")


async def send_message_to_user(
    telegram_id: int,
    text: str,
    parse_mode: str = "HTML",
    reply_markup: Optional[InlineKeyboardMarkup] = None
) -> bool:
    """Send message to user by Telegram ID."""
    global bot_app

    if not bot_app:
        logger.error("Bot application not initialized")
        return False

    try:
        await bot_app.bot.send_message(
            chat_id=telegram_id,
            text=text,
            parse_mode=parse_mode,
            reply_markup=reply_markup
        )
        return True
    except Exception as e:
        logger.error(f"Failed to send message to {telegram_id}: {e}")
        return False

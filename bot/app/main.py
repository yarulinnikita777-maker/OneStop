import asyncio, os
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message, WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com")

async def main():
    if not TOKEN:
        print("BOT_TOKEN is empty. Create a bot with @BotFather and set BOT_TOKEN in .env.")
        return
    bot = Bot(TOKEN)
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message):
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Open OneStop Auction", web_app=WebAppInfo(url=WEBAPP_URL))
        ]])
        await message.answer(
            "Welcome to OneStop Auction. Discover items, place bids and manage your auctions in the Mini App.",
            reply_markup=keyboard
        )

    @dp.message()
    async def fallback(message: Message):
        await message.answer("Use /start to open OneStop Auction.")

    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

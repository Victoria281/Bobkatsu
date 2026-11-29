"""Interactive local authentication; never takes codes or passwords through the web API."""
import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from telethon import TelegramClient


async def main():
    load_dotenv()
    path = os.environ['TELEGRAM_SESSION_PATH']
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(path, int(os.environ['TELEGRAM_API_ID']), os.environ['TELEGRAM_API_HASH'])
    await client.start()
    print('Telegram session saved locally. Keep this file private.')
    await client.disconnect()


if __name__ == '__main__':
    asyncio.run(main())

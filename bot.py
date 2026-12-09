import asyncio
from datetime import datetime

import discord
from discord.ext import commands

import config
from claude_session import Session, find_sessions, git_branch, open_in_terminal

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

current: Session | None = None
pending: asyncio.Future | None = None  # an approval/question waiting for the next channel message


async def say(text: str) -> None:
    channel = bot.get_channel(config.CHANNEL_ID)
    for i in range(0, len(text), 1900):  # Discord caps messages at 2000 chars
        await channel.send(text[i : i + 1900])


async def ask(prompt: str) -> str:
    global pending
    pending = asyncio.get_running_loop().create_future()
    await say(f"**Claude needs input.** {prompt}")
    try:
        return await pending
    finally:
        pending = None


def describe(info, status: str) -> str:
    last = datetime.fromtimestamp(info.last_modified / 1000).strftime("%Y-%m-%d %H:%M")
    return (
        f"Project: ShredUp (`{info.cwd or config.REPO}`)\n"
        f"Session ID: `{info.session_id}`\n"
        f"Git branches: `{git_branch()}`\n"
        f"Status: {status}, last active {last}\n"
        f"Title: {info.custom_title or info.summary or '-'}"
    )


announced = False


@bot.event
async def on_ready():  # fires again after every gateway reconnect
    global announced
    if announced:
        return
    announced = True
    await say(f"Bridge online for `{config.REPO}`. `!sessions` to list sessions.")


@bot.event
async def on_message(msg: discord.Message):
    if msg.author.bot or msg.channel.id != config.CHANNEL_ID:
        return
    if msg.content.startswith("!"):
        await bot.process_commands(msg)
    elif pending and not pending.done():
        pending.set_result(msg.content)
    elif not (msg.content.strip() or msg.attachments):
        return  # stickers etc.: nothing to send
    elif not current:
        await msg.reply("No session selected. `!sessions`, then `!select <id>`.")
    elif current.busy:
        await msg.reply("Claude is still working. Wait for it, or `!stop`.")
    else:
        files = "".join(f"\nAttachment: {a.url}" for a in msg.attachments)
        await current.send(f"[Discord, {msg.author.display_name}]: {msg.content}{files}", msg.author.mention)


@bot.event
async def on_command_error(ctx, error):
    await ctx.send(f"Error: {error}")


@bot.command()
async def sessions(ctx):
    found = find_sessions()
    if not found:
        return await ctx.send(f"No Claude Code sessions found for `{config.REPO}`. Run `claude` there first.")
    busy_ids = open_in_terminal()
    for info in found:
        selected = current and current.info.session_id == info.session_id
        status = current.status if selected else "open in a terminal (exit it first)" if info.session_id in busy_ids else "available"
        await say(describe(info, status))


@bot.command()
async def select(ctx, session_id: str):
    global current
    if current and current.busy:
        return await ctx.send("Claude is working. `!stop` first.")
    matches = [s for s in find_sessions(50) if s.session_id.startswith(session_id)]
    if len(matches) != 1:
        return await ctx.send("No single ShredUp session matches that ID. Check `!sessions`.")
    if matches[0].session_id in open_in_terminal():
        return await ctx.send("That session is open in a terminal. Exit it there first, then `!select` again.")
    if current:
        await current.close()
        current = None
    session = Session(matches[0], say, ask)
    await session.connect()
    current = session
    await ctx.send("Selected.\n" + describe(session.info, session.status))


@bot.command()
async def status(ctx):
    if not current:
        return await ctx.send(f"No session selected. Git branches: `{git_branch()}`")
    await ctx.send(describe(current.info, current.status))


@bot.command()
async def stop(ctx):
    if not (current and current.busy):
        return await ctx.send("Nothing is running.")
    if pending and not pending.done():
        pending.set_result("no")
    await current.client.interrupt()
    await ctx.send("Stop requested.")


bot.run(config.DISCORD_TOKEN)

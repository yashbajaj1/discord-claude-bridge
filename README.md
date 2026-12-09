# Discord to Claude Code bridge (ShredUp)

Talk to an existing ShredUp Claude Code session from one Discord channel.

## How it attaches (the limitation)

A `claude` process running in your terminal has no interface for receiving messages
from outside. So the bridge uses the Claude Agent SDK to **resume the session by its ID**
(`ClaudeAgentOptions(resume=...)`): same transcript, same context, no new conversation.
Discovery uses the SDK's `list_sessions(<repo>)`, which reads `~/.claude/projects/`.

Consequence: Discord turns are written to the session's transcript, but a terminal
window that already has the session open will not show them. Don't type in both at once.
To see the Discord turns in the terminal later, run `claude --resume <session_id>` in the repo.

## Setup (once)

1. Discord Developer Portal > New Application > Bot:
   - Reset Token, copy it.
   - Enable **Message Content Intent**.
   - OAuth2 > URL Generator: scope `bot`; permissions View Channels, Send Messages,
     Read Message History. Open the URL and add the bot to your server.
2. In Discord, enable Developer Mode, right-click the channel, Copy Channel ID.
   Control who can post there with normal channel permissions.
3. `cp .env.example .env` and fill in `DISCORD_TOKEN`, `DISCORD_CHANNEL_ID`, `SHREDUP_REPO`.
4. Claude Code must be logged in on this Mac (`claude` works in a terminal).

## Run

```sh
./start.sh
```

## Proof of concept

1. In the ShredUp repo, run `claude`, say anything, then exit (or leave it idle).
2. `./start.sh`
3. In the channel: `!sessions` shows session IDs, directory, branch, status.
4. `!select <id>` (a unique prefix is enough).
5. Type an instruction. Claude's replies come back in the channel.
6. Reply with a follow-up. It continues the same session.

## Commands

- `!sessions` list ShredUp sessions
- `!select <session_id>` pick one
- `!status` selected session and current git branches (each repo inside `SHREDUP_REPO`)
- `!stop` interrupt the running task

Any other message in the channel is sent to the selected session.

## Safety

- Only sessions whose directory is `SHREDUP_REPO` are listed; Claude runs with that cwd.
- `permission_mode="auto"`: routine actions run on their own; anything risky is posted
  to Discord for a `yes`/no. Questions from Claude are posted the same way.
- `git checkout` / `git switch` are blocked. The bridge never switches sessions on its own.
- Tokens live only in `.env` (gitignored).

## Run as a login service (macOS)

`~/Library/LaunchAgents/local.discord-claude-bridge.plist` starts the bot at login, restarts it if it
exits, and wraps it in `caffeinate -i` so the Mac doesn't idle-sleep. Closing the lid still sleeps it.
Logs: `~/Library/Logs/discord-claude-bridge.log`.

```sh
launchctl kickstart -k gui/$(id -u)/local.discord-claude-bridge          # restart (after code changes)
launchctl bootout gui/$(id -u)/local.discord-claude-bridge               # stop and unload
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.discord-claude-bridge.plist  # load again
```

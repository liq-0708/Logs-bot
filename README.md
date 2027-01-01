# Logs-bot

Discord 伺服器日志和防炸群机器人（[py-cord](https://docs.pycord.dev)）。一共 89 种日志，每个伺服器可以自己选择要记录哪些。

## 指令

只有管理员能使用。

| 指令 | 用途 |
| --- | --- |
| `/setup` | 配置向导：检查危险权限、选择通知对象和监听器、建立日志频道。可以重复执行，已经有的频道会沿用 |
| `/logs` | 随时开关监听器，改动立刻生效 |
| `/reset_logs` | 删除机器人建立的日志频道，并清除这个伺服器的设定 |

## 启动

1. 在 [Discord Developer Portal](https://discord.com/developers/applications) 的 Bot 页面，打开 **Presence**、**Server Members**、**Message Content** 三个 Intent，缺一个都无法启动。
2. 建立 `database/config.toml`（这个资料夹不会进 git）：

   ```toml
   [setting]
   bot_key = "机器人的 token"
   ```

3. 需要 Python 3.10 到 3.14：

   ```bash
   pip install -r requirements.txt
   ```

   ```bash
   python main.py
   ```

用 Docker 的话，记得把 `database` 挂载出来，不然更新容器后设定会不见：

```bash
docker build -t logs-bot .
```

```bash
docker run -d --restart unless-stopped -v ./database:/app/database logs-bot
```

## 机器人需要的权限

- **必要**：查看频道、管理频道、管理身份组、发送消息、嵌入链接、附加文件
- **缺少的话部分功能不能用**：查看审核日志、管理伺服器（自动管理）、封禁成员、提及所有人（通知身份组）

## 修改内容

| 想改什么 | 在哪里 |
| --- | --- |
| 所有显示在 Discord 里的文字、表情、颜色 | `texts.toml`，改完重启 |
| 监听器的分类和默认开关 | `app_py/events.py` |
| 防炸群的触发条件、封禁时删除多久以内的消息 | `cogs/anti-raid.py` 最上面 |

伺服器的设定存放在 `database/guilds.json`，由机器人自己管理。

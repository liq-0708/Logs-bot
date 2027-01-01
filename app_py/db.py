"""每个伺服器的设定，存放在 database/guilds.json。"""

import json
import os

PATH = "database/guilds.json"


def load_guilds() -> dict:
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding="utf-8") as file:
        return json.load(file)


def save_guilds(guilds: dict) -> None:
    # 先写临时文件再替换，写到一半被中断也不会弄坏原本的设定
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".tmp", "w", encoding="utf-8") as file:
        json.dump(guilds, file, ensure_ascii=False, indent=2)
    os.replace(PATH + ".tmp", PATH)


# 每个事件都要查设定，所以常驻内存，有改动才写回文件
_guilds = load_guilds()


def get_guild_config(guild_id: int) -> dict:
    return _guilds.get(str(guild_id), {})


def update_guild_config(guild_id: int, changes: dict) -> None:
    _guilds.setdefault(str(guild_id), {}).update(changes)
    save_guilds(_guilds)


def delete_guild_config(guild_id: int) -> None:
    if _guilds.pop(str(guild_id), None) is not None:
        save_guilds(_guilds)

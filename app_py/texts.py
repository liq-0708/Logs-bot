"""读取 texts.toml。所有会显示在 Discord 里的内容都写在那个文件，程序里不写死任何文字。"""

import re

import discord
import toml

PATH = "texts.toml"
try:
    with open(PATH, encoding="utf-8-sig") as file:  # Windows 记事本存档时，可能会在开头多加一个看不见的字符
        TEXTS = toml.load(file)
except toml.TomlDecodeError as error:
    raise SystemExit(f"{PATH} 里有地方写错了，机器人没办法启动：{error}") from None

VARIABLE = re.compile(r"\{(\w+)\}")
# 单个变量最多显示几个字，避免一条长消息把后面的内容挤掉
VALUE_LIMIT = 1000
LONG_VALUE_LIMIT = 3000  # 正文的空间比较大


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def fill(template: str, values: dict, limit: int = VALUE_LIMIT) -> str:
    """把 {变量} 换成实际内容。一行里的变量如果全都没有值，整行隐藏。"""
    lines = []
    for line in template.strip().split("\n"):
        names = [name for name in VARIABLE.findall(line) if name in values]
        if names and all(values[name] in (None, "") for name in names):
            continue
        lines.append(VARIABLE.sub(lambda match: _value(match, values, limit), line))
    return "\n".join(lines)


def _value(match: re.Match, values: dict, limit: int) -> str:
    if match[1] not in values:
        return match[0]  # 不认得的变量原样显示，方便看出是哪里写错
    value = values[match[1]]
    return "" if value is None else clip(str(value), limit)


def get(path: str, /, **values) -> str:
    """读取一段文字，例如 get("setup.go", channel="#logs-setup")。"""
    node = TEXTS
    for key in path.split("."):
        node = node.get(key) if isinstance(node, dict) else None
    if node is None:
        print(f"texts.toml 缺少 {path}")
        return path
    return fill(node, values)


def name(table: str, key: str) -> str:
    """查 [names.xxx] 翻译表，没有写的就显示原本的英文。"""
    return TEXTS["names"][table].get(key, key)


def color(value: str | None) -> discord.Color | None:
    if not value:
        return None
    try:
        if value.startswith("#"):
            return discord.Color(int(value[1:], 16))
        return getattr(discord.Color, value)()
    except (AttributeError, TypeError, ValueError):
        print(f"texts.toml 里的颜色 {value!r} 无法识别")
        return None


def embed(path: str, /, **values) -> discord.Embed:
    """按 texts.toml 里的范本做出一张嵌入卡片。"""
    template = TEXTS
    for key in path.split("."):
        template = template.get(key, {})

    def part(key: str, limit: int, value_limit: int = VALUE_LIMIT) -> str | None:
        return clip(fill(template.get(key, ""), values, value_limit), limit) or None

    result = discord.Embed(
        title=part("title", 256),
        description=part("description", 4096, LONG_VALUE_LIMIT),
        color=color(template.get("color")),
        timestamp=discord.utils.utcnow(),
    )
    for field in template.get("fields", []):
        value = fill(field["value"], values)
        if value:
            result.add_field(
                name=clip(fill(field["name"], values), 256),
                value=clip(value, 1024),
                inline=field.get("inline", False),
            )
    if not result.description and not result.fields:
        result.description = part("fallback", 4096)
    if footer := part("footer", 2048):
        result.set_footer(text=footer)
    if thumbnail := part("thumbnail", 2048):
        result.set_thumbnail(url=thumbnail)
    return result

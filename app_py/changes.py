"""把「改了什么」整理成文字：前后对比、增减清单、权限变化，以及审核日志自带的变更内容。"""

import datetime

import discord
from discord.enums import try_enum
from discord.flags import BaseFlags

from app_py import texts


class Raw(str):
    """已经是 Discord 格式的文字（提及、链接……），显示时不再加工。"""


def show(value) -> str:
    """把任意类型的值变成看得懂的文字。"""
    if isinstance(value, Raw):
        return value
    if value is None or value == "":
        return texts.get("values.none")
    if isinstance(value, bool):
        return texts.get("values.yes" if value else "values.no")
    if isinstance(value, datetime.datetime):
        return discord.utils.format_dt(value, "f")
    if hasattr(value, "name") and hasattr(value, "value"):  # 枚举（py-cord 的枚举同时也是 tuple，要先判断）
        value = texts.name("values", value.name)
    elif isinstance(value, (list, tuple, set)):
        return join(show(item) for item in value) or texts.get("values.none")
    elif isinstance(value, discord.Object):
        value = value.id
    elif hasattr(value, "mention"):
        return value.mention
    return "`" + texts.clip(str(value).replace("`", "'"), 200) + "`"


def join(items) -> str:
    return texts.TEXTS["values"]["separator"].join(items)


def pick(source, *names: str) -> dict:
    return {name: getattr(source, name, None) for name in names}


def compare(before: dict, after: dict) -> list[str]:
    """逐项比较，只列出有变化的。"""
    lines = []
    for key, new in after.items():
        old = before.get(key)
        if old == new:
            continue
        name = texts.name("fields", key)
        if isinstance(old or new, discord.Asset):  # 图片没办法写成「旧 → 新」
            lines.append(texts.get("changes.updated", name=name))
        elif isinstance(new, BaseFlags):
            lines += compare_lists(key, flag_names(old), flag_names(new))
        else:
            lines.append(texts.get("changes.line", name=name, old=show(old), new=show(new)))
    return lines


def flag_names(flags: BaseFlags) -> list[str]:
    return [texts.name("values", name) for name, enabled in flags if enabled]


def added_removed(key: str, added, removed) -> list[str]:
    name = texts.name("fields", key)
    lines = []
    if added:
        lines.append(texts.get("changes.added", name=name, items=join(added)))
    if removed:
        lines.append(texts.get("changes.removed", name=name, items=join(removed)))
    return lines


def compare_lists(key: str, before, after) -> list[str]:
    return added_removed(
        key,
        [show(item) for item in after if item not in before],
        [show(item) for item in before if item not in after],
    )


def permission_names(value: int) -> list[str]:
    return [texts.name("permissions", name) for name, enabled in discord.Permissions(value) if enabled]


def compare_permissions(key: str, before: int, after: int) -> list[str]:
    return added_removed(key, permission_names(after & ~before), permission_names(before & ~after))


def compare_overwrites(before: dict, after: dict) -> list[str]:
    """频道里每个身份组/成员的权限设定有什么变化。"""
    marks = {True: "allow", False: "deny", None: "neutral"}
    lines = []
    for target in dict.fromkeys([*before, *after]):
        old = dict(before.get(target) or discord.PermissionOverwrite())
        new = dict(after.get(target) or discord.PermissionOverwrite())
        items = [
            texts.get(f"changes.{marks[value]}", permission=texts.name("permissions", name))
            for name, value in new.items()
            if value != old[name]
        ]
        if items:
            lines.append(texts.get("changes.overwrite", target=show(target), items=join(items)))
    return lines


# ── 审核日志：Discord 直接给原始资料，键名和 py-cord 的属性名不同 ──

IMAGE_KEYS = {"icon_hash", "avatar_hash", "banner_hash", "splash_hash", "discovery_splash_hash", "image_hash"}
TIME_KEYS = {"communication_disabled_until", "scheduled_start_time", "scheduled_end_time", "expires_at"}
MEMBER_KEYS = {"owner_id", "inviter_id", "user_id"}
PERMISSION_KEYS = {"permissions", "allow", "deny"}
ENUM_KEYS = {
    "verification_level": discord.VerificationLevel,
    "explicit_content_filter": discord.ContentFilter,
    "default_message_notifications": discord.NotificationLevel,
    "video_quality_mode": discord.VideoQualityMode,
    "trigger_type": discord.AutoModTriggerType,
}
HIDDEN_KEYS = {"id", "application_id", "guild_id", "permission_overwrites", "flags", "asset", "format_type"}


def audit_action(entry) -> str:
    return texts.name("audit_actions", entry.action_type.name)


def audit_target(entry) -> str | None:
    """这次操作的对象是谁／是什么。"""
    target, action = entry.target_id, entry.action_type
    if not target or action.target_type == "guild":
        return None
    if action.target_type in ("user", "message") or 143 <= action.value <= 146:  # 143~146 是自动管理处罚成员
        return f"<@{target}>"
    if action.target_type == "role":
        return f"<@&{target}>"
    if action.target_type in ("channel", "thread", "voice_channel_status"):
        return f"<#{target}>"
    return f"`{target}`"


def audit_value(key: str, value, entry):
    if value is None or isinstance(value, bool):
        return value
    if key in TIME_KEYS:
        return discord.utils.parse_time(value)
    if key in MEMBER_KEYS:
        return Raw(f"<@{value}>")
    if key.endswith("channel_id") or key == "parent_id":
        return Raw(f"<#{value}>")
    if key in ("exempt_roles", "exempt_channels"):
        return [Raw(f"<@&{item}>" if key == "exempt_roles" else f"<#{item}>") for item in value]
    if key in ENUM_KEYS:
        return try_enum(ENUM_KEYS[key], value)
    if key == "color":
        return f"#{int(value):06x}"
    if key == "type" and entry.action_type.target_type == "channel":
        return try_enum(discord.ChannelType, value)
    return value


def is_nested(value) -> bool:
    """结构复杂的资料，直接印出来只会是一串代码。"""
    return isinstance(value, dict) or (isinstance(value, list) and any(isinstance(item, dict) for item in value))


def audit_lines(entry) -> str:
    """审核日志里附带的补充资料和变更内容。"""
    lines = []
    extra = dict(entry.extra or {})
    if "id" in extra and "type" in extra:  # 频道权限：这次改的是哪个身份组／成员
        mention = "<@&{}>" if str(extra["type"]) == "0" else "<@{}>"
        lines.append(info("overwrite_target", Raw(mention.format(extra["id"]))))
    for key in ("channel_id", "count", "members_removed", "delete_member_days", "auto_moderation_rule_name", "status"):
        if extra.get(key):
            lines.append(info(key, audit_value(key, extra[key], entry)))

    is_update = entry.action_type.name.endswith("_update")
    for change in entry.changes or []:
        key, old, new = change["key"], change.get("old_value"), change.get("new_value")
        if key.startswith(("$add", "$remove")):  # 成员的身份组，或自动管理规则的关键词
            name = "roles" if key in ("$add", "$remove") else "trigger_metadata"
            items = [f"<@&{item['id']}>" if name == "roles" else show(item) for item in new or []]
            lines += added_removed(name, *((items, []) if key.startswith("$add") else ([], items)))
        elif key in PERMISSION_KEYS:
            lines += compare_permissions(key, int(old or 0), int(new or 0))
        elif key in HIDDEN_KEYS or key.isdigit() or (key == "type" and entry.action_type.target_type != "channel"):
            continue
        elif key in IMAGE_KEYS or is_nested(old) or is_nested(new):
            if is_update:
                lines.append(texts.get("changes.updated", name=texts.name("fields", key)))
        elif is_update:
            old, new = audit_value(key, old, entry), audit_value(key, new, entry)
            lines.append(texts.get("changes.line", name=texts.name("fields", key), old=show(old), new=show(new)))
        elif value := (new if new is not None else old):  # 创建或删除：只有一边有值，空的就不列
            lines.append(info(key, audit_value(key, value, entry)))
    return "\n".join(lines)


def info(key: str, value) -> str:
    return texts.get("changes.info", name=texts.name("fields", key), value=show(value))

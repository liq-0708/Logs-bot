"""监听器开关面板，/logs 和 /setup 共用。"""

from functools import partial

import discord

from app_py import texts
from app_py.events import GROUPS, is_enabled, set_enabled

MAX_OPTIONS = 25  # Discord 的限制：一个选单最多 25 个选项


class PanelView(discord.ui.View):
    """上面选分类，下面勾选要记录的项目，每次改动都会立刻保存。"""

    def __init__(self, guild_id: int, *, done_button: bool = False):
        super().__init__(timeout=600, disable_on_timeout=True)
        self.guild_id = guild_id
        self.done_button = done_button
        self.group = next(iter(GROUPS))
        self.build()

    def count(self, group: str) -> dict:
        return {
            "group": texts.get(f"channels.{group}"),
            "on": sum(is_enabled(self.guild_id, key) for key in GROUPS[group]),
            "total": len(GROUPS[group]),
        }

    def embed(self) -> discord.Embed:
        lines = []
        for key in GROUPS[self.group]:
            line = "line_on" if is_enabled(self.guild_id, key) else "line_off"
            lines.append(texts.get(f"panel.{line}", label=texts.get(f"events.{key}.label")))
        return texts.embed("panel", **self.count(self.group), events="\n".join(lines))

    def build(self) -> None:
        """按目前的分类和设定，重新摆放选单和按钮。"""
        self.clear_items()

        groups = [
            discord.SelectOption(
                label=texts.get("panel.group_option", **self.count(group)), value=group, default=group == self.group
            )
            for group in GROUPS
        ]
        select = discord.ui.Select(placeholder=texts.get("panel.group_placeholder"), options=groups)
        select.callback = partial(self.pick_group, select)
        self.add_item(select)

        keys = list(GROUPS[self.group])
        for start in range(0, len(keys), MAX_OPTIONS):
            part = keys[start : start + MAX_OPTIONS]
            events = [
                discord.SelectOption(
                    label=texts.get(f"events.{key}.label"),
                    value=key,
                    description=texts.TEXTS["events"][key].get("hint"),
                    default=is_enabled(self.guild_id, key),
                )
                for key in part
            ]
            select = discord.ui.Select(
                placeholder=texts.get("panel.event_placeholder"), min_values=0, max_values=len(part), options=events
            )
            select.callback = partial(self.pick_events, select, part)
            self.add_item(select)

        self.add_button("all", partial(self.apply, dict.fromkeys(keys, True)))
        self.add_button("none", partial(self.apply, dict.fromkeys(keys, False)))
        self.add_button("default", partial(self.apply, GROUPS[self.group]))
        if self.done_button:
            self.add_button("done", self.finish, discord.ButtonStyle.success)

    def add_button(self, name: str, callback, style=discord.ButtonStyle.grey) -> None:
        button = discord.ui.Button(label=texts.get(f"panel.button_{name}"), style=style)
        button.callback = callback
        self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.administrator

    async def pick_group(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        self.group = select.values[0]
        await self.refresh(interaction)

    async def pick_events(self, select: discord.ui.Select, keys: list[str], interaction: discord.Interaction) -> None:
        await self.apply({key: key in select.values for key in keys}, interaction)

    async def apply(self, choices: dict[str, bool], interaction: discord.Interaction) -> None:
        set_enabled(self.guild_id, choices)
        await self.refresh(interaction)

    async def refresh(self, interaction: discord.Interaction) -> None:
        self.parent = interaction  # 太久没操作时，要靠最近一次操作的凭证才能停用面板
        self.build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    def disable_all_items(self, **options):
        # 连点时，py-cord 可能已经用迟到的旧消息换掉了面板上的元件，所以要先重新摆放
        self.build()
        return super().disable_all_items(**options)

    async def finish(self, interaction: discord.Interaction) -> None:
        self.disable_all_items()
        await interaction.response.edit_message(view=self)
        self.stop()

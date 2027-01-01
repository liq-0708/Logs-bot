"""把日志排队送进频道。"""

import asyncio
from collections import deque

import discord

from app_py import texts

MAX_EMBEDS = 10  # Discord 的限制：一则消息最多 10 张卡片、合计 6000 字
MAX_LENGTH = 6000
MAX_WAITING = 500  # 每个频道最多排几条，超过的会丢弃并注明数量


class Sender:
    """闲的时候立刻发送；忙的时候把排队中的日志合并成一则，避免撞上频率限制。"""

    def __init__(self):
        self.waiting: dict[int, deque[discord.Embed]] = {}
        self.dropped: dict[int, int] = {}
        self.tasks: set[asyncio.Task] = set()

    def send(self, channel: discord.TextChannel, embed: discord.Embed) -> None:
        queue = self.waiting.get(channel.id)
        if queue is None:
            self.waiting[channel.id] = deque([embed])
            task = asyncio.create_task(self._work(channel))
            self.tasks.add(task)  # 留住引用，避免任务还没做完就被回收
            task.add_done_callback(self.tasks.discard)
        elif len(queue) < MAX_WAITING:
            queue.append(embed)
        else:
            self.dropped[channel.id] = self.dropped.get(channel.id, 0) + 1

    async def _work(self, channel: discord.TextChannel) -> None:
        queue = self.waiting[channel.id]
        try:
            while queue:
                await self._post(channel, self._take(queue))
                if count := self.dropped.pop(channel.id, 0):
                    queue.append(texts.embed("dropped", count=count))
        finally:
            del self.waiting[channel.id]

    def _take(self, queue: deque[discord.Embed]) -> list[discord.Embed]:
        batch = [queue.popleft()]
        length = len(batch[0])
        while queue and len(batch) < MAX_EMBEDS and length + len(queue[0]) <= MAX_LENGTH:
            length += len(queue[0])
            batch.append(queue.popleft())
        return batch

    async def _post(self, channel: discord.TextChannel, batch: list[discord.Embed]) -> None:
        try:
            await channel.send(embeds=batch)
        except Exception as error:
            # 其中一张有问题会让整批失败，所以拆开重发一次，只丢掉有问题的那张
            if isinstance(error, discord.HTTPException) and error.status == 400 and len(batch) > 1:
                for embed in batch:
                    await self._post(channel, [embed])
            else:
                print(f"[Logs] 无法发送到 #{channel.name}：{error}")

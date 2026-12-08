"""Process-local, owner/target scoped upstream read admission."""

from fastapi import HTTPException


class ReadBudget:
    target_limit = 4
    owner_limit = 12
    total_limit = 32

    def __init__(self):
        self.targets: dict[str, int] = {}
        self.owners: dict[str, int] = {}

    def acquire(self, owner: str, target: str):
        if (
            self.targets.get(target, 0) >= self.target_limit
            or self.owners.get(owner, 0) >= self.owner_limit
            or sum(self.targets.values()) >= self.total_limit
        ):
            raise HTTPException(429, "环境读取请求过多，请稍候。")
        self.targets[target] = self.targets.get(target, 0) + 1
        self.owners[owner] = self.owners.get(owner, 0) + 1

    def release(self, owner: str, target: str):
        for counts, key in ((self.targets, target), (self.owners, owner)):
            counts[key] -= 1
            if not counts[key]:
                del counts[key]

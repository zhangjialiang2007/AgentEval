"""轻量存储层。

默认使用内存存储，可选 JSON 文件持久化。
不引入数据库依赖，保持框架无关。
"""

import json
import os
import threading

from .versioning import now_iso


class Store:
    """平台状态容器。"""

    def __init__(self, path=None):
        self.path = path
        self._lock = threading.RLock()
        self.state = {
            "agents": {},
            "datasets": {},
            "judges": {},
            "runs": {},
            "experiments": {},
            "reports": {},
            "blind_tasks": {},
            "observability": {
                "traces": {},
                "logs": [],
                "case_metrics": {},
                "snapshots": {},
            },
        }
        if path and os.path.exists(path):
            self.load()

    def load(self):
        """从 JSON 文件恢复状态。"""
        with self._lock, open(self.path, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        for key, value in loaded.items():
            if key in self.state:
                self.state[key] = value

    def save(self):
        """持久化状态；未设置路径时为空操作。"""
        if not self.path:
            return
        with self._lock:
            directory = os.path.dirname(os.path.abspath(self.path))
            if directory:
                os.makedirs(directory, exist_ok=True)
            temporary = self.path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(self.state, handle, ensure_ascii=False, indent=2)
            os.replace(temporary, self.path)

    @property
    def agents(self):
        return self.state["agents"]

    @property
    def datasets(self):
        return self.state["datasets"]

    @property
    def judges(self):
        return self.state["judges"]

    @property
    def runs(self):
        return self.state["runs"]

    @property
    def experiments(self):
        return self.state["experiments"]

    @property
    def reports(self):
        return self.state["reports"]

    @property
    def blind_tasks(self):
        return self.state["blind_tasks"]

    @property
    def observability(self):
        return self.state["observability"]

    def meta(self):
        """返回存储元信息。"""
        return {
            "path": self.path,
            "updated_at": now_iso(),
            "agents": len(self.agents),
            "datasets": len(self.datasets),
            "runs": len(self.runs),
            "experiments": len(self.experiments),
            "reports": len(self.reports),
        }

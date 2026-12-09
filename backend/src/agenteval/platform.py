"""平台门面：统一暴露各能力层入口。"""

from .datasets import DatasetRegistry
from .experiments import ExperimentService
from .judges import JudgeRegistry
from .observability import Observability
from .orchestration import Evaluator
from .registry import AgentRegistry
from .reporting import ReportService
from .storage import Store


class AgentEvalPlatform:
    """框架无关的平台实例，可供 API、测试或 SDK 直接复用。"""

    def __init__(self, store_path=None):
        self.store = Store(store_path)
        self.observability = Observability(self.store)
        self.agents = AgentRegistry(self.store)
        self.datasets = DatasetRegistry(self.store)
        self.judges = JudgeRegistry(self.store, self.observability)
        self.evaluator = Evaluator(
            self.store, self.agents, self.datasets, self.judges, self.observability
        )
        self.experiments = ExperimentService(self.store, self.evaluator)
        self.reports = ReportService(self.store, self.evaluator, self.observability)

    def register_runner(self, protocol, runner):
        """注册具体智能体适配器。"""
        self.agents.register_runner(protocol, runner)

    def meta(self):
        return self.store.meta()

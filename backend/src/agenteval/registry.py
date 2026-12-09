"""智能体配置注册、输入输出映射与适配器调用。"""

from .errors import ConfigError, ConflictError, NotFoundError
from .versioning import new_version, now_iso

_MISSING = object()

REQUIRED_FIELDS = [
    "id",
    "protocol",
    "parameters",
    "input_mapping",
    "output_mapping",
    "dimensions",
]


def get_path(data, path, default=None):
    """按点号路径读取嵌套字典值。"""
    current = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def echo_runner(parameters, inputs):
    """默认适配器：无外部依赖的回显智能体，用于验证通用流程。"""
    if parameters.get("raise_error"):
        raise RuntimeError(parameters["raise_error"])
    if parameters.get("timeout"):
        raise TimeoutError("智能体调用超时")
    prefix = parameters.get("prefix", "")
    cost = float(parameters.get("cost", 0.0))
    return {
        "text": "{}{}".format(prefix, inputs.get("prompt", "")),
        "usage": {"cost": cost},
    }


class AgentRegistry:
    """管理智能体配置版本，并通过协议分发到具体适配器。"""

    def __init__(self, store):
        self.store = store
        self.runners = {"echo": echo_runner}

    def register_runner(self, protocol, runner):
        """注册新的协议适配器，具体智能体差异由此隔离。"""
        if not protocol or not callable(runner):
            raise ConfigError([{"field": "protocol", "message": "协议与适配器必须有效"}])
        self.runners[protocol] = runner

    def validate(self, config):
        """校验配置并返回字段级错误列表。"""
        errors = []
        for field in REQUIRED_FIELDS:
            if field not in config or config[field] is None:
                errors.append({"field": field, "message": "缺少必填字段"})
            elif field in ("id", "protocol") and not config[field]:
                errors.append({"field": field, "message": "缺少必填字段"})
            elif field in ("input_mapping", "output_mapping") and not config[field]:
                errors.append({"field": field, "message": "缺少必填字段"})
        for field in ("parameters", "input_mapping", "output_mapping"):
            if field in config and not isinstance(config[field], dict):
                errors.append({"field": field, "message": "必须为对象"})
        if "dimensions" in config and not isinstance(config["dimensions"], list):
            errors.append({"field": "dimensions", "message": "必须为数组"})
        return errors

    def register(self, config):
        """注册智能体配置；同一 id+version 不允许重复。"""
        errors = self.validate(config)
        if errors:
            raise ConfigError(errors)
        agent_id = config["id"]
        version = config.get("version") or new_version("agent")
        existing = self.store.agents.get(agent_id)
        if existing and version in existing["versions"]:
            raise ConflictError("智能体配置版本已存在", field="version")
        record = dict(config)
        record.update({"id": agent_id, "version": version, "created_at": now_iso()})
        entry = self.store.agents.setdefault(agent_id, {"versions": {}, "current": version})
        entry["versions"][version] = record
        self.store.save()
        return record

    def get(self, agent_id, version=None):
        """获取指定版本配置；未指定版本时使用当前版本。"""
        entry = self.store.agents.get(agent_id)
        if not entry:
            raise NotFoundError("智能体不存在: {}".format(agent_id), target=agent_id)
        resolved = version or entry["current"]
        if resolved not in entry["versions"]:
            raise NotFoundError(
                "智能体版本不存在: {}@{}".format(agent_id, resolved), target=resolved
            )
        return entry["versions"][resolved]

    def list_versions(self, agent_id):
        """列出智能体全部版本。"""
        entry = self.store.agents.get(agent_id)
        if not entry:
            raise NotFoundError("智能体不存在: {}".format(agent_id), target=agent_id)
        return {
            "id": agent_id,
            "current": entry["current"],
            "versions": sorted(entry["versions"].values(), key=lambda item: item["version"]),
        }

    def set_current(self, agent_id, version):
        """切换当前版本，历史版本保持不变。"""
        self.get(agent_id, version)
        self.store.agents[agent_id]["current"] = version
        self.store.save()
        return self.store.agents[agent_id]

    def map_input(self, config, case):
        """按配置把用例字段映射为智能体输入。"""
        inputs = dict(config.get("parameters", {}).get("static_inputs", {}))
        for target, path in config.get("input_mapping", {}).items():
            inputs[target] = get_path(case, path)
        return inputs

    def map_output(self, config, raw_output):
        """按配置把智能体输出映射为平台统一字段。"""
        mapped = {}
        for target, path in config.get("output_mapping", {}).items():
            value = get_path(raw_output, path, _MISSING)
            if value is _MISSING:
                raise ConfigError([{"field": "output_mapping.{}".format(target),
                                    "message": "智能体输出缺少字段 {}".format(path)}])
            mapped[target] = value
        return mapped

    def call(self, config, inputs):
        """调用协议对应的适配器。"""
        protocol = config.get("protocol")
        runner = self.runners.get(protocol)
        if not runner:
            raise ConfigError([{"field": "protocol", "message": "未注册的协议: {}".format(protocol)}])
        return runner(config.get("parameters", {}), inputs)

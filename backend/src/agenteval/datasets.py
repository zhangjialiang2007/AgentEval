"""数据集与 Golden 用例管理。

数据集版本发布后不可变；任何变更都通过创建新版本完成。
"""

import random

from .errors import ConfigError, ConflictError, NotFoundError
from .versioning import now_iso


class DatasetRegistry:
    """管理不可变数据集版本。"""

    def __init__(self, store):
        self.store = store

    def validate_cases(self, cases):
        """校验 Golden 用例必须具备判定依据。"""
        errors = []
        if not isinstance(cases, list) or not cases:
            return [{"field": "cases", "message": "用例集合不能为空"}]
        seen = set()
        for index, case in enumerate(cases):
            prefix = "cases[{}]".format(index)
            if not isinstance(case, dict):
                errors.append({"field": prefix, "message": "用例必须为对象"})
                continue
            case_id = case.get("id")
            if not case_id:
                errors.append({"field": prefix + ".id", "message": "缺少用例标识"})
            elif case_id in seen:
                errors.append({"field": prefix + ".id", "message": "用例标识重复"})
            else:
                seen.add(case_id)
            if "input" not in case:
                errors.append({"field": prefix + ".input", "message": "缺少用例输入"})
            if case.get("expected_output") is None and not case.get("judgment_rule"):
                errors.append({
                    "field": prefix,
                    "message": "缺少 Golden 判定依据：expected_output 或 judgment_rule",
                })
        return errors

    def create(self, name, version, cases, parent_version=None):
        """创建数据集版本。"""
        errors = []
        if not name:
            errors.append({"field": "name", "message": "缺少数据集名称"})
        if not version:
            errors.append({"field": "version", "message": "缺少数据集版本"})
        errors.extend(self.validate_cases(cases))
        if errors:
            raise ConfigError(errors)

        entry = self.store.datasets.get(name)
        if entry and version in entry["versions"]:
            raise ConflictError("数据集版本已存在，请使用新版本", field="version")
        if parent_version:
            parent = self.store.datasets.get(name)
            if not parent or parent_version not in parent["versions"]:
                raise NotFoundError("父数据集版本不存在: {}@{}".format(name, parent_version),
                                    target=parent_version)

        record = {
            "name": name,
            "version": version,
            "parent_version": parent_version,
            "cases": [dict(case) for case in cases],
            "created_at": now_iso(),
            "published": True,
        }
        dataset = self.store.datasets.setdefault(name, {"versions": {}, "current": version})
        dataset["versions"][version] = record
        self.store.save()
        return record

    def get(self, name, version=None):
        """获取数据集版本；未指定时使用当前版本。"""
        entry = self.store.datasets.get(name)
        if not entry:
            raise NotFoundError("数据集不存在: {}".format(name), target=name)
        resolved = version or entry["current"]
        if resolved not in entry["versions"]:
            raise NotFoundError("数据集版本不存在: {}@{}".format(name, resolved), target=resolved)
        return entry["versions"][resolved]

    def fork(self, name, from_version, new_version, cases=None):
        """基于旧版本创建新版本，保留父版本关联。"""
        parent = self.get(name, from_version)
        payload = cases if cases is not None else parent["cases"]
        return self.create(name, new_version, payload, parent_version=from_version)

    def export(self, name, version=None):
        """导出结构化数据集文件。"""
        dataset = self.get(name, version)
        return {
            "name": dataset["name"],
            "version": dataset["version"],
            "parent_version": dataset.get("parent_version"),
            "created_at": dataset["created_at"],
            "cases": [dict(case) for case in dataset["cases"]],
        }

    def import_data(self, data):
        """导入结构化数据集文件。"""
        if not isinstance(data, dict):
            raise ConfigError([{"field": "data", "message": "导入内容必须为对象"}])
        return self.create(
            data.get("name"),
            data.get("version"),
            data.get("cases"),
            data.get("parent_version"),
        )

    def select(self, name, version, selector=None):
        """按标签、难度、场景或抽样规则生成确定性用例清单。"""
        dataset = self.get(name, version)
        rules = dict(selector or {})
        cases = [dict(case) for case in dataset["cases"]]

        if rules.get("tags"):
            wanted = set(rules["tags"])
            cases = [case for case in cases if wanted.intersection(case.get("tags", []))]
        if rules.get("difficulty"):
            cases = [case for case in cases if case.get("difficulty") == rules["difficulty"]]
        if rules.get("scenario"):
            cases = [case for case in cases if case.get("scenario") == rules["scenario"]]
        if rules.get("sample_size") is not None:
            size = max(0, min(int(rules["sample_size"]), len(cases)))
            random.Random(rules.get("seed", 0)).shuffle(cases)
            cases = cases[:size]

        return {
            "dataset_name": name,
            "dataset_version": dataset["version"],
            "selector": rules,
            "case_ids": [case["id"] for case in cases],
            "cases": cases,
        }

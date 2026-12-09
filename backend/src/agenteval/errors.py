"""统一错误类型。

所有业务错误都携带可定位字段，便于 API 返回一致的错误格式。
"""


class ConfigError(ValueError):
    """配置校验失败。"""

    def __init__(self, errors):
        self.errors = errors
        super().__init__("配置校验失败")

    def to_dict(self):
        return {"code": "INVALID_CONFIG", "message": "配置校验失败", "errors": self.errors}


class NotFoundError(KeyError):
    """引用对象不存在。"""

    def __init__(self, message, target=None):
        self.target = target
        super().__init__(message)

    def to_dict(self):
        return {"code": "NOT_FOUND", "message": str(self), "target": self.target}


class ConflictError(ValueError):
    """对象版本冲突或重复注册。"""

    def __init__(self, message, field=None):
        self.field = field
        super().__init__(message)

    def to_dict(self):
        return {"code": "CONFLICT", "message": str(self), "field": self.field}


class StateError(RuntimeError):
    """对象当前状态不允许该操作。"""

    def to_dict(self):
        return {"code": "INVALID_STATE", "message": str(self)}

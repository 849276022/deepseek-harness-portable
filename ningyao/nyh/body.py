# -*- coding: utf-8 -*-
"""NYH 的跨入口身体事件封套。保持纯数据，不绑定 UI、QQ 或设备。"""
import datetime
import uuid


def event(kind, source, *, session=None, message=None, data=None, event_id=None, ts=None):
    """创建可跨 CLI/Web/QQ/设备传递的统一事件字典。"""
    if not isinstance(kind, str) or not kind.strip():
        raise ValueError("kind 不能为空")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source 不能为空")
    return {
        "id": event_id or uuid.uuid4().hex,
        "ts": ts or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
        "kind": kind.strip(),
        "source": source.strip(),
        "session": session,
        "message": message,
        "data": data if data is not None else {},
    }


def validate(value):
    """校验已持久化/跨设备事件的最小契约。"""
    if not isinstance(value, dict):
        return False, "事件必须是对象"
    for key in ("id", "ts", "kind", "source"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            return False, f"缺少有效字段：{key}"
    if not isinstance(value.get("data", {}), dict):
        return False, "data 必须是对象"
    return True, "ok"

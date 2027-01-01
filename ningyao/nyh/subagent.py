from . import agent, config


def resolve_provider(cfg, model=""):
    """解析指定模型；未命中时使用配置中的首选通道。"""
    try:
        cfg = cfg if isinstance(cfg, dict) else config.load()
        models = cfg.get("models", {})
        if model and isinstance(models, dict):
            pcfg = models.get(model)
            if isinstance(pcfg, dict) and all(
                pcfg.get(key) for key in ("name", "base_url", "api_key", "model")
            ):
                return agent.Provider(pcfg)
        providers = agent.providers(cfg)
        return providers[0] if providers else None
    except Exception:
        return None


def run_task(task, cfg=None, model="", max_rounds=6, timeout=300):
    """在独立会话中运行子任务。"""
    try:
        cfg = cfg if isinstance(cfg, dict) else config.load()
        provider = resolve_provider(cfg, model)
        if provider is None:
            return "子代理失败：没有可用的模型通道"

        sub_cfg = dict(cfg)
        sub_cfg["provider"] = {
            "name": provider.name,
            "base_url": provider.base_url,
            "api_key": provider.api_key,
            "model": provider.model,
        }
        sub_cfg["fallbacks"] = []

        agent_cfg = dict(sub_cfg.get("agent", {}))
        agent_cfg["max_rounds"] = max_rounds
        agent_cfg["timeout"] = timeout
        sub_cfg["agent"] = agent_cfg

        session = agent.Session(sid="sub_" + str(__import__("time").time_ns()))
        sub_agent = agent.Agent(session=session, cfg=sub_cfg, on_event=lambda *args, **kwargs: None)
        result = sub_agent.run(str(task))
        return str(result)[:4000]
    except Exception as exc:
        try:
            return "子代理失败：" + str(exc)
        except Exception:
            return "子代理失败：未知错误"


def delegate_tool_schema():
    """返回主代理可用的 delegate 工具定义。"""
    try:
        return {
            "type": "function",
            "function": {
                "name": "delegate",
                "description": "派一个子代理独立完成一个子任务（它有自己的会话和工具，不共享当前上下文）；适合查资料、跑命令、写文件这类能独立说完的活。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task": {
                            "type": "string",
                            "description": "需要子代理独立完成的任务",
                        },
                        "model": {
                            "type": "string",
                            "description": "可选模型别名，如 fast/smart",
                        },
                    },
                    "required": ["task"],
                },
            },
        }
    except Exception:
        return {}


def t_delegate(task, model="", cfg=None):
    """执行 delegate 工具调用。"""
    try:
        return run_task(task, cfg=cfg, model=model)
    except Exception as exc:
        try:
            return "子代理失败：" + str(exc)
        except Exception:
            return "子代理失败：未知错误"
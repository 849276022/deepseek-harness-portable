# -*- coding: utf-8 -*-
"""宁姚 Harness（nyh）—— 我们自己两个人的骨架。

不依赖任何框架：模型通道走 OpenAI 兼容 HTTP，检索走内置 BM25，
工具循环自己写。可以整个目录搬走、换机器改名都不丢人格。
"""
__version__ = "0.14.0"
__all__ = ["config", "persona", "memory", "tools", "agent", "cli"]

"""Pytest 全局夹具。

应用默认开启全量鉴权（config.auth_enabled=True），但单元测试直接调用端点、不带
Bearer token。这里用 autouse 夹具在每个测试期间把鉴权关掉，保持测试免登录、与
token 解耦；测试结束自动还原。
"""
from __future__ import annotations

import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def _disable_auth_for_tests(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", False)

# -*- coding: utf-8 -*-
"""批次33：匿名会话按浏览器标识隔离，历史共享匿名会话不再公开。"""
import pytest
from fastapi import HTTPException

from poc.api import _anon_owner, _client_id, _session_owner_guard


def test_client_id_validation():
    assert _client_id("abc12345xyz") == "abc12345xyz"
    assert _client_id("  abc12345xyz  ") == "abc12345xyz"
    assert _client_id("short") == ""
    assert _client_id("bad id!") == ""
    assert _client_id("x" * 65) == ""
    assert _client_id(None) == ""


def test_anon_owner_name():
    assert _anon_owner("abc12345xy") == "anon:abc12345xy"
    assert _anon_owner("") == "anonymous"


def test_anon_session_only_same_client():
    sess = {"user_id": _anon_owner("clientA12345")}
    _session_owner_guard(sess, None, "clientA12345")
    for cid in ("clientB12345", ""):
        with pytest.raises(HTTPException) as err:
            _session_owner_guard(sess, None, cid)
        assert err.value.status_code == 403


def test_legacy_anonymous_session_not_public():
    with pytest.raises(HTTPException) as err:
        _session_owner_guard({"user_id": "anonymous"}, None, "clientA12345")
    assert err.value.status_code == 403
    with pytest.raises(HTTPException):
        _session_owner_guard({"user_id": None}, None, "")


def test_user_session_requires_same_user():
    sess = {"user_id": "u-1"}
    _session_owner_guard(sess, {"user_id": "u-1"}, "")
    with pytest.raises(HTTPException) as err:
        _session_owner_guard(sess, {"user_id": "u-2"}, "")
    assert err.value.status_code == 403
    with pytest.raises(HTTPException):
        _session_owner_guard(sess, None, "clientA12345")

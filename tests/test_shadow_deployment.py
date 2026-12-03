from dataclasses import replace
from types import SimpleNamespace

import pytest

from shadow.deployment import settings
from shadow.provision import install
from shadow.store import input_relation


def authorized():
    return {"SHADOW_MODE":"production","SHADOW_ENABLED":"1","SHADOW_CLUSTER_ID":"123456",
            "SHADOW_MONITOR_ID":"9","SHADOW_REVISION":"1","SHADOW_FIRST_ID":"101","SHADOW_LAST_ID":"tail"}


def test_default_cannot_select_production_and_requires_every_authorization():
    assert settings({}).database == "sm_shadow_lab"
    env=authorized()
    assert settings(env).scope == (9,1,101,None)
    for key in set(env)-{"SHADOW_MODE"}:
        with pytest.raises(ValueError):
            settings({k:v for k,v in env.items() if k!=key})


@pytest.mark.parametrize("key,value",[
    ("SHADOW_ENABLED","true"),("SHADOW_MODE","prod"),("SHADOW_CLUSTER_ID","0"),
    ("SHADOW_CLUSTER_ID",str(2**64)),("SHADOW_MONITOR_ID","-9"),("SHADOW_REVISION","0"),
    ("SHADOW_FIRST_ID","2147483648"),("SHADOW_LAST_ID","100"),("SHADOW_LAST_ID",""),
    ("SHADOW_SCORER","forest"),("SHADOW_VERSION","v2"),("SHADOW_SHA256","a"*64)])
def test_invalid_or_experimental_deployment_rejected(key,value):
    with pytest.raises(ValueError):
        settings({**authorized(),key:value})


def test_finite_range_and_lab_cannot_provision_production():
    target=settings({**authorized(),"SHADOW_LAST_ID":"101"})
    assert target.scope == (9,1,101,101)
    with pytest.raises(ValueError):
        install(None,settings({}),"unused")
    with pytest.raises(ValueError):
        install(None,replace(target,cluster=None),"unused")


def test_unknown_database_has_no_input_relation():
    with pytest.raises(RuntimeError):
        input_relation(SimpleNamespace(info=SimpleNamespace(dbname="unconfigured")))

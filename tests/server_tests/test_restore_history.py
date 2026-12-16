"""Recover one older file as a new version without rewriting previous evidence."""
from concurrent.futures import ThreadPoolExecutor

from server.objects import object_path
from .conftest import archive, get_row, login, post, state


def history(client):
    login(client)
    s = state(client)
    v = sorted([r for r in s["versions"] if r["name"]=="第二批交付清单.pdf"], key=lambda r:r["version"])
    assert len(v)==3
    return s,v[1],v[2]


def test_restore_keeps_original_references_unchanged(client):
    before,v2,v3=history(client)
    result=post(client,'versions/'+v2["id"]+'/restore',dict(latest_version_id=v3["id"]))
    current=state(client)
    assert result["version"]==4 and result["sha256"]==v2["sha256"]
    assert result["version_id"] not in (v2["id"],v3["id"])
    assert get_row(client,"documents",v2["document_id"])["latest_version_id"]==result["version_id"]
    for name in ["projects","contracts","entries","deliveries","followups","shares"]:
        assert before[name]==current[name]
    assert v2 in current['versions'] and v3 in current['versions']
    assert next(x for x in current['versions'] if x['id']==result['version_id'])['note'].startswith('从 V2 恢复')
    assert any(x["action"]=="恢复历史版本" and x["entity_id"]==result["version_id"] and v2["id"] in x['detail']
               for x in current['audit'])
    assert client.get('/api/versions/'+v2['id']+'/download').content == client.get('/api/versions/'+result['version_id']+'/download').content
    post(client,'versions/'+v2["id"]+'/restore',dict(latest_version_id=result["version_id"]),status=409)
    assert len(state(client)["versions"])==len(before["versions"])+1


def test_only_one_simultaneous_restore(client):
    before,v2,v3=history(client)
    def run(n):
        return client.post('/api/versions/'+v2['id']+'/restore',json=dict(latest_version_id=v3["id"])).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run,range(2)))==[200,409]
    assert len(state(client)['versions'])==len(before['versions'])+1


def test_restore_forbidden_on_unshared_or_archived_material(client):
    before,v2,v3=history(client)
    route='versions/'+v2["id"]+'/restore'
    post(client,route,{},status=400)
    post(client,route,dict(latest_version_id=v3['id'],project_id='p-qinghe'),status=400)
    post(client,route,dict(latest_version_id=v2['id']),status=409)
    login(client,'sales')
    assert not any(x['id']==v2['id'] for x in state(client)['versions'])
    r=client.post('/api/'+route,json=dict(latest_version_id=v3['id']))
    assert r.status_code in (403,404)
    login(client)
    archive(client,'documents',v2['document_id'])
    post(client,route,dict(latest_version_id=v3['id']),status=409)
    assert len(state(client)['versions'])==len(before['versions'])


def test_restore_detects_damage_to_isolated_sample(client):
    before,v2,v3=history(client)
    path=object_path(client.app.state.cfg,v2['sha256'])
    path.write_bytes(b'x'*v2['size'])
    post(client,'versions/'+v2['id']+'/restore',dict(latest_version_id=v3['id']),status=409)
    assert len(state(client)['versions'])==len(before['versions'])

"""Send already-normalized local opportunity records to Nexus. Uses the Python standard library."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time
from datetime import date

PATH = "/api/resources/feed"
LIMIT = 1024 * 1024
LENGTHS = {"source":93, "external_id":160, "kind":16, "title":240, "description":18000,
           "published_on":10, "deadline":10, "region":120, "url":1200, "visibility":16}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("同一对象存在重复键名")
    return result


def normalize(raw):
    if len(raw) > LIMIT:
        raise ValueError("文件超过 1 MiB，请拆分批次")
    payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    if (not isinstance(payload, dict) or set(payload) != {"items"} or not isinstance(payload["items"], list)
            or not 1 <= len(payload["items"]) <= 100):
        raise ValueError("需要包含 1 至 100 个对象的 items 数组")
    seen = set()
    for i, item in enumerate(payload["items"],1):
        at = f"第 {i} 条"
        if not isinstance(item, dict) or set(item)-set(LENGTHS)-{"keywords"}:
            raise ValueError(at+"含未支持的字段")
        for name, length in LENGTHS.items():
            value = item.get(name, "")
            if (not isinstance(value, str) or len(value)>length or "\0" in value or
                    (name != "description" and not value.strip().isprintable())):
                raise ValueError(at+"的 "+name+" 不满足类型或长度限制")
            if name in ("source","external_id","kind","title") and not value.strip():
                raise ValueError(at+"缺少 "+name)
        pair = item["source"].strip(), item["external_id"].strip()
        if pair in seen:
            raise ValueError(at+"的来源编号重复")
        seen.add(pair)
        if item["kind"] not in ("tender","policy","research","finance"):
            raise ValueError(at+"类型不正确")
        if item.get("visibility","managers") != "managers":
            raise ValueError(at+"只能设为 managers，请在内网审核后再共享")
        keys = item.get("keywords",[])
        if not isinstance(keys,list) or len(keys)>24 or any(
                not isinstance(k,str) or not 2<=len(k.strip())<=36 or not k.isprintable() for k in keys):
            raise ValueError(at+"的关键词格式不正确")
        if not item.get("description","").strip() and not keys:
            raise ValueError(at+"需提供正文或关键词")
        url = item.get("url","")
        if url:
            from urllib.parse import urlsplit
            parts = urlsplit(url)
            if (parts.scheme not in {"https","http"} or not parts.hostname or "@" in parts.netloc or
                    "\\" in url or parts.query or parts.fragment or any(c.isspace() for c in url)):
                raise ValueError(at+"的链接须移除账号、参数及片段")
            _ = parts.port
        for field in ("published_on","deadline"):
            value = item.get(field, "")
            if value and (not re.fullmatch(r"(?:19|20|21)\d\d-\d\d-\d\d",value)
                          or date.fromisoformat(value).isoformat()!=value):
                raise ValueError(at+"有无效日期")
        if item.get("deadline") and item.get("published_on","")>item["deadline"]:
            raise ValueError(at+"的截止日期早于发布日期")
    body = json.dumps(payload,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    if len(body)>LIMIT:
        raise ValueError("序列化结果超过 1 MiB")
    return body, len(seen)


def headers(body, secret, stamp=None):
    if not re.fullmatch("[a-f0-9]{64}",secret):
        raise ValueError("请配置单独的 NEXUS_RESOURCE_FEED_SECRET")
    timestamp = str(int(time.time()) if stamp is None else stamp)
    message = b"nexus.resources.v1\n" + timestamp.encode("ascii") + b"\n" + body
    signature = hmac.new(secret.encode("ascii"),message,hashlib.sha256).hexdigest()
    return {"X-Nexus":"1", "Content-Type":"application/json", "X-Nexus-Time":timestamp,
            "X-Nexus-Signature":signature}


def push(body, port, secret):
    if not 1 <= port <= 65535:
        raise ValueError("请指定本机端口")
    # No environment proxies or redirects. Destination is fixed and independent of the input.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("POST", PATH, body, headers(body,secret))
        response = conn.getresponse()
        if response.status != 200:
            reason = {400:"字段不合规",403:"接入未启用、来源或签名有误",409:"相同来源编号的资料已变更，需管理岗复核",
                      413:"请拆分批次"}.get(response.status,"请确认脉络服务和版本")
            raise ValueError(f"HTTP {response.status}，{reason}")
        result = json.loads(response.read(1024))
        if (not isinstance(result,dict) or set(result)!={"created","unchanged"} or
                any(type(v)!=int or v < 0 for v in result.values())):
            raise ValueError("返回的条数格式不正确")
        return result
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="检查标准 JSON，可选送入同机脉络服务。默认只检查文件。")
    parser.add_argument("json_file", type=Path)
    parser.add_argument("--send", action="store_true", help="确认写入本机管理岗资料库")
    parser.add_argument("--port",type=int,default=18738,help="本机服务端口，默认 18738")
    args = parser.parse_args()
    with args.json_file.open("rb") as fp:
        body,count = normalize(fp.read(LIMIT+1))
    if not args.send:
        print(f"本地格式初检通过，共 {count} 条。未发送。")
        return
    result = push(body,args.port,os.getenv("NEXUS_RESOURCE_FEED_SECRET",""))
    if sum(result.values())!=count:
        raise ValueError("返回条数与本批不一致，请核对后重试")
    print("新增 {created} 条，跳过相同内容 {unchanged} 条。".format(**result))


if __name__ == "__main__":
    try:
        main()
    except (OSError,UnicodeError,ValueError,RecursionError,http.client.HTTPException) as e:
        print(str(e) if type(e) is ValueError else "请检查输入文件、JSON 编码及本机服务。",file=sys.stderr)
        sys.exit(1)

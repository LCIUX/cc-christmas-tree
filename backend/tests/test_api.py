"""接口端到端测试：真 FastAPI + 真 PostgreSQL（pgserver 内嵌）。

默认策略已经换成「上传即公开、事后下架」，所以这里的重点也跟着变了：
  1. 两个上传口（图片 multipart / 文字 JSON）各自的成功、必填、格式、配额行为；
  2. **成功是 201 + Location，东西当场就能在公开列表里读到**；
  3. reject 之后立刻不可见（列表没有、详情 404、图片 404），approve 能原样回来；
  4. REQUIRE_APPROVAL=1 时才回到"先审后发"，那时成功是 202 且对外不可见。
"""
from __future__ import annotations

import re

import pytest

from backend.tests import helpers
from backend.tests.conftest import ADMIN_TOKEN, IP
from backend.tests.dbprobe import query, query_one

SHA1 = re.compile(r"^[0-9a-f]{40}$")


def test_wall_likes(client, admin, unique_ip):
    photo = helpers.upload_image(client, image=helpers.unique_image(640, 480), headers=unique_ip())
    text = helpers.upload_text(client, headers=unique_ip())
    a, b = "a" * 32, "b" * 32
    for result in (photo, text):
        key = result.json()["data"]["id"]
        path = f"/api/submissions/{key}/likes"
        def vote(token, **extra):
            return client.post(path, json={"token": token, **extra})
        assert vote(a).json()["data"] == {"count": 0, "liked": False}
        assert vote(a, liked=True).json()["data"] == {"count": 1, "liked": True}
        assert vote(a, liked=True).json()["data"]["count"] == 1
        assert vote(b, liked=False).json()["data"] == {"count": 1, "liked": False}
        assert vote(b, liked=True).json()["data"]["count"] == 2
        assert vote(a, liked=False).json()["data"] == {"count": 1, "liked": False}
        assert vote(b).json()["data"] == {"count": 1, "liked": True}
        assert vote("bad", liked=True).status_code == 422
        helpers.reject(client, admin, key)
        assert vote(a, liked=True).status_code == vote(a).status_code == 404


# ---------------------------------------------------------------- 图片口
def test_传图当场就公开_201_带_location(client, unique_ip):
    r = helpers.upload_image(client, image=helpers.unique_image(640, 480),
                             nickname="小路", headers=unique_ip())
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert data["status"] == "approved" and data["immediately_visible"] is True
    assert r.headers["location"] == data["location"] == f"/api/submissions/{data['id']}"

    got = client.get(f"/api/submissions/{data['id']}")
    assert got.status_code == 200, "上传即公开就该当场读得到，不该再等一步"
    assert got.json()["data"]["nickname"] == "小路"
    listing = client.get("/api/submissions?limit=5").json()["data"]
    assert data["id"] in [x["id"] for x in listing]


def test_kind_image_只回带图的_默认行为不变(client, unique_ip):
    """照片轮播需要"只有图的那几条"。表和模型里没有"内容类型"这一列
    （图和文字靠 `image_sha1` / `body` 是否为空区分），所以筛选必须落在 SQL 里——
    让前端自己翻几页去筛，文字一多就凑不满一批图。
    同时守住**默认 `kind=all` 一个字没变**（线上现在的取数走的就是默认）。
    """
    img = helpers.upload_image(client, image=helpers.unique_image(640, 480),
                               headers=unique_ip()).json()["data"]
    txt = client.post("/api/texts", json={"text": "只有一句话"},
                      headers=unique_ip()).json()["data"]

    both = client.get("/api/submissions?limit=50").json()["data"]
    assert {img["id"], txt["id"]} <= {x["id"] for x in both}, "默认列表图文都要在"

    only = client.get("/api/submissions?limit=50&kind=image").json()["data"]
    ids = {x["id"] for x in only}
    assert img["id"] in ids and txt["id"] not in ids
    assert all(x["image"] for x in only), "kind=image 里不该混进纯文字"
    assert len(only) < len(both)

    # 乱填要挡在入口，不要"未知值当成 all"悄悄放过
    assert client.get("/api/submissions?kind=%E4%B9%B1%E5%A1%AB").status_code == 422


def test_kind_text_只回写了字的(client, unique_ip):
    """第三页墙上的文字卡要"只有字的那几条"。和 kind=image 同一个理由：
    筛必须落在 SQL 里，别让前端翻页去凑。"""
    img = helpers.upload_image(client, image=helpers.unique_image(640, 480),
                               headers=unique_ip()).json()["data"]
    txt = client.post("/api/texts", json={"text": "今年也一起过冬"},
                      headers=unique_ip()).json()["data"]

    only = client.get("/api/submissions?limit=50&kind=text").json()["data"]
    ids = {x["id"] for x in only}
    assert txt["id"] in ids and img["id"] not in ids, "kind=text 里不该混进只带图的"
    assert all(x["text"] for x in only), "kind=text 里出现了空文本"
    assert client.get("/api/submissions?limit=50&kind=image").json()["data"]


def test_不带图片字段_400(client, unique_ip):
    r = helpers.upload_image(client, image=None, headers=unique_ip())
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_request"


def test_空图片文件不算上传_400(client, unique_ip):
    """用户点了选择又取消，有些浏览器仍会带一个 0 字节的 file 上来。"""
    r = helpers.upload_image(client, image=b"", headers=unique_ip())
    assert r.status_code == 400, r.text


def test_图片重编码后当场给出可用的_url(client, unique_ip):
    r = helpers.upload_image(client, image=helpers.unique_image(900, 600), headers=unique_ip())
    image = r.json()["data"]
    assert image["status"] == "approved"

    # 上传后可以直接展示，回执和公开详情仅包含相同的公开字段。
    detail = image["submission"]
    assert detail == client.get(image["location"]).json()["data"]
    assert not {"source_ip", "user_agent", "preview_url", "reject_reason"} & detail.keys()
    img = detail["image"]
    assert SHA1.match(img["url"].rsplit("/", 1)[1].split(".")[0])
    assert client.get(img["url"]).status_code == 200
    assert client.get(img["thumb_url"]).status_code == 200
    for url in (img["url"], img["thumb_url"]):
        assert "no-cache" in client.get(url).headers["cache-control"]


# ---------------------------------------------------------------- 文字口
def test_传文字当场就公开(client, unique_ip):
    r = helpers.upload_text(client, text="圣诞快乐呀", nickname="阿澄", headers=unique_ip())
    assert r.status_code == 201, r.text
    assert r.json()["data"]["submission"] is None
    item_id = r.json()["data"]["id"]
    body = client.get(f"/api/submissions/{item_id}").json()["data"]
    assert body["text"] == "圣诞快乐呀" and body["nickname"] == "阿澄"
    assert body["image"] is None


def test_文字口缺字段_422(client, unique_ip):
    for bad in ({}, {"text": ""}, {"text": "   "}):
        r = helpers.upload_text(client, raw=bad, headers=unique_ip())
        assert r.status_code in (400, 422), (bad, r.text)
        assert r.json()["error"]["code"] in ("bad_request", "unprocessable",
                                             "validation_failed")


def test_文字必须是_json_body(client, unique_ip):
    """把文字塞 multipart 发给 /api/texts 应该被挡下来，而不是悄悄当成空文本。"""
    r = client.post("/api/texts", data={"text": "走错门了"}, headers=unique_ip())
    assert r.status_code == 422, r.text
    assert "error" in r.json()


def test_控制字符被清掉_换行保留(client, unique_ip):
    r = helpers.upload_text(client, text="第一行\n\x00\x07第二行\n\n\n\n第三行",
                            headers=unique_ip())
    body = client.get(f"/api/submissions/{r.json()['data']['id']}").json()["data"]
    assert "\x00" not in body["text"] and "\x07" not in body["text"]
    assert body["text"].startswith("第一行\n")
    assert "\n\n\n" not in body["text"], "连续空行该被压成最多一个空行"


def test_默认不限长_五千字照样收(client, unique_ip):
    """2026-12-11 用户："不需要设置上限" → TEXT_MAX_LEN 默认 0 = 不限。
    这条钉住"0 是关掉，不是 0 个字都不许有"——`_clean()` 里少判一次 `cap > 0`
    整条祝福接口就全 422，而这正是最容易写错的样子。"""
    long = "圣诞快乐" * 1250          # 5000 字
    r = helpers.upload_text(client, text=long, headers=unique_ip())
    assert r.status_code == 201, r.text
    body = client.get(f"/api/submissions/{r.json()['data']['id']}").json()["data"]
    assert len(body["text"]) == 5000 and body["text"].startswith("圣诞快乐")


def test_填了TEXT_MAX_LEN才限长_并把上限说清楚(fresh_client, unique_ip):
    """闸还在，只是默认关掉：填正数就该限，且报错要把上限与实际字数说清楚。"""
    with fresh_client(text_max_len=500) as c:
        r = helpers.upload_text(c, text="祝" * 501, headers=unique_ip())
        assert r.status_code == 422, r.text
        detail = r.json()["error"]["detail"]
        assert detail["limit"] == 500 and detail["actual"] == 501
        assert "上限 500" in r.json()["error"]["message"]
        assert len(helpers.upload_text(c, text="祝" * 500, headers=unique_ip()).text) > 0


# ---------------------------------------------------------------- 下架与回收
def test_下架之后对外立刻消失_重新上架能原样回来(client, admin, unique_ip):
    img = helpers.unique_image(500, 400)
    item_id = helpers.upload_image(client, image=img, headers=unique_ip()).json()["data"]["id"]
    detail = client.get(f"/api/submissions/{item_id}").json()["data"]
    media_url = detail["image"]["url"]
    response = client.get(media_url)
    assert response.status_code == 200
    conditional = {"If-None-Match": response.headers["etag"]}
    assert client.get(media_url, headers=conditional).status_code == 304

    downed = helpers.reject(client, admin, item_id, reason="广告")
    assert downed["status"] == "rejected"
    assert client.get(media_url, headers=conditional).status_code == 404
    assert client.get(f"/api/submissions/{item_id}").status_code == 404
    assert client.get(media_url).status_code == 404, "下架后图片必须立刻不可访问"
    assert item_id not in [x["id"] for x in client.get("/api/submissions").json()["data"]]

    back = helpers.approve(client, admin, item_id)
    assert back["status"] == "approved"
    assert client.get(media_url).status_code == 200
    assert back["image"]["url"] == media_url, "重新上架不该换地址（内容没变）"


def test_下架时能带备注_重新上架后备注清掉(client, admin, unique_ip):
    item_id = helpers.upload_text(client, text="这条会被下架", headers=unique_ip()).json()["data"]["id"]
    assert helpers.reject(client, admin, item_id, "垃圾广告")["reject_reason"] == "垃圾广告"
    assert helpers.approve(client, admin, item_id)["reject_reason"] is None, \
        "重新挂上去的记录上不该留着一条旧理由"


def test_下架动作幂等(client, admin, unique_ip):
    item_id = helpers.upload_text(client, text="手抖点两下", headers=unique_ip()).json()["data"]["id"]
    first = client.post(f"/api/admin/submissions/{item_id}/reject", headers=admin)
    again = client.post(f"/api/admin/submissions/{item_id}/reject", headers=admin)
    assert first.headers["X-Status-Changed"] == "1"
    assert again.headers["X-Status-Changed"] == "0"


def test_已经没有_unpublish_这个动作(client, admin, unique_ip):
    """上传即公开的模型里"撤回到待审"没有业务含义，这个端点必须不存在（405/404）。"""
    item_id = helpers.upload_text(client, text="试试撤回", headers=unique_ip()).json()["data"]["id"]
    r = client.post(f"/api/admin/submissions/{item_id}/unpublish", headers=admin)
    assert r.status_code in (404, 405), r.text


def test_删除会带上文件回收计数(client, admin, unique_ip):
    from backend.utils import storage

    r = helpers.upload_image(client, image=helpers.unique_image(300, 300), headers=unique_ip())
    item_id = r.json()["data"]["id"]
    detail = client.get(f"/api/submissions/{item_id}").json()["data"]
    sha1 = helpers.sha1_from_url(detail["image"]["url"])
    media_dir = client.app.state.settings.media_dir
    assert storage.exists(media_dir, sha1)

    resp = client.delete(f"/api/admin/submissions/{item_id}", headers=admin)
    assert resp.status_code == 204
    assert resp.headers["X-Removed-Media-Files"] == "2"
    assert not storage.exists(media_dir, sha1)
    assert not storage.exists(media_dir, sha1, "thumb")
    assert client.get(f"/api/admin/submissions/{item_id}", headers=admin).status_code == 404


def test_删除后审计链还在但指向空(client, admin, unique_ip, pg_dsn):
    """外键是 on delete set null：记录删了，"谁被删过"这件事还得查得到。"""
    item_id = helpers.upload_text(client, text="删我也要把账留着",
                                  headers=unique_ip()).json()["data"]["id"]
    assert client.delete(f"/api/admin/submissions/{item_id}", headers=admin).status_code == 204

    row = query_one(pg_dsn, "select action, submission_id from moderation_events "
                            "where note = :note", note=f"id={item_id}")
    gone = query(pg_dsn, "select 1 from submissions where id = :i", i=item_id)
    assert not gone
    assert row is not None, "删除动作必须留下审计行"
    assert row[0] == "delete"
    assert row[1] is None


# ---------------------------------------------------------------- 先审后发（开关）
def test_打开_REQUIRE_APPROVAL_才回到先审后发(fresh_client, admin, unique_ip):
    with fresh_client(require_approval=1) as c:
        r = helpers.upload_text(c, text="这条要等审核", headers=unique_ip())
        assert r.status_code == 202, r.text
        item_id = r.json()["data"]["id"]
        assert r.json()["data"]["status"] == "pending"
        assert r.json()["data"]["immediately_visible"] is False
        assert c.get(f"/api/submissions/{item_id}").status_code == 404

        h = {"Authorization": f"Bearer {ADMIN_TOKEN}", "X-Forwarded-For": IP}
        assert helpers.approve(c, h, item_id)["status"] == "approved"
        assert c.get(f"/api/submissions/{item_id}").status_code == 200


def test_先审后发时未公开图只有签名预览能取到(fresh_client, admin, unique_ip):
    with fresh_client(require_approval=1) as c:
        r = helpers.upload_image(c, image=helpers.unique_image(metadata=True), headers=unique_ip())
        assert r.status_code == 202 and r.json()["data"]["submission"] is None
        item_id = r.json()["data"]["id"]
        detail = c.get(f"/api/admin/submissions/{item_id}", headers=admin).json()["data"]
        sha1 = helpers.sha1_from_url(detail["image"]["url"])
        assert sha1 not in r.text
        assert c.get(f"/api/media/{sha1}.webp").status_code == 404
        assert c.get(f"/api/media/{sha1}-thumb.webp").status_code == 404

        preview = c.get(detail["preview_url"])
        assert preview.status_code == 200, preview.text
        assert preview.headers["cache-control"] == "no-store"
        assert "Should-Be-Gone" not in preview.content.decode("latin-1")
        assert c.get(f"/api/preview/{sha1}.webp?token=9999.zzzz").status_code == 403


# ---------------------------------------------------------------- 图片校验与去重
def test_同一张图重复上传_409(client, unique_ip):
    raw = helpers.make_image(512, 512, salt=77)
    assert helpers.upload_image(client, image=raw, headers=unique_ip()).status_code == 201
    second = helpers.upload_image(client, image=raw, headers=unique_ip())
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "duplicate_image"


def test_下架过的图允许重新上传(client, admin, unique_ip):
    """去重规则不能把"你之前那张被下架了"变成"这张图永远进不来"。"""
    raw = helpers.make_image(480, 320, salt=88)
    item_id = helpers.upload_image(client, image=raw, headers=unique_ip()).json()["data"]["id"]
    helpers.reject(client, admin, item_id, "重拍一张")
    again = helpers.upload_image(client, image=raw, headers=unique_ip())
    assert again.status_code == 201, again.text


def test_small_upload(client, unique_ip):
    image = helpers.make_image(50, 50, salt=91)
    result = helpers.upload_image(client, image=image, headers=unique_ip())
    assert result.status_code == 201, result.text


def test_坏图片的报错码各就各位(client, unique_ip):
    cases = [
        (b"\x00\x01\x02 not an image at all", 415, "unsupported_media_type"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", 415, "unsupported_media_type"),
    ]
    for payload, status, code in cases:
        r = helpers.upload_image(client, image=payload, headers=unique_ip())
        assert r.status_code == status, (payload[:12], r.status_code, r.text[:200])
        assert r.json()["error"]["code"] == code


def test_重编码后不留身份信息(client, unique_ip):
    r = helpers.upload_image(client, image=helpers.unique_image(700, 500, metadata=True),
                             headers=unique_ip())
    body = client.get(f"/api/submissions/{r.json()['data']['id']}").json()["data"]
    assert helpers.metadata_leak(client.get(body["image"]["url"]).content) == []


def test_超大图片_413(fresh_client, unique_ip):
    with fresh_client(max_upload_bytes=4096) as c:
        big = helpers.make_image(1200, 900, salt=93)
        assert len(big) > 4096
        r = helpers.upload_image(c, image=big, headers=unique_ip())
        assert r.status_code == 413
        assert "MB" in r.json()["error"]["message"]


# ---------------------------------------------------------------- 读取与契约
def test_keyset_分页翻得干净(client, unique_ip):
    ids = [helpers.upload_text(client, text=f"分页 {i}", headers=unique_ip())
           .json()["data"]["id"] for i in range(4)]
    page1 = client.get("/api/submissions?limit=2").json()
    page2 = client.get(f"/api/submissions?limit=2&before={page1['meta']['next_before']}").json()
    got = [x["id"] for x in page1["data"]] + [x["id"] for x in page2["data"]]
    assert len(set(got)) == len(got), f"翻页出现重复：{got}"
    assert set(ids).issubset(set(got))


def test_公开响应里没有隐私字段(client, unique_ip):
    r = helpers.upload_image(client, image=helpers.unique_image(320, 240),
                             nickname="某人", headers=unique_ip())
    body = client.get(f"/api/submissions/{r.json()['data']['id']}").json()["data"]
    for forbidden in ("source_ip", "user_agent", "status", "reject_reason", "preview_url"):
        assert forbidden not in body, f"{forbidden} 不该出现在公开接口"

    admin_headers = {"Authorization": f"Bearer {ADMIN_TOKEN}", "X-Forwarded-For": IP}
    detail = client.get(f"/api/admin/submissions/{r.json()['data']['id']}",
                        headers=admin_headers).json()["data"]
    assert detail["source_ip"], "后台要能看到来源"


def test_不存在的哈希与怪名字都安静地_404(client):
    assert client.get("/api/media/" + "0" * 40 + ".webp").status_code == 404
    assert client.get("/api/media/not-a-sha1.webp").status_code == 404
    assert client.get("/api/media/..%2f..%2fetc%2fpasswd.webp").status_code in (404, 400)


def test_stats_把公开的与待审分开数(client, unique_ip):
    before = client.get("/api/stats").json()["data"]
    helpers.upload_text(client, text="统计加一", headers=unique_ip())
    after = client.get("/api/stats").json()["data"]
    assert after["approved"] == before["approved"] + 1
    assert after["pending"] == before["pending"]      # 默认策略下不该冒出 pending


def test_后台列表默认看墙上最新的_而不是空待审队列(client, admin, unique_ip):
    item_id = helpers.upload_text(client, text="墙上的默认视图", headers=unique_ip()).json()["data"]["id"]
    rows = client.get("/api/admin/submissions?limit=5", headers=admin).json()
    assert rows["meta"]["status"] == "approved"
    assert item_id in [x["id"] for x in rows["data"]]


# ---------------------------------------------------------------- 鉴权与配额
def test_后台没带令牌_401_带错_401(client):
    assert client.get("/api/admin/submissions").status_code == 401
    assert client.get("/api/admin/submissions",
                      headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/admin/submissions",
                      headers={"authorization": f"bearer {ADMIN_TOKEN}"}).status_code == 200, \
        "scheme 大小写不该影响鉴权"


def test_没配_ADMIN_TOKEN_时后台是关闭的而不是敞开的(fresh_client):
    with fresh_client(admin_token="") as c:
        r = c.get("/api/admin/submissions")
        assert r.status_code == 503
        assert "ADMIN_TOKEN" in r.json()["error"]["message"]


def test_同一个文字口也要受配额限制(fresh_client, unique_ip):
    """两个口都得过同一道闸——不然拆接口就顺手拆出一个绕过配额的口子。"""
    with fresh_client(rate_ip_day=3) as c:
        ip = {"X-Forwarded-For": "192.0.2.161"}
        for i in range(3):
            assert helpers.upload_text(c, text=f"配额 {i}", headers=ip).status_code == 201
        r = helpers.upload_text(c, text="第四条", headers=ip)
        assert r.status_code == 429, r.text
        assert r.json()["error"]["detail"]["scope"] == "ip"
        assert int(r.headers["retry-after"]) > 0


def test_图片口和文字口共用同一份额度(fresh_client, unique_ip):
    with fresh_client(rate_ip_day=2) as c:
        ip = {"X-Forwarded-For": "192.0.2.162"}
        assert helpers.upload_text(c, text="混着发第一条", headers=ip).status_code == 201
        assert helpers.upload_image(c, image=helpers.unique_image(260, 200),
                                   headers=ip).status_code == 201
        r = helpers.upload_text(c, text="混着发第三条", headers=ip)
        assert r.status_code == 429, "配额是按人算的，不是按接口算的"


def test_全站配额用尽时谁都进不来(fresh_client, unique_ip, pg_dsn):
    """全站闸是库级事实，共享测试库里有别人攒的记录，所以先把额度算准。"""
    used = query_one(pg_dsn, "select count(*) from submissions "
                             "where created_at > now() - interval '1 day'")[0]

    with fresh_client(rate_global_day=used + 1, rate_ip_day=0) as c:
        assert helpers.upload_text(c, text="全站第一位", headers=unique_ip()).status_code == 201
        r = helpers.upload_text(c, text="第二名", headers=unique_ip())
        assert r.status_code == 429, r.text
        assert r.json()["error"]["detail"]["scope"] == "global"


def test_BEHIND_PROXY_关掉时不信任_XFF(fresh_client):
    with fresh_client(behind_proxy=0, rate_ip_day=1) as c:
        first = helpers.upload_text(c, text="本机第一条",
                                    headers={"X-Forwarded-For": "192.0.2.200"})
        assert first.status_code == 201
        second = helpers.upload_text(c, text="换个 XFF 再来",
                                     headers={"X-Forwarded-For": "192.0.2.201"})
        assert second.status_code == 429, "不信 XFF 时，伪造头不该能刷额度"


def test_下架再上架不会抹掉首次上架时间(client, admin, unique_ip):
    """CASE 少一个 else 就是 NULL：每次 reject 都把 approved_at 擦掉，
    重新上架后墙上这条的日期会跳到"今天"。真机跑出来的，不是推测。
    """
    item_id = helpers.upload_text(client, text="日期不能跳", headers=unique_ip()).json()["data"]["id"]
    first = client.get(f"/api/admin/submissions/{item_id}", headers=admin).json()["data"]
    assert first["approved_at"], "上传即公开就该当场有公开时间"

    helpers.reject(client, admin, item_id, "先撤一下")
    mid = client.get(f"/api/admin/submissions/{item_id}", headers=admin).json()["data"]
    assert mid["status"] == "rejected"
    assert mid["approved_at"] == first["approved_at"], "下架不该改动首次上架时间"

    back = helpers.approve(client, admin, item_id)
    assert back["approved_at"] == first["approved_at"], "重新上架要保住原来的公开时间"


def test_后台看到的来源地址不带掩码(client, admin, unique_ip):
    """inet::text 会给单地址补 /32，列表里就变成 "203.0.113.51/32"，难看还得前端再剥。"""
    ip = {"X-Forwarded-For": "203.0.113.99"}
    item_id = helpers.upload_text(client, text="看看来源", headers=ip).json()["data"]["id"]
    got = client.get(f"/api/admin/submissions/{item_id}", headers=admin).json()["data"]["source_ip"]
    assert got == "203.0.113.99", got


def test_所有错误响应都是同一个信封(client, admin, unique_ip):
    """包括 Starlette 自己发的 404/405——前端只该有一种解析路径。

    "只有边角情况形状不一样"是最难查的那类 bug：单测全绿、真机上前端一崩。
    """
    iid = helpers.upload_text(client, text="信封检查", headers=unique_ip()).json()["data"]["id"]
    responses = [
        client.get("/api/no-such-endpoint"),                       # 路由不存在 → 404
        client.get("/api/media/not-a-sha1.webp"),                  # 业务 404
        client.delete("/api/healthz"),                             # 方法不对 → 405
        client.post("/api/texts", json={"nickname": "没内容"}),       # 缺字段 → 422
        client.post(f"/api/admin/submissions/{iid}/reject",
                    data={"reason": "x"}, headers=admin),           # content-type 不对 → 422
        client.get("/api/admin/submissions"),                       # 没令牌 → 401
    ]
    for r in responses:
        body = r.json()
        assert "error" in body, (r.status_code, body)
        assert {"code", "message"} <= set(body["error"]), body
        assert "detail" not in body, f"漏出了框架默认的 detail 信封：{body}"

    assert client.get("/api/no-such-endpoint").json()["error"]["code"] == "not_found"
    assert client.delete("/api/healthz").json()["error"]["code"] == "method_not_allowed"


def test_下架的记录在图片口也是_404_而不是_403(client, admin, unique_ip):
    """403 会泄漏"这条存在但被下架了"，一律 404。"""
    r = helpers.upload_image(client, image=helpers.unique_image(360, 240), headers=unique_ip())
    item_id = r.json()["data"]["id"]
    url = client.get(f"/api/submissions/{item_id}").json()["data"]["image"]["url"]
    helpers.reject(client, admin, item_id, "看看状态码")
    for target in (url, url.replace(".webp", "-thumb.webp"), f"/api/submissions/{item_id}"):
        got = client.get(target)
        assert got.status_code == 404, (target, got.status_code)


def test_回执里的队列字段跟着可见性走(client, fresh_client, unique_ip):
    """公开中 → queue 是 null；等审核 → 才是 {pending, notice}。

    给一个 pending=0 会让前端以为"在排队，队首就是我"，那是编出来的信息。
    """
    r = helpers.upload_text(client, text="不用排队", headers=unique_ip())
    assert r.status_code == 201
    assert r.json()["data"]["queue"] is None, r.json()["data"]

    with fresh_client(require_approval=1) as c:
        q = helpers.upload_text(c, text="要排队", headers=unique_ip()).json()["data"]
        assert q["queue"] is not None and set(q["queue"]) == {"pending", "notice"}
        assert q["queue"]["pending"] >= 1


def test_探活与清单说真话(client):
    body = client.get("/api/healthz").json()
    assert body["ok"] is True and body["db"] is True and body["admin_enabled"] is True

    data = client.get("/api").json()["data"]
    assert any("/api/uploads" in e for e in data["endpoints"])
    assert any("/api/texts" in e for e in data["endpoints"])
    assert not any("unpublish" in e for e in data["endpoints"])
    assert not any(e.endswith("POST   /api/submissions") for e in data["endpoints"])


def test_concurrent_identical_upload_preserves_both_files(client, unique_ip):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    image = helpers.unique_image(461, 353)
    start = Barrier(4, timeout=10)

    def upload(header):
        start.wait()
        return helpers.upload_image(client, image=image, headers=header)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(upload, [unique_ip() for _ in range(4)]))
    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]
    location = next(r.headers["location"] for r in results if r.status_code == 201)
    img = client.get(location).json()["data"]["image"]
    for key in ("url", "thumb_url"):
        assert client.get(img[key]).status_code == 200


def test_gc_rechecks_real_references_even_with_stale_count(client, unique_ip):
    from sqlalchemy import text
    from backend.crud import media
    from backend.services.media import discard_orphan

    r = helpers.upload_image(client, image=helpers.unique_image(451, 378), headers=unique_ip())
    img = client.get(r.headers["location"]).json()["data"]["image"]
    sha = helpers.sha1_from_url(img["url"])
    db = client.app.state.db

    async def check():
        async with db.transaction() as session:
            await session.execute(text("update media_objects set refcount=0 where sha1=:sha"), {"sha": sha})
        assert sha not in await media.orphan_hashes(db)
        assert await discard_orphan(db, client.app.state.settings, sha) == 0

    client.portal.call(check)
    assert client.get(img["url"]).status_code == 200
    assert client.get(img["thumb_url"]).status_code == 200


def test_delayed_cleanup_keeps_reuploaded_image(client, admin, unique_ip, monkeypatch):
    from backend.services import media

    raw = helpers.unique_image(428, 301)
    r = helpers.upload_image(client, image=raw, headers=unique_ip())
    img = client.get(r.headers["location"]).json()["data"]["image"]
    sha = helpers.sha1_from_url(img["url"])
    discard = media.discard_orphan

    async def postpone(*args):
        return 0

    monkeypatch.setattr(media, "discard_orphan", postpone)
    assert client.delete("/api/admin/submissions/" + str(r.json()["data"]["id"]),
                         headers=admin).status_code == 204
    assert helpers.upload_image(client, image=raw, headers=unique_ip()).status_code == 201
    state = client.app.state
    assert client.portal.call(discard, state.db, state.settings, sha) == 0
    assert client.get(img["url"]).status_code == 200
    assert client.get(img["thumb_url"]).status_code == 200

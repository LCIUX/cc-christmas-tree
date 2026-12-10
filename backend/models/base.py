"""ORM 基座：SQLAlchemy 2.0 的声明式 Base + 命名约定。

为什么这里要有命名约定：Alembic 的 autogenerate 会拿"库里的名字"和"元数据里的名字"对比。
不约定名字，未命名的约束在两边会长得不一样（一边 uq_xxx_a_b，一边 ix_xxx），
下次自动生成就会给你一条"删了再建"的迁移——那是最容易在生产上出事的一类 diff。
所以：凡是本项目里显式命名的（submissions_status_chk、submissions_active_image_key…）
都在模型里写死，剩下的走这张表。
"""
from __future__ import annotations

import ipaddress

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    # check 约束**只许用写死的名字**，不加表名前缀：
    # 库里那三条（submissions_status_chk / submissions_has_content / moderation_action_chk）
    # 是文档、审核日志和 test_layers 里按字面量去 pg_get_constraintdef 查的，
    # 加前缀会变成 ck_submissions_submissions_status_chk 这种叠字，
    # 更糟的是 Alembic 也走这张表，于是"模型和库对得上"是真的对上了，测试却查不到。
    # 没写名字的 check 约束会在这里直接报错——这正是我们要的：那说明有人偷懒没命名。
    "ck": "%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def ip_to_text(value: object) -> str | None:
    """把 inet 列的值收成纯地址字符串。

    asyncpg 把 `inet` 解码成 `ipaddress.IPv4Address/IPv6Address/IPv4Network`（不是字符串），
    而 `inet::text` 又会带回 `/32` 后缀——这条里外都脏过一次，所以统一走这个函数：
    对象就 str()，字符串就把host 部分剥出来，网络带掩码时也只留地址。
    写入前 api/deps.py 已经用 ipaddress 校验过，所以这里不会遇到非法值。
    """
    if value is None or isinstance(value, str) and not value:
        return None if value is None else ""
    if isinstance(value, (ipaddress.IPv4Address, ipaddress.IPv6Address,
                          ipaddress.IPv4Network, ipaddress.IPv6Network)):
        network = getattr(value, "network", None)
        return str(network.network_address if network is not None else value)
    text = str(value)
    if "/" in text:
        try:
            return str(ipaddress.ip_interface(text).ip)
        except ValueError:
            return text.split("/", 1)[0]
    return text

"""services 层：业务编排。

规则：
  * router 只碰这一层（不碰 crud、不碰 Pillow、不拼 SQL）；
  * service 收 `Settings` 和 `Database` 当显式参数，不从 request 里捞东西——
    这样单测不用起 HTTP 也能调；
  * "先落盘再写库、写库失败把文件收回来"这类顺序讲究属于业务，写在 services。
"""

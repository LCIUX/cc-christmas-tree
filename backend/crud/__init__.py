"""crud 层：唯一允许出现 SQL 的地方。

分层约定（很重要，别在 service 或 router 里"顺手写一句 SQL"）：
  * 每个函数的第一个参数要么是 `Database`/池（独立一次往返），要么是 `conn`
    （必须和别的语句共享事务时用这个，比如插 submissions 同时更新引用计数）；
  * 一律 %s 参数绑定，limit / 状态值也一样走参数，不拼字符串；
  * 返回 models 层的领域对象，不把裸 dict 递给 service；
  * 分页只用 keyset（before=<上一页最后一条 id>），不用 OFFSET——
    墙上东西一多，OFFSET 又慢又会在并发插入时漏图/重图。
"""

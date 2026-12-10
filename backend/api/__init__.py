"""api 层：HTTP 的形状。

router 只做四件事：解析参数、调 service、把结果装进 schemas、声明状态码。
一旦出现 `await conn.execute(...)` 或者 `Image.open(...)`，就说明这一层写脏了。
"""

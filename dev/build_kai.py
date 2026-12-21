"""从现有完整楷体生成按需加载的 WOFF2。运行环境需安装 fonttools[woff]。"""

from hashlib import sha256
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
FONTS = FRONTEND / "assets" / "fonts"
SOURCE = FONTS / "xmas-kai.woff2"
CSS = FRONTEND / "site.css"
START, END = "/* XMasKai:start */", "/* XMasKai:end */"

# 表单文案、常见祝福及标点合并为首包。其余字符全部保留，按码位分成六组。
GREETINGS = """
写一段祝福 分享张照片 送出 已 星星收到你的啦 正在传稍等下没上去
这好像不是图片文件 超过限换小点 网络断了或者后端还线再试次取消
什么都填呀 经墙太大格式支持 内容合看看提示 今天得有多歇会儿服务暂就绪
选吧 哪怕只句呢 效提交回执请确认失败 审核通过 谢谢 留言文字成功
欢唱圣诞节快乐 生日 新年元旦 冬至 除夕春节 平安夜 许愿 岁岁年年
万事如意 心想事成 永远开心 幸福美满 身体健康 工作顺利 学业进步 天天向上
梦想成真 好运常伴左右 吉祥 大吉大利 前程似锦 一帆风顺 顺遂喜乐 财源滚滚
越来越漂亮 甜甜蜜蜜 健健康康 平平安安 元气满满 万事胜意 万物可爱 未来可期
我爱你 喜欢 朋友 宝贝 家人 爸妈兄弟姐妹 亲爱的 男孩女孩 小公主 先生女士
宝藏 我们大家都要好好的 珍惜相遇 陪伴 一起长大 白头到老 余生有幸 期待明天
很高兴认识你 能够遇见 感谢所有温暖与感动 有你真好 一直陪着我 每个日日夜夜
希望所有的美好和幸福都如约而至 愿你被世界温柔以待 所念皆如愿 所行皆坦途
无忧无虑 顺顺利利 越来越棒 加油努力成长 闪闪发光 保持热爱 奔赴山海
今年下个明年此刻时光未来从现在开始永远充满惊喜浪漫 幸福一直延续
蓝色粉红圣诞树雪花下雪白色礼物苹果糖果铃铛鹿老人月亮星空爱心拥抱光芒
愿新的一年里 健康幸福一切顺利 不止今天 快乐每一天 真诚祝愿笑口常开
记得照顾自己 不管怎样 都在身边 让我们把每个瞬间留住 最重要的人 是谁
在这个特别的日子里 送给最可爱的你 一份来自远方的祝福 想念 有缘相见
谢谢你的到来 祝愿你快乐哟 哈哈嘿啊哦嗯哇呀呢吗呐哒耶喔也就是可以还有
"""


def unicode_ranges(codepoints):
    """合并连续码位，减少 CSS 大小。"""
    ranges = []
    for point in sorted(codepoints):
        if ranges and ranges[-1][1] + 1 == point:
            ranges[-1][1] = point
        else:
            ranges.append([point, point])
    return ",".join(f"U+{a:X}-{b:X}" if a != b else f"U+{a:X}" for a, b in ranges)


def build():
    css = CSS.read_text(encoding="utf-8")
    before, after = css[:css.index(START)], css[css.index(END) + len(END):]
    source = TTFont(SOURCE)
    cmap = source.getBestCmap()
    common = {cp for cp in cmap if not 0x4E00 <= cp <= 0x9FFF or chr(cp) in GREETINGS}
    other = sorted(cmap.keys() - common)
    size = (len(other) + 5) // 6
    groups = [("common", common, common)]
    for index, start in enumerate(range(0, len(other), size), 1):
        points = other[start:start + size]
        # 区间互斥，避免输入常用字时同时下载其所在的扩展包。
        groups.append((str(index), points, set(range(points[0], points[-1] + 1)) - common))

    rules = [START]
    covered = set()
    for label, points, ranges in groups:
        font = TTFont(SOURCE, recalcTimestamp=False)
        task = subset.Subsetter(options=subset.Options(name_IDs=["*"]))
        task.populate(unicodes=points)
        task.subset(font)
        path = FONTS / f"xmas-kai-{label}.woff2"
        font.save(path)
        part = TTFont(path)
        chars = part.getBestCmap()
        assert set(chars) == set(points) == (ranges & cmap.keys())
        assert not covered.intersection(chars)
        assert part["head"].unitsPerEm == source["head"].unitsPerEm
        assert part["hhea"].ascent == source["hhea"].ascent
        assert part["hhea"].descent == source["hhea"].descent
        outlines, original = part["glyf"], source["glyf"]
        for code, glyph in chars.items():
            assert part["hmtx"][glyph] == source["hmtx"][cmap[code]]
            # 比较轮廓点及各条轮廓的端点，字形编号允许重新排列。
            assert outlines[glyph].getCoordinates(outlines)[:2] == original[cmap[code]].getCoordinates(original)[:2]
        covered.update(chars)
        version = sha256(path.read_bytes()).hexdigest()[:10]
        rules.append(
            f'@font-face{{font-family:"XMasKai";src:url("assets/fonts/{path.name}?v={version}") format("woff2"),'
            'url("assets/fonts/xmas-kai.woff2?v=20261211b") format("woff2");'
            f'font-weight:400;font-display:swap;unicode-range:{unicode_ranges(ranges)}}}'
        )
        print(path.name, len(chars), path.stat().st_size)
    assert covered == cmap.keys()
    rules.append(END)
    CSS.write_bytes((before + "\n".join(rules) + after).encode("utf-8"))


if __name__ == "__main__":
    build()

"""Build a fictional tutor package or an optional exam handout. No models or network required."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "course-study/scripts"), str(ROOT / "tests")]

import course
import evidence
import export
import synthesis
from sample import png  # Reuse the five-column illustration from the synthetic tests.


def demo(root, handbook=False):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    chapter = "第一章　描述统计"
    course.init(root, "湖畔观测站 · 统计学入门")
    profile = course.read(root / course.PROFILE)
    profile["outline"] = "两节虚构课堂，演示如何从原话判断考试要求。"
    profile["notices"] = ["模拟通知（6 月 8 日）　本次小测考第一章，计算 10 分，简答 5 分。"]
    profile["profile"]["exam_context"] = "同学记得还要画图，未经确认。"
    course.write(root / course.PROFILE, profile)
    lessons = [
        ("L01", "典型值", "00:03:10 五天降水量依次是 6、3、4、52、5 毫米。先算均值和中位数。\n"
         "00:04:20 这次要会解释哪一个更能反映典型的一天。只写数值可不够。\n"
         "00:06:30 如果观测天数是偶数，排序后要取中间两项的平均值。",
         "00:04:20 注意题目问的是典型水平，答题时还要解释选择。"),
        ("L02", "变化与读图", "00:01:12 上节课的 52 换成 520，你能不重新求和就看出均值变了多少吗？\n"
         "00:08:40 这是另一周的柱形图。注意共同基线，留意纵轴有没有刻度。\n"
         "00:10:20 极差等于最大值减最小值，今天顺带了解一下。",
         "00:01:12 追问单个观测值变化的影响。00:08:40 柱形图与第一节的数据不同。"),
    ]
    for key, title, text, marks in lessons:
        course.write(root / course.LESSONS / (key + ".json"), dict(
            id=key, title=title, chapters=[chapter], exam_text=text, marks=marks))

    chart = "02_课件与教材/另一周的观测.png"
    course.write(root / chart, png())
    evidence.see(root, chart, "从左数第四根最高。五根柱有共同基线，纵轴没有数值。")
    draft = Path(synthesis.prepare(root)["draft"])
    plan = course.read(draft)
    plan["overview"] = "用两节模拟课练习选择统计量、解释异常值和读图。所有课堂发言和题目均为虚构。"
    plan["teaching"] = (
        "老师用同一组降水量追问了两次。先让学生解释怎样选出典型的一天，再换一个读数，"
        "看他会不会先检查排序位置。L01 00:04:20 要求写理由，L02 00:01:12 是变式的来处。"
        "读图用的是另一周，别拿前面的读数给柱子标值。"
    )
    plan["exam_info"] = (
        "本次小测范围与分值见下方模拟通知。\n\n"
        "课堂提醒（L01 00:04:20）　选出典型值后还要解释理由。\n\n"
        "待核　学生记得可能要画图。L02 00:08:40 讲的是读图，不能据此认定要手绘。"
    )
    plan["chapters"][0].update(
        priority="先学", focus="均值、中位数与异常值", reason="两次课都用到了同一组观测值。",
        practice_tip="先做 Q01，再用 Q02 换数。若附《描述统计》，第 1 页对照五天读数，第 2 页看偶数个观测值取哪两项。")

    if not handbook:
        course.write(root / "02_课件与教材/随包原件/第二课/另一周的观测.png", png())
        plan["chapters"][0].pop("practice_tip")
        plan["topics"] = [
            dict(id="T1", title="选择典型值", level="S", sources=["L01", "L02"], chapters=[chapter],
                 summary="L01 00:04:20 要求解释选择，L02 00:01:12 换数再问。预计要会算并解释，不确定会换成哪组数据。"),
            dict(id="T2", title="偶数个观测值", level="A+", sources=["L01"], chapters=[chapter],
                 summary="L01 00:06:30 特别补充了偶数情形，据此推测可能换数据考查。"),
            dict(id="T3", title="读图", level="A", sources=["L02"], chapters=[chapter],
                 summary="L02 00:08:40 见第二课原图。能比较柱高，缺少刻度，不能读出具体毫米数。")]
        course.write(draft, plan)
        synthesis.publish(root, draft)
        return export.create(root,no_progress=True)

    def task(i, level, title, kind, question, answer, points, basis, refs, minutes, **extra):
        return dict(id=f"K{i}", qid=f"Q{i:02}", title=title, level=level,
                    method="闭卷试答", type=kind, goal=points[-1], question=question, answer=answer,
                    points=points, basis=basis, evidence=refs, forecast="推断",
                    sprint=dict(minutes=minutes), **extra)

    cards = [
        task(1, "S", "选择典型值", "计算＋简答",
             "五天降水量为 6、3、4、52、5 mm。求均值和中位数。哪个更能代表典型的一天？为什么？",
             "均值为 70 ÷ 5 = 14 mm。排序得 3、4、5、6、52，中位数为 5 mm。"
             "52 mm 拉高了均值，中位数受这一极端读数的影响较小，更能代表这五天的典型水平。",
             ["算出均值并标明单位", "先排序再取中位数", "结合极端读数说明选择"],
             "老师强调还要解释选择，第二次课又改变了最大读数。", ["L01 00:03:10", "L01 00:04:20", "L02 00:01:12"], 4,
             detail="草稿示范（补充方法）　写两行。原顺序 6、3、4、52、5 用来求和，排序后 3、4、5、6、52 用来找中间位置。"
                    "检查一下，5 的左右各有两个数。卷面最后还要解释典型性，这是老师在 L01 00:04:20 提醒的。写两行只是辅助办法。",
             teacher_hints=["只写数值可不够。"], pitfall="不要直接把原始顺序中第三个数当作中位数。"),
        task(2, "A+", "替换单个读数", "计算",
             "把 6、3、4、52、5 mm 中的 52 换成 520，均值增加多少？中位数怎么变？",
             "均值增加 (520 − 52) ÷ 5 = 93.6 mm。最大值仍在末位，中位数仍为 5 mm。",
             ["把总量的变化除以观测次数", "说明为什么中位数不变"],
             "第二次课追问了这个变式。", ["L01 00:03:10", "L02 00:01:12"], 3,
             detail="按 L02 00:01:12 的追问，不必重新求和。只有一个数变了，总量的变化就等于新旧读数之差。"
                    "判断中位数时，观察替换后的数在排序中的位置。换掉一个读数也可能改变中间位置上的数。",
             variant=dict(question="仍用 6、3、4、52、5 mm。这次把 52 换成 2，均值和中位数各怎样变化？",
                          answer="均值变化 (2 − 52) ÷ 5 = −10 mm，从 14 降到 4 mm。重新排序得 2、3、4、5、6，中位数从 5 降到 4 mm。")),
        task(3, "A", "偶数个观测值", "计算",
             "求 8、2、4、6 的中位数。", "排序得 2、4、6、8，中位数为 (4 + 6) ÷ 2 = 5。",
             ["按大小排序", "取中间两项的平均值"], "课上专门补充了偶数情形。", ["L01 00:06:30"], 2),
        task(4, "A", "判断图表信息", "读图",
             "打开课件图。哪天的降水量最大？能读出当天的毫米数吗？",
             "第四天。五根柱共用基线，第四根最高。纵轴没有数值刻度，无法确定具体毫米数。",
             ["看共同基线并比较柱高", "判断图中能否读出数值"],
             "课堂提醒留意纵轴。", ["L02 00:08:40"], 2,
             images=[dict(path=chart, role="question", caption="第二课 · 另一周连续五天的降水量，从左至右按日期排列")]),
        task(5, "B", "极差", "填空", "6、3、4、52、5 mm 这组读数的极差为多少？",
             "52 − 3 = 49 mm。", ["用最大值减最小值"], "老师说顺带了解。", ["L01 00:03:10", "L02 00:10:20"], 1),
    ]
    cards[0]["sprint"].update(brief_minutes=2, brief="均值 14 mm，中位数 5 mm。52 mm 拉高均值，选中位数更有代表性。")
    plan["topics"] = [dict(id="T1", title="降水量分析", sources=["L01", "L02"],
                           chapters=[chapter], cards=cards)]
    course.write(draft, plan)
    synthesis.publish(root, draft)
    evidence.reconcile(root, "K4", "仅图", "虚构示例，无原始音频。", "按共同基线比较，未标数值。")
    return export.create(root,no_progress=True,formats="html")


if __name__ == "__main__":
    if len(sys.argv) != 2 and not (len(sys.argv) == 3 and sys.argv[2] == "--handbook"):
        raise SystemExit("python examples/demo.py <新目录> [--handbook]")
    print(demo(Path(sys.argv[1]), handbook="--handbook" in sys.argv))

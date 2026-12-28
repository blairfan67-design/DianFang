"""同一版岗位做法能支撑的面试和练习。题目自带的观察项不能单独开启考核。"""
import lesson
import task


def interview(standard):
    kinds = {step["kind"] for step in standard["steps"]}
    matched = {name for name, (src, _) in task.ABILITIES.items() if src in kinds}
    if not matched:
        return []
    return [name for name, (src, _) in task.ABILITIES.items()
            if name in matched or src in ("主管补充", "本题考察")]


def practice(standard):
    kinds = {step["kind"] for step in standard["steps"]}
    if "问清时间" not in kinds:
        return []
    return [name for name, kind in lesson.POINTS.items() if kind in kinds]

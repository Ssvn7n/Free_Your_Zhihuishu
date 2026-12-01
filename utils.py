import random
import time


def human_sleep(lo=3.0, hi=8.0):
    """模拟真人节奏的随机等待，返回实际等待秒数。"""
    t = random.uniform(lo, hi)
    time.sleep(t)
    return t


def jitter(base, ratio=0.3):
    """给一个基准值加正负 ratio 的抖动，避免节奏完全固定。"""
    return base * (1 + random.uniform(-ratio, ratio))

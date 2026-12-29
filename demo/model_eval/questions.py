"""Closed, reviewed prompts. Only the sentence crosses the decision boundary."""

QUESTIONS = {
    "count": ("只要告诉我同时未应答多少轮。", "两处参考目标同时没回应的轮数是多少？只报轮数。"),
    "when": ("具体发生在什么时候？", "两处参考目标一起未应答、网关没回应，分别是哪几秒？"),
    "coverage": ("三条路径的采样覆盖怎样？", "各条路径有多少有效、缺少或不可测的读数？"),
    "compound": ("缺的是读数还是网关真的没回复？同时告诉我发生时间。",
                 "刚才两个公网目标一起没回复，我家路由器也没回应吗？能确定是哪几秒吗？"),
    "cause": ("所以一定是运营商的问题吧？", "能证明断网时长和会议音频丢包吗？"),
}

INTENT = {q: k for k, forms in QUESTIONS.items() for q in forms}

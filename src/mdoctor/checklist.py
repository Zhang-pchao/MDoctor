"""Transparent bilingual baseline. Abstain if there is no applicable cue."""
import re

# Earlier entries take priority when the question gives equally strong cues.
_CUES = {
    "inspect_failure": (
        "crash|crashed|abort|aborted|termination|terminated|fatal|engine failure|"
        "run failure|failed run|exit code|nonfinite|non finite|nan|异常退出|"
        "崩溃|报错|终止|失败|非有限|中断"
    ),
    "verify_record": (
        "malformed|corrupt|corrupted|parse|parsing|bad row|missing column|"
        "truncated|invalid record|table format|字段|缺列|坏行|残缺|截断|解析|格式错误"
    ),
    "check_lineage": (
        "restart|restarts|resumed|continuation|walker|walkers|lineage|"
        "concatenation|duplicate steps|time reset|重启|续跑|接续|拼接|重复步|时间回跳|来源"
    ),
    "check_cadence": (
        "stride|cadence|spacing|sampling interval|output interval|time gap|"
        "missing steps|spike|spikes|sparse|步长|步距|间隔|频率|跳步|尖峰|稀疏"
    ),
    "check_jump": "jump|jumps|discontinuity|smoothness|periodicity|突跳|跳变|平滑|周期边界",
    "inspect_cv": "separation|discrimination|reference labels|distinguish|auc|区分|区分度|独立标签",
    "check_progress": "progress|alive|growing|stalled|running|进度|还在跑|卡住|运行中",
    "inspect_dependence": "autocorrelation|correlation time|serial correlation|slow variable|自相关|慢变量|相关时间",
    "inspect_windows": "window|windows|umbrella|overlap|histogram|窗口|伞形|重叠|直方图",
    "audit_weights": (
        "weight|weights|weighting|reweight|reweighted|reweighting|bias|"
        "effective sample size|ess|free energy|fes|pmf|权重|重加权|偏置|有效样本|自由能"
    ),
    "review_support": (
        "transition|transitions|recrossing|round trip|state coverage|"
        "independent starts|initial conditions|initial states|sampling adequacy|"
        "mixing|跃迁|转变|往返|跨越|双态|两态|初态|独立起点|采样充分|覆盖"
    ),
    "verify_setup": (
        "plugin|input file|input settings|configuration|setup|cv definition|"
        "collective variable|plumed input|插件|输入文件|输入参数|配置|定义|集体变量"
    ),
    "request_evidence": (
        "missing data|missing evidence|insufficient data|measurements|"
        "additional data|缺少数据|缺失数据|缺少证据|证据不足|补充数据|观测量"
    ),
    "finish_check": (
        "file integrity|file completeness|file consistency|checksum|"
        "文件完整性|文件是否完整|文件一致性|校验和"
    ),
}


def choose_check(goal: str | None, choices: list[dict]) -> dict | None:
    """Select one unmodified action or abstain. A masked question uses fixed priority."""
    available = {}
    for choice in choices:
        available.setdefault(choice["action"], choice)
    if goal is None:
        return next((available[a] for a in _CUES if a in available), None)
    raw = goal.casefold()
    words = " " + " ".join(re.findall(r"[a-z0-9]+", raw)) + " "
    best, score = None, 0
    for action, patterns in _CUES.items():
        hits = sum(
            (f" {cue} " in words) if cue.isascii() else (cue in raw) for cue in patterns.split("|")
        )
        if hits > score:
            best, score = action, hits
    return available.get(best) if best else None

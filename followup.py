from pathlib import Path
import re
import sys


RECORD_PATTERN = re.compile(
    r"^[ \t]*(记录[ \t]*\d+)[：:][ \t]*(.*?)(?=^[ \t]*记录[ \t]*\d+[：:]|\Z)",
    re.MULTILINE | re.DOTALL,
)
BUSINESS_PATTERN = re.compile(
    r"(?=([\u4e00-\u9fffA-Za-z0-9]{2,}?(?:店|院|馆|中心|工作室|诊所|门店|公司)))"
)
NAME_PATTERN = re.compile(r"(?:姐|经理|先生|女士|总|老师|老板)$")
SENTENCE_PATTERN = re.compile(r"(?<=[。！？!?])\s*")
STOP_CONTACT_PATTERN = re.compile(r"不要再.{0,6}(?:打|联系|来电)|(?:别再|停止).{0,6}(?:打|联系|来电)")
NOT_CONSIDERING_PATTERN = re.compile(r"(?:先|暂时|目前)?不考虑|不再考虑|拒绝合作")
HIGH_INTENT_PATTERN = re.compile(r"已签约|已下单|已确认合作|确认合作|明确同意合作|确定合作")
MEDIUM_INTENT_PATTERN = re.compile(
    r"有兴趣|感兴趣|询问|问了|问能不能|想了解|考虑|再聊|再联系|试一下|试用|合作方式|报价|进货价|看资料|看方案"
)
CONCERN_PATTERN = re.compile(
    r"担心|顾虑|不确定|不想|资金紧|资金不足|被.{0,8}伤|压货|是否压货|少拿货|风险|割韭菜|预算|负担不起|太贵|价格"
)
PROHIBITED_CLAIM_PATTERN = re.compile(r"保证.{0,8}治愈|绝对有效|包治|百分之百有效|百分百有效|根治")
UNCERTAIN_DETAIL_PATTERN = re.compile(r"好像|可能|大概|不确定|记不清|忘了问|未知")
COMMUNICATION_PATTERN = re.compile(
    r"通话|电话|跟进|联系|接通|聊了|沟通|发过|发资料|说了|演示|商量|打过|再聊|看过|案例|微信|细聊|问了|没说|约了|还没回"
)
INTENT_EXCERPT_PATTERN = re.compile(
    r"兴趣|询问|问了|问能不能|想了解|考虑|再聊|再联系|试一下|试用|合作|报价|进货价|资料|演示|拒绝"
)


def read_records(path):
    text = path.read_text(encoding="utf-8")
    records = []
    seen_ids = set()

    for match in RECORD_PATTERN.finditer(text):
        record_id = re.sub(r"\s+", "", match.group(1))
        content = match.group(2).strip()
        if record_id in seen_ids:
            raise ValueError("输入中有重复记录：{}".format(record_id))
        if not content:
            raise ValueError("{}没有记录内容。".format(record_id))
        seen_ids.add(record_id)
        records.append({"id": record_id, "content": content})

    if not records:
        raise ValueError("未找到以“记录编号：”开头的记录。")
    return records


def matching_sentences(sentences, pattern):
    matches = [
        sentence.strip()
        for sentence in sentences
        if pattern.search(sentence) and not PROHIBITED_CLAIM_PATTERN.search(sentence)
    ]
    return "；".join(dict.fromkeys(matches)) if matches else "未知"


def matching_concerns(content):
    clauses = re.split(r"[，,；;。！？!?]", content)
    matches = [clause.strip() for clause in clauses if CONCERN_PATTERN.search(clause)]
    return "；".join(dict.fromkeys(matches)) if matches else "未知"


def extract_identity(content):
    first_sentence = SENTENCE_PATTERN.split(content, maxsplit=1)[0]
    parts = [part.strip() for part in re.split(r"[，,]", first_sentence) if part.strip()]
    date_match = re.search(r"(?:\d{1,2}月\d{1,2}日|\d{1,2}[./-]\d{1,2})", first_sentence)

    name = "未知"
    name_index = -1
    for index, part in enumerate(parts):
        candidate = re.sub(r"^\d{1,2}月\d{1,2}日", "", part).strip()
        if candidate and NAME_PATTERN.search(candidate):
            name = candidate
            name_index = index
            break

    intro_parts = parts[name_index + 1:] if name_index >= 0 else []
    intro = "，".join(intro_parts)
    business_area = intro
    cue_matches = list(re.finditer(r"某|一家|一间|一个|有家", intro))
    if cue_matches:
        business_area = intro[cue_matches[-1].end():]

    business_matches = [match.group(1) for match in BUSINESS_PATTERN.finditer(business_area)]
    store_type = min(business_matches, key=len) if business_matches else "未知"

    if cue_matches:
        region = intro[:cue_matches[-1].start()].strip()
    elif store_type != "未知":
        region = intro.rsplit(store_type, 1)[0].strip()
    else:
        region = intro.strip()
    region = re.sub(r"(?:的|在|位于|店东|店主|老板)+$", "", region).strip(" ，,。；;")
    if UNCERTAIN_DETAIL_PATTERN.search(intro):
        region = "未知"
        store_type = "未知"
    elif not region or len(region) > 16:
        region = "未知"

    return {
        "称呼": name,
        "地区": region,
        "店铺类型": store_type,
        "日期": date_match.group(0) if date_match else "未知",
    }


def build_profile(record):
    content = record["content"]
    sentences = [sentence.strip() for sentence in SENTENCE_PATTERN.split(content) if sentence.strip()]
    identity = extract_identity(content)
    intent = matching_sentences(sentences, INTENT_EXCERPT_PATTERN)
    concerns = matching_concerns(content)
    communication = matching_sentences(sentences, COMMUNICATION_PATTERN)
    duration_match = re.search(r"(?:约|大约)\s*\d+\s*(?:分钟|小时)", content)
    if duration_match:
        communication = "；".join(filter(None, (communication, "通话时长：" + duration_match.group(0))))
    if identity["日期"] != "未知":
        communication = "；".join(filter(None, ("记录日期：" + identity["日期"], communication)))
    if communication == "未知":
        communication = "未知"

    if STOP_CONTACT_PATTERN.search(content) or NOT_CONSIDERING_PATTERN.search(content):
        intent_level = "暂不考虑"
        next_action = "暂停主动跟进；尊重记录中表达的意愿。后续联系时间：未知。"
        if STOP_CONTACT_PATTERN.search(content):
            next_action = "停止主动电话联系，尊重对方的联系要求。后续联系时间：未知。"
    elif HIGH_INTENT_PATTERN.search(content):
        intent_level = "高"
        next_action = "按记录中明确的合作意向推进下一步，并先确认对方方便联系的时间。具体事项：未知。"
    elif MEDIUM_INTENT_PATTERN.search(content):
        intent_level = "中"
        contact_time = re.search(
            r"(?:下周|本周|这周|明天|后天|今晚|今天晚上|月底).{0,10}(?:再聊|联系|跟进|再问|沟通|回拨|再打|打电话)",
            content,
        )
        if contact_time:
            next_action = "建议{}，具体日期未知；先确认对方是否方便，并跟进记录中尚未解决的问题。".format(
                contact_time.group(0)
            )
        elif re.search(r"(?:资料|材料|方案).{0,10}(?:看看|看过|阅读)|(?:这周|本周).{0,10}(?:看看|看资料)", content):
            next_action = "待对方看过其提到的资料后再联系；具体日期未知，联系前先确认是否方便。"
        else:
            next_action = "建议联系时间：未知；先确认对方是否愿意及何时方便联系，再跟进未解决的问题。"
        if re.search(r"开车|驾驶|行车", content):
            next_action += "确认对方已停车且方便后再通话。"
    else:
        intent_level = "低"
        next_action = "记录中没有明确的后续联系安排；建议联系时间：未知。先确认对方是否愿意继续沟通。"

    return {
        "称呼": identity["称呼"],
        "地区": identity["地区"],
        "店铺类型": identity["店铺类型"],
        "意向": intent,
        "主要顾虑": concerns,
        "已沟通内容": communication,
        "意向等级": intent_level,
        "下一步行动": next_action,
    }


def build_report(records):
    lines = ["# 跟进记录整理报告", ""]
    profiles = []
    for record in records:
        profile = build_profile(record)
        profiles.append((record, profile))
        lines.extend(["## {}（{}）".format(record["id"], profile["称呼"]), ""])
        for field in (
            "称呼",
            "地区",
            "店铺类型",
            "意向",
            "主要顾虑",
            "已沟通内容",
            "意向等级",
            "下一步行动",
        ):
            lines.append("- **{}**：{}".format(field, profile[field]))
        lines.append("")
    lines.extend(["## 意向等级汇总", ""])
    for level in ("高", "中", "低", "暂不考虑"):
        names = [profile["称呼"] for _, profile in profiles if profile["意向等级"] == level]
        lines.append(
            "- **{}**：{}人；称呼：{}".format(level, len(names), "、".join(names) if names else "无")
        )
    return "\n".join(lines).rstrip() + "\n"


def main():
    desktop = Path(__file__).resolve().parent
    input_path = desktop / "followup-records.txt"
    output_path = desktop / "followup-report.md"

    try:
        records = read_records(input_path)
        report = build_report(records)
        output_path.write_text(report, encoding="utf-8")
    except (OSError, ValueError) as error:
        print("整理失败：{}".format(error), file=sys.stderr)
        return 1

    print(report, end="")
    print("报告已保存：{}".format(output_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())

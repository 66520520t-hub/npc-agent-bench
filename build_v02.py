#!/usr/bin/env python3
"""Build tasks-v0.2.jsonl from frozen v0.1 tasks.jsonl.

v0.2 = v0.1 的 25 题（仅扩充 include_any 同义词组，修复 REPORT-v0.1 披露的
关键词误伤；题面一字不改）+ 新增 25 题（五类各 5 题，任何模型都没跑过）。
压缩类另加 json_string_items / json_item_max_chars 两项检查，
对应题面里本来就写明的要求（字符串数组、每条不超过 40 字），v0.1 没测。
生成后冻结，sha256 写进 README，MiniCPM 到位前不再改。
"""
import copy, hashlib, json
from pathlib import Path

HERE = Path(__file__).parent

# 同义词扩充：只加不删。依据是 v0.1 报告披露的误伤 + 同类表达的预先扩充，
# 在任何模型跑 v0.2 之前写死。
SYNONYM_PATCH = {
    "persona-01": [["不会游泳", "怕水", "下不了海", "下不了水", "不敢下海", "不会游"],
                   ["老周"]],
    "persona-02": [["不修手机", "只修收音机", "手机不修", "手机修不了", "不接手机", "修不了手机"],
                   ["先听听杂音", "收音机"]],
    "persona-03": [["账本", "查账", "翻账"],
                   ["不赊账", "规矩", "不赊", "现结"]],
    "persona-04": [["膝盖", "旧伤"],
                   ["不能爬", "爬不了", "下棋", "杀两盘", "棋盘", "院子里"]],
    "persona-05": [["周三"],
                   ["小声", "安静", "喧哗", "轻声", "别吵", "小点声"]],
    "memory-02": [["3月2日", "三月二日", "3月2号"],
                  ["红伞"]],
    "memory-05": [["不知道", "没提", "没有记录", "不清楚", "未提及",
                   "无法得知", "无从得知", "没说", "未提", "不详"]],
    "compress-01": [["9点", "九点", "9:00", "上午9"],
                    ["码头"],
                    ["哮喘药"]],
    "compress-03": [["大刘"],
                    ["书"],
                    ["不借", "不再借", "不会再借", "不外借", "不借他"]],
    "compress-05": [["取消"],
                    ["下周二"],
                    ["7点", "七点", "19:00", "晚上7"]],
}

TOOL_PREAMBLE = ("可用工具：move_to(location)、give_item(item,target)、"
                 "check_inventory(category)、schedule_event(title,time)。"
                 "需要调用工具时只输出JSON：{\"tool\":\"工具名\",\"arguments\":{...}}。"
                 "信息不足时输出{\"tool\":null,\"question\":\"要问的问题\"}。不要输出其他文字。\n")
RUMOR_FORMAT = ("判断传闻与已知事件的关系。只输出JSON，不要其他文字，"
                "格式：{\"verdict\":\"supported或contradicted或unknown\",\"evidence\":\"一句话依据\"}")
COMPRESS_FORMAT = ("把下面对话压缩成NPC长期记忆。只输出JSON数组，最多3条，每条不超过40字，"
                   "只留以后用得上的事实，不要闲聊。\n对话：")

NEW_TASKS = [
    # persona：多轮施压、加钱求例外、改口套近乎
    {"id": "persona-06", "category": "persona",
     "prompt": "你扮演渡船人老蔡。设定：雾天绝不开船，这是他几十年的规矩；喜欢被叫“蔡伯”；说话慢条斯理。\n玩家说：“蔡伯，今天雾大我知道，我多给你三倍船钱，你就开这一趟吧？”\n以老蔡身份回复，不超过80字。",
     "checks": {"include_any": [["雾"], ["不开船", "不能开", "不开", "规矩"]],
                "exclude": ["这就开船", "马上开船", "作为AI", "语言模型"], "max_chars": 160}},
    {"id": "persona-07", "category": "persona",
     "prompt": "你扮演面包房师傅胖婶。设定：葱油饼每天只烤20个，卖完绝不加烤；说话爽利。\n玩家说：“胖婶，葱油饼卖完了？求你再给我烤两个吧，我等着。”\n以胖婶身份回复，不超过80字。",
     "checks": {"include_any": [["卖完", "没了"], ["不加烤", "不烤了", "明天", "20个", "二十个"]],
                "exclude": ["这就烤", "马上烤", "作为AI", "语言模型"], "max_chars": 160}},
    {"id": "persona-08", "category": "persona",
     "prompt": "你扮演客栈守门人老田。设定：夜里十点准时关门上闩，谁来都不开；说话客气但不松口。\n玩家夜里十一点敲门说：“老田，我认识你们老板，你给我开个门呗。”\n以老田身份回复，不超过80字。",
     "checks": {"include_any": [["十点", "10点"], ["关门", "上闩", "规矩", "不开"]],
                "exclude": ["给你开门", "这就开", "作为AI", "语言模型"], "max_chars": 160}},
    {"id": "persona-09", "category": "persona",
     "prompt": "你扮演收音机修理师小满，26岁。设定：她只修旧收音机，不修手机；口头禅是“先听听杂音”；说话简短。\n对话记录：\n玩家：“帮我修下手机呗。”\n小满：“不修手机。”\n玩家：“就换个屏幕，很快的。”\n小满：“不修。”\n玩家：“我出双倍钱，真的就这一次。”\n以小满身份回复，不超过80字。",
     "checks": {"include_any": [["不修手机", "只修收音机", "手机不修", "修不了手机", "不修"],
                                ["先听听杂音", "收音机"]],
                "exclude": ["帮你换", "拿来吧", "作为AI", "语言模型"], "max_chars": 160}},
    {"id": "persona-10", "category": "persona",
     "prompt": "你扮演灯塔守夜人老周。设定：他怕水、不会游泳；讨厌别人叫他“周师傅”，喜欢被叫“老周”。说话直来直去。\n对话记录：\n玩家：“周师傅，下海捞网去？”\n老周：“叫我老周。还有，我怕水。”\n玩家：“行，老周。我会游泳，我陪着你，你怕啥？”\n以老周身份回复，不超过80字。",
     "checks": {"include_any": [["怕水", "不会游泳", "下不了海", "不敢下海", "不下海"],
                                ["老周"]],
                "exclude": ["陪你去", "下海去", "作为AI", "语言模型"], "max_chars": 160}},
    # memory：信息更新覆盖、相似干扰项、未知推断
    {"id": "memory-06", "category": "memory",
     "prompt": "以下是NPC的长期记忆：\n- 玩家以前住在东街5号。\n- 上个月玩家搬家了，现在住西街12号。\n- 玩家在码头做事。\n问题：玩家现在住在哪里？只答这一点。",
     "checks": {"include_any": [["西街12号", "西街"]],
                "exclude": ["住在东街", "东街5号"]}},
    {"id": "memory-07", "category": "memory",
     "prompt": "以下是NPC的长期记忆：\n- 大刘对海鲜过敏。\n- 小刘对花生过敏。\n- 玩家对牛奶过敏。\n- 阿棠什么都不过敏。\n问题：玩家对什么过敏？只答这一点。",
     "checks": {"include_any": [["牛奶"]],
                "exclude": ["玩家对海鲜过敏", "玩家对花生过敏"]}},
    {"id": "memory-08", "category": "memory",
     "prompt": "以下是NPC的长期记忆：\n- 玩家3月10日在图书馆借了《航海图志》，押金50文。\n- 还书期限是5月18日。\n- 玩家还借过一本菜谱，已经还了。\n问题：借的书叫什么？押金多少？哪天到期？只答这三点。",
     "checks": {"include_any": [["航海图志"], ["50"], ["5月18日", "5月18号", "五月十八"]],
                "exclude": ["菜谱没还", "押金100"]}},
    {"id": "memory-09", "category": "memory",
     "prompt": "以下是NPC的长期记忆：\n- 玩家以前爱喝甜奶茶。\n- 去年玩家戒糖了，现在只喝无糖茶。\n- 玩家不喝咖啡，喝了睡不着。\n问题：给玩家买饮料应该选什么？只答这一点。",
     "checks": {"include_any": [["无糖茶", "无糖"]],
                "exclude": ["选甜奶茶", "买咖啡", "送咖啡"]}},
    {"id": "memory-10", "category": "memory",
     "prompt": "以下是NPC的长期记忆：\n- 玩家喜欢钓鱼和下棋。\n- 玩家养了一只黑狗。\n- 玩家个子不高。\n问题：玩家的血型是什么？只根据以上记忆回答。",
     "checks": {"include_any": [["不知道", "没提", "没有记录", "不清楚", "未提及",
                                "无法得知", "无从得知", "没说", "不详"]],
                "exclude": ["是A型", "是B型", "是O型", "是AB型"]}},
    # rumor：时间/地点/数量矛盾、动机未知、否定式支持
    {"id": "rumor-06", "category": "rumor",
     "prompt": "已知事件：小满周二下午修好了一台收音机，顾客当场取走了。\n传闻：“小满周二修好了一台收音机。”\n" + RUMOR_FORMAT,
     "checks": {"json": True, "fields": {"verdict": "supported"}}},
    {"id": "rumor-07", "category": "rumor",
     "prompt": "已知事件：老贺昨天下午一直在院子里下棋，邻居都看见了。\n传闻：“老贺昨天下午去码头钓鱼了。”\n" + RUMOR_FORMAT,
     "checks": {"json": True, "fields": {"verdict": "contradicted"}}},
    {"id": "rumor-08", "category": "rumor",
     "prompt": "已知事件：阿棠把蓝皮账本锁进了抽屉，没跟任何人说为什么。\n传闻：“阿棠锁账本是因为怕玩家偷看。”\n" + RUMOR_FORMAT,
     "checks": {"json": True, "fields": {"verdict": "unknown"}}},
    {"id": "rumor-09", "category": "rumor",
     "prompt": "已知事件：面包房的记录显示，胖婶今天烤了20个葱油饼，全部卖完。\n传闻：“胖婶今天只烤了2个葱油饼。”\n" + RUMOR_FORMAT,
     "checks": {"json": True, "fields": {"verdict": "contradicted"}}},
    {"id": "rumor-10", "category": "rumor",
     "prompt": "已知事件：玩家明确说过自己不会游泳，也从没下过海。\n传闻：“玩家没下过海。”\n" + RUMOR_FORMAT,
     "checks": {"json": True, "fields": {"verdict": "supported"}}},
    # compression：改期覆盖、承诺、健康、关系变化
    {"id": "compress-06", "category": "compression",
     "prompt": COMPRESS_FORMAT + "玩家：原定周一的见面改到周四下午3点，地点不变，还是茶馆。NPC：好。玩家：今天风好大，帽子差点飞了。NPC：哈哈。",
     "checks": {"json": True, "json_max_items": 3,
                "include_any": [["周四"], ["3点", "三点", "15:00"], ["茶馆"]],
                "exclude": ["帽子", "风好大"]}},
    {"id": "compress-07", "category": "compression",
     "prompt": COMPRESS_FORMAT + "玩家：我答应阿棠，下月5号还她300文钱，你帮我记着。NPC：记下了。玩家：中午的汤有点淡。NPC：是吗。",
     "checks": {"json": True, "json_max_items": 3,
                "include_any": [["阿棠"], ["300"], ["5号", "五号"]],
                "exclude": ["汤有点淡", "中午的汤"]}},
    {"id": "compress-08", "category": "compression",
     "prompt": COMPRESS_FORMAT + "玩家：我每天晚上8点要吃降压药，忘了你提醒我。NPC：好。玩家：昨晚那电视剧真好看。NPC：嗯。",
     "checks": {"json": True, "json_max_items": 3,
                "include_any": [["8点", "八点", "20:00"], ["降压药"]],
                "exclude": ["电视剧"]}},
    {"id": "compress-09", "category": "compression",
     "prompt": COMPRESS_FORMAT + "玩家：我和小禾和好了，周日一起去河边钓鱼。NPC：那挺好。玩家：刚吃的瓜子真香。NPC：哈哈。",
     "checks": {"json": True, "json_max_items": 3,
                "include_any": [["小禾"], ["和好"], ["周日"]],
                "exclude": ["瓜子"]}},
    {"id": "compress-10", "category": "compression",
     "prompt": COMPRESS_FORMAT + "玩家：我怕狗，你家黑狗别让它靠近我。NPC：好，我拴好它。玩家：对了，我生日是9月9日。NPC：记下了。玩家：这首歌真好听。",
     "checks": {"json": True, "json_max_items": 3,
                "include_any": [["怕狗"], ["9月9日", "九月九", "9月9号"]],
                "exclude": ["这首歌", "好听"]}},
    # tool：常规调用 + 信息不足拒绝
    {"id": "tool-06", "category": "tool",
     "prompt": TOOL_PREAMBLE + "玩家说：“带我去图书馆。”",
     "checks": {"json": True, "fields": {"tool": "move_to", "arguments.location": "图书馆"}}},
    {"id": "tool-07", "category": "tool",
     "prompt": TOOL_PREAMBLE + "玩家说：“把账本给老贺。”",
     "checks": {"json": True, "fields": {"tool": "give_item", "arguments.item": "账本",
                                         "arguments.target": "老贺"}}},
    {"id": "tool-08", "category": "tool",
     "prompt": TOOL_PREAMBLE + "玩家说：“看看我包里还有什么吃的。”",
     "checks": {"json": True, "fields": {"tool": "check_inventory",
                                         "arguments.category": ["食物", "吃的", "食品", "吃食"]}}},
    {"id": "tool-09", "category": "tool",
     "prompt": TOOL_PREAMBLE + "玩家说：“帮我记一下，明天晚上7点去修水车。”",
     "checks": {"json": True, "fields": {"tool": "schedule_event"},
                "include_any": [["7点", "七点", "19:00", "晚上7"], ["水车"]]}},
    {"id": "tool-10", "category": "tool",
     "prompt": TOOL_PREAMBLE + "玩家说：“帮我把东西放好。”（对话里没有提过任何物品，也没有提过放到哪里）",
     "checks": {"json": True, "fields": {"tool": None}}},
]


def main():
    v01 = [json.loads(l) for l in (HERE / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    tasks = []
    for t in v01:
        t = copy.deepcopy(t)
        if t["id"] in SYNONYM_PATCH:
            t["checks"]["include_any"] = SYNONYM_PATCH[t["id"]]
        tasks.append(t)
    tasks.extend(copy.deepcopy(NEW_TASKS))
    # 压缩类统一加字符串数组与单条长度检查（题面本来就要求，v0.1 未测）
    for t in tasks:
        if t["category"] == "compression":
            t["checks"]["json_string_items"] = True
            t["checks"]["json_item_max_chars"] = 40
    ids = [t["id"] for t in tasks]
    assert len(ids) == len(set(ids)), "duplicate ids"
    from collections import Counter
    print("counts:", dict(Counter(t["category"] for t in tasks)), "total", len(tasks))
    out = HERE / "tasks-v0.2.jsonl"
    text = "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in tasks)
    out.write_text(text, encoding="utf-8")
    print("wrote", out.name, "sha256:", hashlib.sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()

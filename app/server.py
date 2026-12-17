from __future__ import annotations

import argparse
import base64
import gc
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import fields
from pathlib import Path
from typing import Any, Dict, Optional

import soundfile as sf
import torch
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from omnivoice import OmniVoice, OmniVoiceGenerationConfig
from omnivoice.utils.lang_map import LANG_NAMES, lang_display_name
from pydantic import BaseModel

BASE = Path(__file__).resolve().parent
STATIC_DIR = BASE / "static"

# 数据目录：CLI（ovs）启动时通过 OMNIVOICE_DATA_DIR 指向 ~/.omnivoice/data，
# 让音色与产物集中托管；未设置时回退到项目目录，保持手动运行兼容。
_data_dir_env = os.environ.get("OMNIVOICE_DATA_DIR")
DATA_DIR = Path(_data_dir_env).expanduser().resolve() if _data_dir_env else BASE
OUTPUT_DIR = DATA_DIR / "outputs"
VOICES_DIR = DATA_DIR / "voices"


def _resolve_model_path() -> str:
    """按优先级定位模型：环境变量 > 项目 models/ > 旧的 ~/.omnivoice。"""
    candidates = [
        os.environ.get("OMNIVOICE_MODEL"),
        str(BASE.parent / "models" / "OmniVoice"),
        str(Path.home() / ".omnivoice" / "models" / "OmniVoice"),
    ]
    for path in candidates:
        if path and Path(path, "config.json").exists():
            return path
    # 都不存在时返回项目内默认路径，由 from_pretrained 给出清晰报错。
    return candidates[1]


MODEL_PATH = _resolve_model_path()

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
VOICES_DIR.mkdir(parents=True, exist_ok=True)

# 用户保存的自定义音色：每个音色一个 wav + 一份 index.json 元数据。
VOICES_INDEX = VOICES_DIR / "index.json"
CUSTOM_TRAITS_FILE = VOICES_DIR / "traits.json"
_voices_lock = threading.Lock()

# 生成产物元数据：每条产物一个 sidecar <name>.json，记录文本/模式/时长/时间，
# 供「资源管理」列表展示。wav 本体仍在 OUTPUT_DIR，音频文件本身不带文本。
OUTPUT_INDEX = OUTPUT_DIR / "index.json"
_outputs_lock = threading.Lock()

# 内置特质（与前端筛选器 / 保存弹窗的默认选项保持一致）
BUILTIN_TRAITS = [
    "沉稳大气", "磁性浑厚", "专业权威", "亲切自然", "活力明快", "温柔甜美",
    "成熟知性", "年轻时尚", "幽默搞怪", "性感妩媚", "娇柔可人",
]

CONFIG_KEYS = {f.name for f in fields(OmniVoiceGenerationConfig)}

PRESETS = [
    {
        "id": "lolita", "name": "萝莉音", "gender": "童声", "age": "儿童",
        "traits": ["温柔甜美", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "儿童，女，高音调", "sample": "你好呀，今天也要开心哦。",
    },
    {
        "id": "sweet", "name": "甜妹", "gender": "女声", "age": "青年",
        "traits": ["温柔甜美", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "女，青年，高音调", "sample": "你好，很高兴认识你。",
    },
    {
        "id": "mature-woman", "name": "御姐", "gender": "女声", "age": "中年",
        "traits": ["成熟知性", "磁性浑厚"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，低音调", "sample": "别急，我们慢慢来。",
    },
    {
        "id": "calm-man", "name": "沉稳大气", "gender": "男声", "age": "中年",
        "traits": ["沉稳大气", "专业权威"], "language": "中文", "dialect": "普通话",
        "instruct": "男，中年，低音调", "sample": "各位好，我们开始今天的分享。",
    },
    {
        "id": "deep-man", "name": "磁性浑厚", "gender": "男声", "age": "中年",
        "traits": ["磁性浑厚"], "language": "中文", "dialect": "普通话",
        "instruct": "男，中年，极低音调", "sample": "夜深了，听我慢慢说。",
    },
    {
        "id": "authority", "name": "专业权威", "gender": "男声", "age": "中年",
        "traits": ["专业权威", "沉稳大气"], "language": "中文", "dialect": "普通话",
        "instruct": "男，中年，中音调", "sample": "根据现有数据，结论非常明确。",
    },
    {
        "id": "warm-woman", "name": "亲切自然", "gender": "女声", "age": "中年",
        "traits": ["亲切自然"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，中音调", "sample": "没关系，我们一步一步来。",
    },
    {
        "id": "bright-woman", "name": "活力明快", "gender": "女声", "age": "青年",
        "traits": ["活力明快", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "女，青年，高音调", "sample": "来吧，今天也要元气满满！",
    },
    {
        "id": "funny-man", "name": "幽默搞怪", "gender": "男声", "age": "青年",
        "traits": ["幽默搞怪"], "language": "中文", "dialect": "普通话",
        "instruct": "男，青年，高音调", "sample": "哎哟，这个主意有点意思。",
    },
    {
        "id": "sichuan-girl", "name": "四川辣妹", "gender": "女声", "age": "青年",
        "traits": ["活力明快", "幽默搞怪"], "language": "中文", "dialect": "四川话",
        "instruct": "女，青年，高音调，四川话", "sample": "要得嘛，这个事情包在我身上。",
    },
    {
        "id": "dongbei-man", "name": "东北大哥", "gender": "男声", "age": "中年",
        "traits": ["幽默搞怪", "亲切自然"], "language": "中文", "dialect": "东北话",
        "instruct": "男，中年，东北话", "sample": "哎呀妈呀，这可太敞亮了。",
    },
    {
        "id": "henan-man", "name": "河南大叔", "gender": "男声", "age": "中年",
        "traits": ["亲切自然", "沉稳大气"], "language": "中文", "dialect": "河南话",
        "instruct": "男，中年，河南话", "sample": "中，咱这就开始。",
    },
    {
        "id": "cantonese-man", "name": "粤语男声", "gender": "男声", "age": "中年",
        "traits": ["亲切自然", "成熟知性"], "language": "中文", "dialect": "粤语",
        "instruct": "男，中年，中音调", "sample": "你好，今日天气真系几好。",
    },
    {
        "id": "british-man", "name": "英伦绅士", "gender": "男声", "age": "中年",
        "traits": ["专业权威", "沉稳大气"], "language": "英语", "dialect": "普通话",
        "instruct": "male, middle-aged, low pitch, british accent",
        "sample": "Good evening, it is a pleasure to speak with you.",
    },
    {
        "id": "american-woman", "name": "美式轻快", "gender": "女声", "age": "青年",
        "traits": ["活力明快", "年轻时尚"], "language": "英语", "dialect": "普通话",
        "instruct": "female, young adult, moderate pitch, american accent",
        "sample": "Hey, let us get started.",
    },
    {
        "id": "japanese-woman", "name": "日语轻柔", "gender": "女声", "age": "青年",
        "traits": ["温柔甜美", "亲切自然"], "language": "日语", "dialect": "普通话",
        "instruct": "female, young adult, moderate pitch",
        "sample": "こんにちは、よろしくお願いします。",
    },
    {
        "id": "korean-woman", "name": "韩语清亮", "gender": "女声", "age": "青年",
        "traits": ["活力明快", "年轻时尚"], "language": "韩语", "dialect": "普通话",
        "instruct": "female, young adult, high pitch",
        "sample": "안녕하세요, 반갑습니다.",
    },
    # ---- 普通话：新增音色 ----
    {
        "id": "tender", "name": "娇柔可人", "gender": "女声", "age": "青年",
        "traits": ["娇柔可人", "温柔甜美"], "language": "中文", "dialect": "普通话",
        "instruct": "女，青年，高音调", "sample": "哎呀，你来得正好嘛。",
    },
    {
        "id": "girl-next-door", "name": "邻家女孩", "gender": "女声", "age": "青年",
        "traits": ["亲切自然", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "女，青年，中音调", "sample": "嗨，好久不见啦。",
    },
    {
        "id": "lively-girl", "name": "活力少女", "gender": "女声", "age": "少年",
        "traits": ["活力明快", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "女，少年，高音调", "sample": "走啦走啦，出发咯！",
    },
    {
        "id": "witty-girl", "name": "俏皮少女", "gender": "女声", "age": "青年",
        "traits": ["幽默搞怪", "活力明快"], "language": "中文", "dialect": "普通话",
        "instruct": "女，青年，高音调", "sample": "嘿嘿，被你发现啦。",
    },
    {
        "id": "sexy-woman", "name": "性感御姐", "gender": "女声", "age": "中年",
        "traits": ["性感妩媚", "成熟知性"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，低音调", "sample": "想好了吗？再慢慢说也不迟。",
    },
    {
        "id": "intellectual-woman", "name": "知性姐姐", "gender": "女声", "age": "中年",
        "traits": ["成熟知性", "亲切自然"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，中音调", "sample": "我们换个角度看这件事。",
    },
    {
        "id": "gentle-woman", "name": "温柔姐姐", "gender": "女声", "age": "中年",
        "traits": ["温柔甜美", "亲切自然"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，中音调", "sample": "别担心，有我在呢。",
    },
    {
        "id": "soft-woman", "name": "温婉女声", "gender": "女声", "age": "中年",
        "traits": ["温柔甜美", "沉稳大气"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，低音调", "sample": "岁月静好，慢慢来就好。",
    },
    {
        "id": "husky-woman", "name": "磁性女声", "gender": "女声", "age": "中年",
        "traits": ["磁性浑厚", "成熟知性"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，极低音调", "sample": "有些故事，适合夜里讲。",
    },
    {
        "id": "anchorwoman", "name": "播音女声", "gender": "女声", "age": "中年",
        "traits": ["专业权威", "沉稳大气"], "language": "中文", "dialect": "普通话",
        "instruct": "女，中年，中音调", "sample": "各位观众，欢迎收看本期节目。",
    },
    {
        "id": "warm-man", "name": "亲切男声", "gender": "男声", "age": "中年",
        "traits": ["亲切自然"], "language": "中文", "dialect": "普通话",
        "instruct": "男，中年，中音调", "sample": "来，先坐下来喝杯茶。",
    },
    {
        "id": "bright-man", "name": "活力男声", "gender": "男声", "age": "青年",
        "traits": ["活力明快", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "男，青年，高音调", "sample": "好嘞，我们马上开始！",
    },
    {
        "id": "sunny-boy", "name": "阳光少年", "gender": "男声", "age": "少年",
        "traits": ["活力明快", "年轻时尚"], "language": "中文", "dialect": "普通话",
        "instruct": "男，少年，高音调", "sample": "今天的天气真不错呀。",
    },
    {
        "id": "young-elite", "name": "青年才俊", "gender": "男声", "age": "青年",
        "traits": ["沉稳大气", "专业权威"], "language": "中文", "dialect": "普通话",
        "instruct": "男，青年，中音调", "sample": "这个方案，我有几点想法。",
    },
    {
        "id": "warm-uncle", "name": "温暖大叔", "gender": "男声", "age": "中年",
        "traits": ["亲切自然", "磁性浑厚"], "language": "中文", "dialect": "普通话",
        "instruct": "男，中年，低音调", "sample": "孩子，慢慢来，不着急。",
    },
    {
        "id": "storyteller", "name": "说书人", "gender": "男声", "age": "中年",
        "traits": ["沉稳大气", "幽默搞怪"], "language": "中文", "dialect": "普通话",
        "instruct": "男，中年，低音调", "sample": "话说那一年，江湖风起云涌。",
    },
    {
        "id": "romantic-man", "name": "浪漫情声", "gender": "男声", "age": "青年",
        "traits": ["性感妩媚", "磁性浑厚"], "language": "中文", "dialect": "普通话",
        "instruct": "男，青年，低音调", "sample": "今晚的月色，真想和你一起看。",
    },
    # ---- 外语：新增音色 ----
    {
        "id": "british-woman", "name": "英伦淑女", "gender": "女声", "age": "中年",
        "traits": ["成熟知性", "温柔甜美"], "language": "英语", "dialect": "普通话",
        "instruct": "female, middle-aged, moderate pitch, british accent",
        "sample": "It is a pleasure to make your acquaintance.",
    },
    {
        "id": "american-man", "name": "美式阳光", "gender": "男声", "age": "青年",
        "traits": ["活力明快", "亲切自然"], "language": "英语", "dialect": "普通话",
        "instruct": "male, young adult, high pitch, american accent",
        "sample": "Hey, great to see you guys!",
    },
    {
        "id": "japanese-man", "name": "日语清朗", "gender": "男声", "age": "青年",
        "traits": ["活力明快", "年轻时尚"], "language": "日语", "dialect": "普通话",
        "instruct": "male, young adult, moderate pitch",
        "sample": "こんにちは、張り切っていきましょう。",
    },
    {
        "id": "korean-man", "name": "韩语温柔", "gender": "男声", "age": "青年",
        "traits": ["亲切自然", "磁性浑厚"], "language": "韩语", "dialect": "普通话",
        "instruct": "male, young adult, moderate pitch",
        "sample": "안녕하세요, 반가워요.",
    },
    # ---- 方言：补齐每种方言 ----
    {
        "id": "sichuan-boy", "name": "四川幺哥", "gender": "男声", "age": "青年",
        "traits": ["幽默搞怪", "亲切自然"], "language": "中文", "dialect": "四川话",
        "instruct": "男，青年，高音调，四川话", "sample": "要得嘛，莫得问题。",
    },
    {
        "id": "dongbei-woman", "name": "东北妹子", "gender": "女声", "age": "青年",
        "traits": ["幽默搞怪", "活力明快"], "language": "中文", "dialect": "东北话",
        "instruct": "女，青年，高音调，东北话", "sample": "哎呀妈呀，老敞亮了！",
    },
    {
        "id": "henan-woman", "name": "河南姑娘", "gender": "女声", "age": "青年",
        "traits": ["亲切自然", "温柔甜美"], "language": "中文", "dialect": "河南话",
        "instruct": "女，青年，中音调，河南话", "sample": "中不中？咱试试呗。",
    },
    {
        "id": "shaanxi-man", "name": "陕西老哥", "gender": "男声", "age": "中年",
        "traits": ["沉稳大气", "亲切自然"], "language": "中文", "dialect": "陕西话",
        "instruct": "男，中年，低音调，陕西话", "sample": "嘹咋咧，美滴很！",
    },
    {
        "id": "guizhou-woman", "name": "贵州姑娘", "gender": "女声", "age": "青年",
        "traits": ["温柔甜美", "亲切自然"], "language": "中文", "dialect": "贵州话",
        "instruct": "女，青年，中音调，贵州话", "sample": "你好噢，来家里坐坐嘛。",
    },
    {
        "id": "yunnan-man", "name": "云南小哥", "gender": "男声", "age": "青年",
        "traits": ["活力明快", "亲切自然"], "language": "中文", "dialect": "云南话",
        "instruct": "男，青年，中音调，云南话", "sample": "要好喽，走起！",
    },
    {
        "id": "guilin-woman", "name": "桂林妹子", "gender": "女声", "age": "青年",
        "traits": ["温柔甜美", "活力明快"], "language": "中文", "dialect": "桂林话",
        "instruct": "女，青年，高音调，桂林话", "sample": "哎呀，你来啦！",
    },
    {
        "id": "jinan-man", "name": "济南大叔", "gender": "男声", "age": "中年",
        "traits": ["沉稳大气", "亲切自然"], "language": "中文", "dialect": "济南话",
        "instruct": "男，中年，中音调，济南话", "sample": "俺济南的，欢迎你来玩。",
    },
    {
        "id": "shijiazhuang-man", "name": "石家庄大哥", "gender": "男声", "age": "中年",
        "traits": ["沉稳大气", "磁性浑厚"], "language": "中文", "dialect": "石家庄话",
        "instruct": "男，中年，低音调，石家庄话", "sample": "中！咱就这么定了。",
    },
    {
        "id": "gansu-man", "name": "甘肃汉子", "gender": "男声", "age": "中年",
        "traits": ["沉稳大气", "磁性浑厚"], "language": "中文", "dialect": "甘肃话",
        "instruct": "男，中年，低音调，甘肃话", "sample": "老家甘肃的，到家里坐坐。",
    },
    {
        "id": "ningxia-man", "name": "宁夏小伙", "gender": "男声", "age": "青年",
        "traits": ["活力明快", "亲切自然"], "language": "中文", "dialect": "宁夏话",
        "instruct": "男，青年，中音调，宁夏话", "sample": "好端端的，咱谝一谝。",
    },
    {
        "id": "qingdao-man", "name": "青岛小哥", "gender": "男声", "age": "青年",
        "traits": ["幽默搞怪", "亲切自然"], "language": "中文", "dialect": "青岛话",
        "instruct": "男，青年，中音调，青岛话", "sample": "哈啤酒，吃嘎啦，赛！",
    },
    {
        "id": "cantonese-woman", "name": "粤语女声", "gender": "女声", "age": "青年",
        "traits": ["温柔甜美", "成熟知性"], "language": "中文", "dialect": "粤语",
        "instruct": "女，青年，中音调", "sample": "你好，今日过得点啊？",
    },
]

# ---- 方言音色生成器 ----
# 官方支持的 12 种方言（来自 omnivoice.utils.voice_design._INSTRUCT_CATEGORIES）。
# 每种方言覆盖 9 个音色：童声(儿童) 1 + 男声(少年/青年/中年/老年) 4 + 女声(少年/青年/中年/老年) 4，
# 保证任意性别、任意年龄段筛选下都有对应方言音色。
_DIALECT_SPECS = [
    # (方言, id 前缀, 地域名, 示例句)
    ("四川话", "sichuan", "四川", "要得嘛，莫得问题，咱摆一摆嘛。"),
    ("东北话", "dongbei", "东北", "哎呀妈呀，这可太敞亮了！"),
    ("河南话", "henan", "河南", "中，咱这就开始，中不中？"),
    ("陕西话", "shaanxi", "陕西", "嘹咋咧，美滴很，来坐坐！"),
    ("贵州话", "guizhou", "贵州", "你好噢，来家里坐坐嘛。"),
    ("云南话", "yunnan", "云南", "要好喽，走起！"),
    ("桂林话", "guilin", "桂林", "哎呀，你来啦，坐嘛！"),
    ("济南话", "jinan", "济南", "俺济南的，欢迎你来玩。"),
    ("石家庄话", "shijiazhuang", "石家庄", "中！咱就这么定了。"),
    ("甘肃话", "gansu", "甘肃", "老家甘肃的，到家里坐坐。"),
    ("宁夏话", "ningxia", "宁夏", "好端端的，咱谝一谝。"),
    ("青岛话", "qingdao", "青岛", "哈啤酒，吃嘎啦，赛！"),
]

# (gender, gender_en, age, age_en, pitch, 称呼, traits)
_GENDER_AGE_SPECS = [
    ("童声", "child", "儿童", "child", "高音调", "小娃", ["活力明快", "年轻时尚"]),
    ("男声", "male", "少年", "teen", "高音调", "少年", ["活力明快", "年轻时尚"]),
    ("男声", "male", "青年", "young", "中音调", "小伙", ["活力明快", "亲切自然"]),
    ("男声", "male", "中年", "middle", "低音调", "大叔", ["沉稳大气", "亲切自然"]),
    ("男声", "male", "老年", "elder", "低音调", "大爷", ["沉稳大气", "磁性浑厚"]),
    ("女声", "female", "少年", "teen", "高音调", "少女", ["活力明快", "年轻时尚"]),
    ("女声", "female", "青年", "young", "高音调", "姑娘", ["温柔甜美", "活力明快"]),
    ("女声", "female", "中年", "middle", "中音调", "大姐", ["温柔甜美", "成熟知性"]),
    ("女声", "female", "老年", "elder", "低音调", "大娘", ["成熟知性", "亲切自然"]),
]

# 先移除旧的 12 种方言手写条目（粤语不在官方 12 方言内，保留），避免筛选时出现重复。
_OFFICIAL_DIALECTS = {spec[0] for spec in _DIALECT_SPECS}
PRESETS = [p for p in PRESETS if p.get("dialect") not in _OFFICIAL_DIALECTS]

for _dialect, _prefix, _region, _sample in _DIALECT_SPECS:
    for _gender, _gender_en, _age, _age_en, _pitch, _title, _traits in _GENDER_AGE_SPECS:
        # 童声的 instruct 用「女，儿童」体现童声；其余按对应性别。
        _instruct_gender = "男" if _gender == "男声" else "女"
        PRESETS.append({
            "id": f"{_prefix}-{_gender_en}-{_age_en}",
            "name": f"{_region}{_title}",
            "gender": _gender,
            "age": _age,
            "traits": list(_traits),
            "language": "中文",
            "dialect": _dialect,
            "instruct": f"{_instruct_gender}，{_age}，{_pitch}，{_dialect}",
            "sample": _sample,
        })

LANGUAGE_MAP = {
    "中文": "Chinese",
    "英语": "English",
    "日语": "Japanese",
    "韩语": "Korean",
    "法语": "French",
    "德语": "German",
    "西班牙语": "Spanish",
}

ALL_LANGUAGES = ["Auto"] + sorted(lang_display_name(n) for n in LANG_NAMES)

DESIGN_CATEGORIES = [
    {"key": "gender", "label": "性别 / Gender", "options": ["Male / 男", "Female / 女"]},
    {"key": "age", "label": "年龄 / Age", "options": [
        "Child / 儿童", "Teenager / 少年", "Young Adult / 青年",
        "Middle-aged / 中年", "Elderly / 老年",
    ]},
    {"key": "pitch", "label": "音调 / Pitch", "options": [
        "Very Low Pitch / 极低音调", "Low Pitch / 低音调", "Moderate Pitch / 中音调",
        "High Pitch / 高音调", "Very High Pitch / 极高音调",
    ]},
    {"key": "style", "label": "风格 / Style", "options": ["Whisper / 耳语"]},
    {"key": "accent", "label": "英文口音 / English Accent", "options": [
        "American Accent / 美式口音", "Australian Accent / 澳大利亚口音",
        "British Accent / 英国口音", "Chinese Accent / 中国口音",
        "Canadian Accent / 加拿大口音", "Indian Accent / 印度口音",
        "Korean Accent / 韩国口音", "Portuguese Accent / 葡萄牙口音",
        "Russian Accent / 俄罗斯口音", "Japanese Accent / 日本口音",
    ]},
    {"key": "dialect", "label": "中文方言 / Chinese Dialect", "options": [
        "Henan Dialect / 河南话", "Shaanxi Dialect / 陕西话", "Sichuan Dialect / 四川话",
        "Guizhou Dialect / 贵州话", "Yunnan Dialect / 云南话", "Guilin Dialect / 桂林话",
        "Jinan Dialect / 济南话", "Shijiazhuang Dialect / 石家庄话", "Gansu Dialect / 甘肃话",
        "Ningxia Dialect / 宁夏话", "Qingdao Dialect / 青岛话", "Northeast Dialect / 东北话",
    ]},
]

# 与官方一致：omnivoice/models/omnivoice.py 的 _NONVERBAL_PATTERN
# 共 13 个标签（源码正则与官方 README 完全吻合），不含 sniff。
PROMPT_TAGS = [
    {"tag": "[laughter]", "label": "笑声"},
    {"tag": "[sigh]", "label": "叹气"},
    {"tag": "[confirmation-en]", "label": "确认"},
    {"tag": "[question-en]", "label": "疑问 en"},
    {"tag": "[question-ah]", "label": "疑问 ah"},
    {"tag": "[question-oh]", "label": "疑问 oh"},
    {"tag": "[question-ei]", "label": "疑问 ei"},
    {"tag": "[question-yi]", "label": "疑问 yi"},
    {"tag": "[surprise-ah]", "label": "惊讶 ah"},
    {"tag": "[surprise-oh]", "label": "惊讶 oh"},
    {"tag": "[surprise-wa]", "label": "惊讶 wa"},
    {"tag": "[surprise-yo]", "label": "惊讶 yo"},
    {"tag": "[dissatisfaction-hnn]", "label": "不满"},
]

MULTI_SPEAKER_EXAMPLE = (
    "[Speaker_1]: 你好，我是说话人一。\n"
    "[Speaker_2]: 我是说话人二！\n"
    "[Speaker_1]: 很高兴认识你！"
)

app = FastAPI(title="OmniVoice Studio")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/audio", StaticFiles(directory=OUTPUT_DIR), name="audio")
app.mount("/voices", StaticFiles(directory=VOICES_DIR), name="voices")


def _pick_device() -> str:
    """自动选择推理设备：MPS(Apple) > CUDA > CPU，可用环境变量覆盖。"""
    forced = os.environ.get("OMNIVOICE_DEVICE", "").strip().lower()
    if forced in {"mps", "cuda", "cpu"}:
        return forced
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


DEVICE = _pick_device()

_state_lock = threading.Lock()
_state = {
    "model": None,
    "generating": False,
    "started_at": None,
    "device": DEVICE,
}


class GenerateRequest(BaseModel):
    mode: str
    text: str
    instruct: Optional[str] = None
    language: Optional[str] = None
    ref_audio: Optional[str] = None
    ref_text: Optional[str] = None
    voice_id: Optional[str] = None
    advanced: Optional[Dict[str, Any]] = None
    # "preview" 表示试听：产物仍落盘供本次播放，但不进入资源管理器列表
    purpose: str = "generate"


def _status() -> Dict[str, Any]:
    with _state_lock:
        model_loaded = _state["model"] is not None
        generating = _state["generating"]
        started_at = _state["started_at"]
        device = _state["device"]
    return {
        "running": model_loaded,
        "generating": generating,
        "device": device,
        "uptime": round(time.time() - started_at, 1) if started_at else 0,
    }


def _load_model() -> None:
    with _state_lock:
        if _state["model"] is not None:
            return
    model = OmniVoice.from_pretrained(
        MODEL_PATH,
        device_map=DEVICE,
        dtype=torch.float16 if DEVICE in ("mps", "cuda") else torch.float32,
        load_asr=False,
    )
    with _state_lock:
        _state["model"] = model
        _state["started_at"] = time.time()


def _unload_model() -> None:
    with _state_lock:
        _state["model"] = None
        _state["started_at"] = None
    gc.collect()
    if DEVICE == "mps" and torch.backends.mps.is_available():
        torch.mps.empty_cache()
    elif DEVICE == "cuda" and torch.cuda.is_available():
        torch.cuda.empty_cache()


def _decode_ref_audio(data_url: str) -> Path:
    """将前端上传的 data URL 落到临时文件。

    OmniVoice 用 soundfile 读参考音频，只认 wav/flac/ogg 等；m4a/mp3
    这些压缩格式本来要 librosa+ffmpeg，但系统未装 ffmpeg。这里统一用
    imageio-ffmpeg 自带的静态二进制把所有非 wav 格式转码成 wav，
    保证模型侧只需读标准 wav。
    """
    if not data_url.startswith("data:"):
        raise ValueError("参考音频格式不正确")
    header, payload = data_url.split(",", 1)
    mime = header.split(";")[0].replace("data:", "")
    is_wav = "wav" in mime or "x-wav" in mime
    ext = ".wav" if is_wav else ".m4a" if ("mp4" in mime or "mpeg4" in mime) else ".mp3" if "mpeg" in mime else ".audio"
    raw = base64.b64decode(payload)
    fd, src_path = tempfile.mkstemp(suffix=ext, prefix="refsrc_", dir=OUTPUT_DIR)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)

    if is_wav:
        return Path(src_path)

    # 非 wav：用 imageio-ffmpeg 的静态 ffmpeg 转码为 24k 单声道 wav。
    try:
        import imageio_ffmpeg
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        Path(src_path).unlink(missing_ok=True)
        raise RuntimeError(f"缺少音频解码器 imageio-ffmpeg：{exc}") from exc

    fd2, wav_path = tempfile.mkstemp(suffix=".wav", prefix="refwav_", dir=OUTPUT_DIR)
    os.close(fd2)
    try:
        result = subprocess.run(
            [ffmpeg_exe, "-y", "-loglevel", "error", "-i", src_path,
             "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", wav_path],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(f"音频转码失败：{result.stderr.strip()[:200]}")
        return Path(wav_path)
    finally:
        Path(src_path).unlink(missing_ok=True)


# ---------- 自定义音色持久化 ----------
class SaveVoiceRequest(BaseModel):
    name: str
    gender: str = "男声"
    age: str = "青年"
    traits: list[str] = []
    language: str = "中文"
    dialect: str = "普通话"
    preview_text: str = ""
    ref_audio: str
    ref_text: str
    icon: Optional[str] = None  # 可选：自定义图标 data URL (image/jpeg 或 image/png)


def _load_voice_index() -> list[Dict[str, Any]]:
    if not VOICES_INDEX.exists():
        return []
    try:
        data = json.loads(VOICES_INDEX.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_voice_index(items: list[Dict[str, Any]]) -> None:
    VOICES_INDEX.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _load_output_index() -> list[Dict[str, Any]]:
    if not OUTPUT_INDEX.exists():
        return []
    try:
        data = json.loads(OUTPUT_INDEX.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_output_index(items: list[Dict[str, Any]]) -> None:
    OUTPUT_INDEX.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _output_mtime(name: str) -> float:
    try:
        return (OUTPUT_DIR / name).stat().st_mtime
    except OSError:
        return 0.0


def _check_trait(value: str) -> Optional[str]:
    """校验特质名称，合法返回 None，否则返回错误信息。"""
    v = (value or "").strip()
    if not v:
        return "请输入特质名称"
    if any(ch.isspace() for ch in v):
        return "特质名称不能有空格"
    if not re.fullmatch(r"[\u4e00-\u9fa5A-Za-z]+", v):
        return "特质名称仅支持中文或英文字母"
    units = sum(2 if "\u4e00" <= ch <= "\u9fa5" else 1 for ch in v)
    if units > 12:
        return "特质最多 6 个汉字或 12 个英文字母"
    return None


def _load_custom_traits() -> list[str]:
    if not CUSTOM_TRAITS_FILE.exists():
        return []
    try:
        data = json.loads(CUSTOM_TRAITS_FILE.read_text(encoding="utf-8"))
        return [t for t in data if isinstance(t, str)] if isinstance(data, list) else []
    except Exception:
        return []


def _write_custom_traits(traits: list[str]) -> None:
    CUSTOM_TRAITS_FILE.write_text(
        json.dumps(traits, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _all_traits() -> list[str]:
    """内置特质 + 用户新增特质，去重且保持顺序。"""
    result: list[str] = []
    seen: set[str] = set()
    for t in BUILTIN_TRAITS + _load_custom_traits():
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result


def _voice_to_preset(item: Dict[str, Any]) -> Dict[str, Any]:
    """把持久化的音色条目转换成前端预设卡片可直接使用的结构。"""
    return {
        "id": item["id"],
        "name": item["name"],
        "gender": item.get("gender", "男声"),
        "age": item.get("age", "青年"),
        "traits": item.get("traits", []),
        "language": item.get("language", "中文"),
        "dialect": item.get("dialect", "普通话"),
        "instruct": "",
        "sample": item.get("preview_text") or item.get("ref_text", ""),
        "source": "user",
        "ref_text": item.get("ref_text", ""),
        "audio_url": f"/voices/{item['file']}",
        "icon_url": f"/voices/{item['icon']}" if item.get("icon") else None,
    }


def _save_icon(icon_data_url: Optional[str], voice_id: str) -> Optional[str]:
    """把可选的图标 data URL 落盘，返回文件名；非法则忽略（图标非必选）。"""
    if not icon_data_url or not icon_data_url.startswith("data:"):
        return None
    try:
        header, payload = icon_data_url.split(",", 1)
        mime = header.split(";")[0].replace("data:", "").lower()
        ext_map = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png"}
        ext = ext_map.get(mime)
        if not ext:
            return None
        raw = base64.b64decode(payload)
        filename = f"{voice_id}_icon{ext}"
        (VOICES_DIR / filename).write_bytes(raw)
        return filename
    except Exception:
        return None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.webmanifest")
def manifest() -> Response:
    return Response(
        (STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8"),
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def service_worker() -> Response:
    return Response(
        (STATIC_DIR / "sw.js").read_text(encoding="utf-8"),
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate",
                 "Service-Worker-Allowed": "/"},
    )


@app.get("/api/status")
def api_status() -> Dict[str, Any]:
    return _status()


@app.post("/api/start")
def api_start() -> Dict[str, Any]:
    _load_model()
    return _status()


@app.post("/api/stop")
def api_stop() -> Dict[str, Any]:
    _unload_model()
    return _status()


@app.get("/api/presets")
def api_presets() -> list[Dict[str, Any]]:
    return PRESETS


@app.get("/api/options")
def api_options() -> Dict[str, Any]:
    return {
        "languages": ALL_LANGUAGES,
        "design_categories": DESIGN_CATEGORIES,
        "dialects": DESIGN_CATEGORIES[-1]["options"],
        "prompt_tags": PROMPT_TAGS,
        "multi_speaker_example": MULTI_SPEAKER_EXAMPLE,
        "traits": _all_traits(),
    }


class AddTraitRequest(BaseModel):
    trait: str


@app.post("/api/traits")
def api_add_trait(req: AddTraitRequest) -> Dict[str, Any]:
    err = _check_trait(req.trait)
    if err:
        raise HTTPException(400, err)
    trait = req.trait.strip()
    with _voices_lock:
        custom = _load_custom_traits()
        if trait not in BUILTIN_TRAITS and trait not in custom:
            custom.append(trait)
            _write_custom_traits(custom)
        traits = _all_traits()
    return {"traits": traits, "trait": trait}


@app.get("/api/voices")
def api_voices() -> Dict[str, Any]:
    with _voices_lock:
        items = _load_voice_index()
    return {"voices": [_voice_to_preset(item) for item in items]}


@app.post("/api/voices/save")
def api_save_voice(req: SaveVoiceRequest) -> Dict[str, Any]:
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(400, "请输入音色名称")
    if not re.fullmatch(r"[\u4e00-\u9fa5A-Za-z0-9]+", name):
        raise HTTPException(400, "名称仅支持中文、英文和数字")
    if sum(2 if "\u4e00" <= ch <= "\u9fa5" else 1 for ch in name) > 16:
        raise HTTPException(400, "名称最多 8 个汉字或 16 个英文/数字字符")
    if not req.ref_audio:
        raise HTTPException(400, "缺少参考音频")
    ref_text = (req.ref_text or "").strip()
    if not ref_text:
        raise HTTPException(400, "缺少参考音频文字")

    # 把上传的参考音频转码成标准化 wav，落到 voices 目录长期保存。
    tmp_path = _decode_ref_audio(req.ref_audio)
    voice_id = uuid.uuid4().hex
    filename = f"{voice_id}.wav"
    try:
        target = VOICES_DIR / filename
        target.write_bytes(tmp_path.read_bytes())
    finally:
        tmp_path.unlink(missing_ok=True)

    icon_file = _save_icon(req.icon, voice_id)
    item = {
        "id": voice_id,
        "name": name,
        "gender": req.gender,
        "age": req.age,
        "traits": req.traits,
        "language": req.language,
        "dialect": req.dialect,
        "preview_text": (req.preview_text or "").strip() or ref_text,
        "ref_text": ref_text,
        "file": filename,
        "icon": icon_file,
    }
    # 把本次音色用到的、非内置的合法特质并入自定义特质库，保证筛选器同步。
    with _voices_lock:
        existing = _load_custom_traits()
        added = False
        for t in req.traits:
            if t and t not in BUILTIN_TRAITS and t not in existing and not _check_trait(t):
                existing.append(t)
                added = True
        if added:
            _write_custom_traits(existing)
        items = _load_voice_index()
        items.insert(0, item)
        _write_voice_index(items)
    return _voice_to_preset(item)


@app.delete("/api/voices/{voice_id}")
def api_delete_voice(voice_id: str) -> Dict[str, Any]:
    with _voices_lock:
        items = _load_voice_index()
        target = next((it for it in items if it.get("id") == voice_id), None)
        if target is None:
            raise HTTPException(404, "音色不存在")
        items = [it for it in items if it.get("id") != voice_id]
        _write_voice_index(items)
    audio_file = VOICES_DIR / target.get("file", "")
    if audio_file.exists():
        audio_file.unlink(missing_ok=True)
    if target.get("icon"):
        icon_file = VOICES_DIR / target["icon"]
        if icon_file.exists():
            icon_file.unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/outputs")
def api_outputs() -> Dict[str, Any]:
    """列出全部生成产物（含历史文件），按时间倒序。

    元数据缺失的历史产物仍会出现，text 留空由前端提示；这样切换 CLI 前的
    旧音频也不会在资源管理中"消失"。
    """
    with _outputs_lock:
        meta = {item.get("name"): item for item in _load_output_index()}
    outputs: list[Dict[str, Any]] = []
    for path in OUTPUT_DIR.glob("*.wav"):
        info = meta.get(path.name, {})
        # 试听产物不进入资源管理器（前置过滤）
        if info.get("purpose") == "preview":
            continue
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        outputs.append({
            "name": path.name,
            "audio_url": f"/audio/{path.name}",
            "text": info.get("text", ""),
            "mode": info.get("mode", ""),
            "duration": info.get("duration"),
            "created_at": info.get("created_at", _output_mtime(path.name)),
            "size": size,
        })
    outputs.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return {"outputs": outputs}


@app.delete("/api/outputs/{name}")
def api_delete_output(name: str) -> Dict[str, Any]:
    # 仅允许纯文件名，避免路径穿越
    if name != Path(name).name or not name.endswith(".wav"):
        raise HTTPException(400, "无效的文件名")
    target = OUTPUT_DIR / name
    if not target.exists():
        raise HTTPException(404, "产物不存在")
    target.unlink(missing_ok=True)
    with _outputs_lock:
        items = [item for item in _load_output_index() if item.get("name") != name]
        _write_output_index(items)
    return {"ok": True}


@app.post("/api/generate")
def api_generate(req: GenerateRequest) -> Dict[str, Any]:
    if req.mode not in ("design", "clone"):
        raise HTTPException(400, "未知模式")
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(400, "请输入要合成的文本")

    with _state_lock:
        model = _state["model"]
        if _state["generating"]:
            raise HTTPException(429, "正在生成中，请稍候")
        _state["generating"] = True

    if model is None:
        with _state_lock:
            _state["generating"] = False
        raise HTTPException(409, "引擎尚未启动")

    tmp_path: Optional[Path] = None
    try:
        advanced = req.advanced or {}
        cfg_data = {k: advanced[k] for k in CONFIG_KEYS if k in advanced}
        cfg = OmniVoiceGenerationConfig.from_dict(cfg_data)

        kw: Dict[str, Any] = {"text": text, "generation_config": cfg}

        lang = req.language or advanced.get("language")
        if lang and lang != "Auto":
            kw["language"] = LANGUAGE_MAP.get(lang, lang)

        speed = float(advanced.get("speed", 1.0) or 1.0)
        if speed != 1.0:
            kw["speed"] = speed
        duration = float(advanced.get("duration", 0) or 0)
        if duration > 0:
            kw["duration"] = duration

        if req.mode == "design":
            if not req.instruct:
                raise HTTPException(400, "请先选择一个预设音色")
            kw["instruct"] = req.instruct
        else:
            # 两种来源：已保存的用户音色（voice_id）或本次上传的参考音频。
            if req.voice_id:
                with _voices_lock:
                    items = _load_voice_index()
                item = next((it for it in items if it.get("id") == req.voice_id), None)
                if item is None:
                    raise HTTPException(404, "音色不存在，可能已被删除")
                ref_path = VOICES_DIR / item["file"]
                if not ref_path.exists():
                    raise HTTPException(404, "音色音频文件缺失，请重新保存该音色")
                ref_text = item.get("ref_text", "")
                ref_audio_str = str(ref_path)
            else:
                if not req.ref_audio:
                    raise HTTPException(400, "请上传参考音频")
                if not req.ref_text or not req.ref_text.strip():
                    raise HTTPException(400, "请填写参考音频的文字内容")
                tmp_path = _decode_ref_audio(req.ref_audio)
                ref_audio_str = str(tmp_path)
                ref_text = req.ref_text.strip()

            prompt = model.create_voice_clone_prompt(
                ref_audio=ref_audio_str,
                ref_text=ref_text,
                preprocess_prompt=cfg.preprocess_prompt,
            )
            kw["voice_clone_prompt"] = prompt

        audio = model.generate(**kw)
        out_path = OUTPUT_DIR / f"{uuid.uuid4().hex}.wav"
        sf.write(out_path, audio[0], model.sampling_rate)
        seconds = round(len(audio[0]) / model.sampling_rate, 2)
        # 记录产物元数据，供「资源管理」展示文本、模式、时长与时间。
        with _outputs_lock:
            items = _load_output_index()
            items.insert(0, {
                "name": out_path.name,
                "text": text,
                "mode": req.mode,
                "purpose": "preview" if req.purpose == "preview" else "generate",
                "duration": seconds,
                "created_at": time.time(),
            })
            _write_output_index(items)
        return {
            "audio_url": f"/audio/{out_path.name}",
            "duration": seconds,
            "mode": req.mode,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"生成失败：{type(exc).__name__}: {exc}") from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        with _state_lock:
            _state["generating"] = False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=7870)
    args = parser.parse_args()
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

"""API 字段类型定义。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class APIField:
    """API 输出字段定义。
    
    Attributes:
        name: 字段名称
        dtype: 数据类型 (str, int, float)
        description: 字段描述
        required: 是否为必须字段（默认输出）
    """
    name: str
    dtype: str = "str"
    description: str = ""
    required: bool = True

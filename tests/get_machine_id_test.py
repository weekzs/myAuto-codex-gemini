# -*- coding: utf-8 -*-
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from src.utils.machine_id import get_machine_id

print("当前机器码:", get_machine_id())

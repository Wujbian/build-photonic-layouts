# 代码模板

这些模板展示分层和书写逻辑，不包含具体流片坐标。复制后必须从目标 PDK manifest 和实际
上游端口填写器件名、端口、尺寸与路由。

## 目录

- [Device 模板](#device-模板)
- [System 模板](#system-模板)
- [Array 模板](#array-模板)

## Device 模板

```python
from __future__ import annotations

import sys
from pathlib import Path

import gdsfactory as gf


# ==================== 1. 环境与路径 ====================

SCRIPT_FILE = Path(__file__).resolve()
PROJECT_DIR = SCRIPT_FILE.parents[1]
CORE_DIR = SCRIPT_FILE.parents[3]
PDK_DIR = CORE_DIR / "Rule_for_layout" / "pdk_library"
GDS_DIR = PROJECT_DIR / "GDS"

if str(PDK_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PDK_DIR.parent))

from pdk_library.layers.icrd_layers import LAYER  # noqa: E402
from pdk_library.components.ICRD_pdk import activate  # noqa: E402
from pdk_library.components.ZJLAB_pdk import ZJLAB_PDK_import  # noqa: E402

ICRD_PDK = activate()

SIWG_CORE = LAYER["SIWG_CORE"]
SIWG_CLAD = LAYER["SIWG_CLD"]
M3 = LAYER["M3"]
M1DUMB = LAYER["M1DUMB"]
M1SLK = LAYER["M1SLK"]
M2DUMB = LAYER["M2DUMB"]
M2SLK = LAYER["M2SLK"]
M3DUMB = LAYER["M3DUMB"]
M3SLK = LAYER["M3SLK"]


# ==================== 2. 读取 GDS 和 YAML 端口 ====================

PD_REF = ZJLAB_PDK_import("REPLACE_WITH_APPROVED_PD")
PAD_REF = ZJLAB_PDK_import("REPLACE_WITH_APPROVED_PAD")


def print_ports(title: str, component: gf.Component) -> None:
    print(f"\n[{title}]")
    for port in component.ports:
        layer = port.layer_info
        print(
            f"{port.name:14s} center={tuple(port.center)} "
            f"width={float(port.width):g} angle={float(port.orientation):g} "
            f"layer=({layer.layer}, {layer.datatype}) type={port.port_type}"
        )


# ==================== 3. 核心版图 ====================

@gf.cell
def EXAMPLE_DEVICE(
    gap: float = 4.0,
    metal_width: float = 12.0,
    metal_length: float = 50.0,
) -> gf.Component:
    EXAMPLE_GDS = gf.Component("EXAMPLE_GDS")

    PD = EXAMPLE_GDS.add_ref(PD_REF)
    PAD = EXAMPLE_GDS.add_ref(PAD_REF)

    CONTACT_X_RIGHT = 20.1  # 必须替换为已确认 PDK 接触坐标
    CONTACT_Y_BOTTOM = 1.5
    CONTACT_Y_TOP = 6.2
    CONTACT_WIDTH = CONTACT_Y_TOP - CONTACT_Y_BOTTOM

    EXTEND_LENGTH = 10.0
    TRANS_LINE_GAP = gap
    TRANS_LINE_WIDTH = metal_width
    CONTACT_TAPER_LENGTH = (TRANS_LINE_WIDTH - CONTACT_WIDTH) / 2

    EXTEND_X_RIGHT = CONTACT_X_RIGHT + EXTEND_LENGTH
    TRANS_LINE_X_LEFT = EXTEND_X_RIGHT + CONTACT_TAPER_LENGTH
    TRANS_LINE_X_RIGHT = TRANS_LINE_X_LEFT + TRANS_LINE_WIDTH


    # ==================== 4. 电布线 ====================

    EXAMPLE_GDS.add_polygon(
        [
            (CONTACT_X_RIGHT, CONTACT_Y_BOTTOM),
            (EXTEND_X_RIGHT, CONTACT_Y_BOTTOM),
            (EXTEND_X_RIGHT, CONTACT_Y_TOP),
            (CONTACT_X_RIGHT, CONTACT_Y_TOP),
        ],
        layer=M3,
    )

    CONTACT_Y_CENTER = (CONTACT_Y_BOTTOM + CONTACT_Y_TOP) / 2
    EXAMPLE_GDS.add_polygon(
        [
            (EXTEND_X_RIGHT, CONTACT_Y_BOTTOM),
            (TRANS_LINE_X_LEFT, CONTACT_Y_CENTER - TRANS_LINE_WIDTH / 2),
            (TRANS_LINE_X_LEFT, CONTACT_Y_CENTER + TRANS_LINE_WIDTH / 2),
            (EXTEND_X_RIGHT, CONTACT_Y_TOP),
        ],
        layer=M3,
    )

    # 继续用同一组坐标画传输线、PAD taper、ground、回接和 block。


    # ==================== 5. 光布线 ====================

    EXAMPLE_GDS.add_port("opt_1", port=PD.ports["opt_1"])
    # 电端口必须放在对应 PAD 外边，并保持项目约定名称。

    return EXAMPLE_GDS


# ==================== 6. 生成并输出 GDS ====================

if __name__ == "__main__":
    project = EXAMPLE_DEVICE()
    print_ports("Project public ports", project)
    GDS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = GDS_DIR / "EXAMPLE_DEVICE.gds"
    project.write_gds(output_path, with_metadata=True)
    print(f"\nGDS 已生成：{output_path}")
    project.show()
```

## System 模板

```python
from __future__ import annotations

import sys
from pathlib import Path

import gdsfactory as gf


# ==================== 1. 环境与路径 ====================

SCRIPT_FILE = Path(__file__).resolve()
PROJECT_DIR = SCRIPT_FILE.parents[1]
CORE_DIR = SCRIPT_FILE.parents[3]
PDK_DIR = CORE_DIR / "Rule_for_layout" / "pdk_library"
GDS_DIR = PROJECT_DIR / "GDS"

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))
if str(PDK_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PDK_DIR.parent))

from NEW_module_library.EXAMPLE_DEVICE.PYTHON.EXAMPLE_DEVICE import (  # noqa: E402
    EXAMPLE_DEVICE,
)
from pdk_library.cross_sections import cross_sections as xs  # noqa: E402
from pdk_library.components.ICRD_pdk import ICRD_PDK_import, activate  # noqa: E402
from pdk_library.components.ZJLAB_pdk import ZJLAB_PDK_import  # noqa: E402

ICRD_PDK = activate()


# ==================== 2. 读取 GDS 和 YAML 端口 ====================

GC_REF = ICRD_PDK_import("GC_Focus_O")
R10_REF = ZJLAB_PDK_import("OP_13_EULER_BEND_SI_R10_WB_V1P1")
SMALLBEND_REF = ZJLAB_PDK_import("OP_26_SI_SMALLBEND_WB_V1P1")


# ==================== 3. 核心版图 ====================

@gf.cell
def EXAMPLE_TEST_SYSTEM(
    gap: float = 4.0,
    metal_width: float = 12.0,
    metal_length: float = 50.0,
) -> gf.Component:
    EXAMPLE_SYSTEM_GDS = gf.Component("EXAMPLE_TEST_SYSTEM")

    DEVICE = EXAMPLE_SYSTEM_GDS.add_ref(
        EXAMPLE_DEVICE(
            gap=gap,
            metal_width=metal_width,
            metal_length=metal_length,
        )
    )


    # ==================== 4. 电布线 ====================

    # 本层若不新增电路由，只转发 Device 的 G/S/G。


    # ==================== 5. 光布线 ====================

    BEND = EXAMPLE_SYSTEM_GDS.add_ref(R10_REF)
    BEND.connect("opt_1", DEVICE.ports["opt_1"])

    STRAIGHT = EXAMPLE_SYSTEM_GDS.add_ref(
        gf.components.straight(length=50, cross_section=xs.rib_Si)
    )
    STRAIGHT.connect("o1", BEND.ports["opt_2"])

    SMALLBEND = EXAMPLE_SYSTEM_GDS.add_ref(SMALLBEND_REF)
    SMALLBEND.connect("opt_2", STRAIGHT.ports["o2"])

    GC = EXAMPLE_SYSTEM_GDS.add_ref(GC_REF)
    GC.connect("opt_2", SMALLBEND.ports["opt_1"])

    # GC.opt_2 是已连接平面端；若要公开光纤端，必须从 manifest vertical_ports
    # 计算 fiber center，再创建 synthetic vertical port。
    EXAMPLE_SYSTEM_GDS.add_port("G_left", port=DEVICE.ports["G_left"])
    EXAMPLE_SYSTEM_GDS.add_port("S_BPD_sum", port=DEVICE.ports["S_BPD_sum"])
    EXAMPLE_SYSTEM_GDS.add_port("G_right", port=DEVICE.ports["G_right"])

    return EXAMPLE_SYSTEM_GDS


# ==================== 6. 生成并输出 GDS ====================

if __name__ == "__main__":
    project = EXAMPLE_TEST_SYSTEM()
    GDS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = GDS_DIR / "EXAMPLE_TEST_SYSTEM.gds"
    project.write_gds(output_path, with_metadata=True)
    print(f"\nGDS 已生成：{output_path}")
    project.show()
```

## Array 模板

对需要被导入或测试的阵列，推荐同样包成工厂；参数组仍可显式写出以保持手写风格：

```python
@gf.cell
def EXAMPLE_ARRAY() -> gf.Component:
    project = gf.Component("EXAMPLE_ARRAY")

    DEVICE_1 = project.add_ref(EXAMPLE_TEST_SYSTEM(metal_length=100))
    DEVICE_2 = project.add_ref(EXAMPLE_TEST_SYSTEM(metal_length=600))
    DEVICE_3 = project.add_ref(EXAMPLE_TEST_SYSTEM(metal_length=1000))
    DEVICE_4 = project.add_ref(EXAMPLE_TEST_SYSTEM(metal_length=2000))

    DEVICE_SPACING = 40

    DEVICE_2.movex(DEVICE_1.ports["opt_1"].x - DEVICE_2.ports["opt_1"].x)
    DEVICE_2.movex(
        DEVICE_1.ports["G_right"].x
        + DEVICE_SPACING
        - DEVICE_2.ports["G_left"].x
    )
    DEVICE_2.movey(
        DEVICE_1.ports["S_BPD_sum"].y
        - DEVICE_2.ports["S_BPD_sum"].y
    )

    # DEVICE_3/4 按相同逻辑显式排列。
    return project


if __name__ == "__main__":
    project = EXAMPLE_ARRAY()
    GDS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = GDS_DIR / "EXAMPLE_ARRAY.gds"
    project.write_gds(output_path, with_metadata=False)
    project.show()
```

若目标是忠实维护当前 `ARRAY_1..7`，不要未经请求改变其顶层脚本形式；但自动导入、CI 或继续
组合时，应先处理无 main guard 的副作用和固定 cell 名。

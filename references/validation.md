# 验证、审阅与故障定位

## 目录

- [验证放在哪里](#验证放在哪里)
- [分层验证矩阵](#分层验证矩阵)
- [审阅副本流程](#审阅副本流程)
- [静态检查](#静态检查)
- [PDK 运行检查](#pdk-运行检查)
- [Device 检查](#device-检查)
- [System 与 Array 检查](#system-与-array-检查)
- [GDS 写出回读](#gds-写出回读)
- [几何与连通性](#几何与连通性)
- [常见故障与根因](#常见故障与根因)
- [发布前检查清单](#发布前检查清单)

## 验证放在哪里

手写生产代码只实现版图需求。复杂验证放在独立测试脚本、审阅目录或 CI 中，不要把大量
`raise/assert/debug info` 注入用户要求保持简洁的工厂函数。

推荐分离：

```text
production module: 参数 -> 几何 -> 公开端口 -> return Component
validation script: 实例化 -> 查询 -> 写临时GDS -> 回读 -> 报告
```

只有会导致几何含义不确定、负长度或不可制造的公开参数约束，且项目明确接受时，才放入工厂。

## 分层验证矩阵

| 层 | 最低检查 | 深度检查 |
|---|---|---|
| PDK | 激活、列器件、加载、打印端口 | bbox/端口边界、真实连接、层表、严格审核状态 |
| Device | 默认实例化、端口、bbox | 多参数同进程、连通域、角度/净距、block、下游 caller |
| System | 默认与第二组参数 | route 碰撞、GC pitch、fiber center、端口语义 |
| Array | 独立进程完整执行 | 扫描值、实例对齐、cell 名、写出回读 |
| 发布 | Skill/代码结构 | 干净进程重跑、GDS XOR、hash、视觉检查 |

## 审阅副本流程

用户要求“先画完，确认后再改原文件”时：

1. 记录四类原 Python/GDS 的 SHA-256。
2. 在独立 review 目录复制代码或创建候选，不写正式目录。
3. 候选只调用允许的 PDK/`NEW_*` 模块。
4. 生成候选 GDS、全层图和关键层图。
5. 写机器可读报告：参数、bbox、端口、连通网、hash、检查结果。
6. 等用户确认。
7. 确认后再将候选同步到正式目录，并复跑直接 caller。

不要通过运行原文件 main 来生成审阅件；main 会写正式 GDS 并打开 viewer。

## 静态检查

运行本 Skill 自带的只读检查：

```bash
python scripts/audit_layout_project.py /path/to/light_compute_core
python scripts/audit_layout_project.py /path/to/light_compute_core --json
```

它不导入项目模块，检查：

- `@gf.cell` 工厂与依赖链。
- PDK/`NEW_*` 导入。
- 导入时 `Component/write_gds/show/mkdir`。
- 工厂内固定命名、非返回 helper cell。
- 约定 GDS 是否存在。

再使用 `rg` 定向检查：

```bash
rg -n "Device_module_library|write_gds|\.show\(|gf\.Component\(" \
  NEW_module_library NEW_system_library
```

Windows PowerShell 可直接使用相同 `rg` 命令并把续行符去掉。

## PDK 运行检查

```python
from pdk_library.components.ICRD_pdk import (
    ICRD_PDK_import,
    activate,
    component_data as icrd_data,
)
from pdk_library.components.ZJLAB_pdk import (
    ZJLAB_PDK_import,
    component_data as zjlab_data,
)

activate()
gc = ICRD_PDK_import("GC_Focus_O")
bend = ZJLAB_PDK_import("OP_13_EULER_BEND_SI_R10_WB_V1P1")

for port in gc.ports:
    print(port.name, tuple(port.center), port.width, port.orientation, port.layer_info)
print(icrd_data("GC_Focus_O")["vertical_ports"])
print(zjlab_data("OP_13_EULER_BEND_SI_R10_WB_V1P1")["ports"])
```

运行项目已有验证器：

```bash
python Rule_for_layout/pdk_library/verification/verify_pdk.py
python Rule_for_layout/pdk_library/verification/verify_pdk.py --strict
```

必须在独立进程运行，因为脚本会清空 gdsfactory/KLayout 全局 cache。它主要适配 ZJLAB 的
平铺 manifest/`ports` 结构，不能替代 ICRD loader 对 `waveguide_ports/vertical_ports` 的
审核。严格模式适合发布前；开发中先看 WARN 是否来自 placeholder 端口或缺失文档。当前
DRC/LVS 检查会被标为 SKIP，不能把通过结果表述为 foundry DRC/LVS 通过。

## Device 检查

### 1. 同一进程不同参数

这是发现 gdsfactory cell 缓存冲突的必要测试：

```python
a = DEVICE(gap=4, metal_width=12, metal_length=50)
b = DEVICE(gap=5, metal_width=14, metal_length=60)

top = gf.Component()
top.add_ref(a)
top.add_ref(b).movex(a.xmax - b.xmin + 50)
```

DUAL 器件还要改变 `distance`。只在两个独立 Python 进程各测一次，无法发现固定 helper cell 名冲突。

### 2. 端口契约

对每个公开端口记录并比较：

```text
name, center, width, orientation, layer, port_type
```

改内部几何后，只有需求明确允许的端口坐标可以变化；名称、层、类型通常保持不变。

### 3. 层与 bbox

- 所有新 polygon 在目标层。
- PDK 黑盒层级未被意外 flatten。
- 六个 block 层 bbox 完全一致。
- bbox 数值有限且宽高为正。

## System 与 Array 检查

### System

1. 在同一进程构造默认参数和至少一个变化参数。
2. 检查 Device 参数确实向下传递。
3. 检查 route 数量、bend 类型、半径和 cross-section。
4. 检查每只 GC 的平面端已连接一次。
5. 检查 fiber center 间距；标准光纤阵列为 127 µm 时允许 DBU 级误差，不用 bbox 猜。
6. 检查顶层端口落在正确网络和物理位置。

### Array

当前 Array 导入即写 GDS/show，应在独立进程运行，并把写出重定向到临时目录。验证：

- 每个扫描值实际传到对应 System。
- 实例数与参数组数相同。
- PAD 间距满足预期。
- `S_BPD_sum.y` 或指定对齐基准一致。
- 顶层 cell 名唯一且描述真实扫描变量。
- ARRAY_1 至 ARRAY_7 全部运行，不只测一个代表。

## GDS 写出回读

每个层级最终都应做 round-trip：

```python
from pathlib import Path
import klayout.db as kdb

output = Path("temporary-output.gds")
component.write_gds(output, with_metadata=True)

layout = kdb.Layout()
layout.read(str(output))
tops = list(layout.top_cells())
assert len(tops) == 1
```

进一步检查：

- top cell 名。
- cell 数量没有因 debug/scratch hierarchy 异常增长。
- 所需 `(layer, datatype)` 均存在。
- polygon 面积非零、无非法自交。
- 写出前后的 bbox 一致到 DBU。

临时 GDS 写入系统临时目录或 review 目录，不覆盖正式文件。

## 几何与连通性

### 135° taper

将 GDS 坐标转为 DBU 后，所有目标斜边满足：

```text
abs(abs(dx) - abs(dy)) <= 1 DBU
```

当前 PD 侧默认 run/rise 为 3.65 µm，PAD 侧为 34 µm。

### EXTEND

每条接触侧 EXTEND：

- 轴向长度 10 µm。
- 宽度与接触相同，为 4.7 µm。
- EXTEND 尾端紧接 135° taper。
- 上下边在全长内不提前展宽。

### M3 连通域

将递归 M3 polygon 合并成 KLayout Region 后：

- PD/DUAL_PD：2 个网络。
- BPD/DUAL_BPD：3 个网络。
- BPD 左右 ground 交集为空。
- signal、left ground、right ground 的 PAD/端口分别落入正确 region。

### 净距

ground 与 signal/P/N keepout 外扩区的交集应为空；允许的回接矩形单独从禁区中扣除后再比较。
不要只依赖视觉预览判断 4 µm 净距。

### 几何等价

重构代码但声称版图不变时，对旧/新 GDS 的每个非空层做递归 XOR；所有 Region 应为空。
这比只比较 bbox 或文件 hash 更可靠。文件 hash 会因 cell 顺序和 metadata 改变，即使几何相同。

## 常见故障与根因

| 现象 | 常见根因 | 处理 |
|---|---|---|
| 第二个参数实例报 `Cellname ... exists` | 工厂里固定命名的非返回 helper cell | 改为匿名 scratch；不要 clear cache 掩盖 |
| import Array 就覆盖 GDS/打开 viewer | 没有 main guard，构图在模块顶层 | 独立进程运行或重构为 factory + main |
| GC `opt_1` KeyError | vertical port 不在 `Reference.ports` | 从 `component_data` 读取并变换 |
| route 连接但光路语义错 | bundle 自动排序/端口列表顺序错 | 显式排序、`sort_ports=False` 并逐项核对 |
| PDK cell 突然 destroyed | 清理 KLayout/cache 后模块仍握旧 global ref | 避免普通流程 clear；必要时统一 reload |
| GDS 内多出 helper cells | scratch 被命名/引用或 debug hierarchy 被写入 | 使用匿名 scratch，确认 cell count |
| System default 通过、Array 失败 | Array 同进程生成多参数，暴露缓存冲突 | 加多参数连续实例化回归 |
| 光端口坐标正确但不可路由 | width/layer/orientation/port_type 不匹配 | 比较完整端口元数据，不只比较中心 |
| ground 与 signal 短路 | keepout 未含 PAD/接触，或 bridge 顺序错误 | 先完整差集，再只加批准回接 |

## 发布前检查清单

- [ ] Skill/代码中没有机器专用绝对盘符。
- [ ] PDK manifest、GDS、层表和端口说明一致。
- [ ] 所有生产模块可安全导入；已知脚本型例外已记录。
- [ ] 默认与第二参数同进程通过。
- [ ] 直接 System caller 通过。
- [ ] 所有参数 Array 独立运行并回读。
- [ ] 顶层 MZM/QUAD 等组合结构通过。
- [ ] 端口契约、M3 连通域、净距和 taper 角度通过。
- [ ] 正式 GDS 与最终源码匹配。
- [ ] 审阅图和测试文件没有混入生产库。
- [ ] `python scripts/audit_layout_project.py <CORE_DIR>` 已运行并审阅全部 WARN。

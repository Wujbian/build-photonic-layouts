# System/Array 层：测试光路、GC 与参数阵列

## 目录

- [System 层的职责](#system-层的职责)
- [系统工厂的共同结构](#系统工厂的共同结构)
- [三种光路实现方式](#三种光路实现方式)
- [普通 PD/BPD 系统](#普通-pdbpd-系统)
- [DUAL MMI 系统](#dual-mmi-系统)
- [MZM 系统](#mzm-系统)
- [QUAD 系统](#quad-系统)
- [GC 与顶层光端口](#gc-与顶层光端口)
- [Array 参数扫描](#array-参数扫描)
- [阵列对齐逻辑](#阵列对齐逻辑)
- [导入副作用与 cell 命名](#导入副作用与-cell-命名)
- [System 与 Array 检查清单](#system-与-array-检查清单)

## System 层的职责

System 把一个 Device 变成可测结构：

- 把 Device 参数原样向下传。
- 放置 GC、MMI、固定 bend、small bend 和 straight。
- 完成 Device 光口到 GC 波导端的连接。
- 将 Device 的 G/S/G 电端口提升到 System。
- 必要时为垂直光纤中心创建明确的 synthetic top-level port。
- 输出单个可独立流片/测试的 GDS。

System 不应修改 Device 内部 M3、多层 block、P/N 接触或 PAD 结构。

## 系统工厂的共同结构

```python
@gf.cell
def EXAMPLE_TEST_SYSTEM(
    gap: float = 4.0,
    metal_width: float = 12.0,
    metal_length: float = 50.0,
) -> gf.Component:
    top = gf.Component("EXAMPLE_TEST_SYSTEM")
    device = top.add_ref(
        EXAMPLE_DEVICE(
            gap=gap,
            metal_width=metal_width,
            metal_length=metal_length,
        )
    )
    ...
    top.add_port("G_left", port=device.ports["G_left"])
    top.add_port("S_BPD_sum", port=device.ports["S_BPD_sum"])
    top.add_port("G_right", port=device.ports["G_right"])
    return top
```

系统导入链：

1. 将 `<CORE_DIR>` 加入 `sys.path`，导入 `NEW_module_library` 工厂。
2. 将 `PDK_DIR.parent` 加入 `sys.path`。
3. 激活 ICRD PDK。
4. 从 ICRD 取 GC，从 ZJLAB 取固定 bend/smallbend/MMI。
5. 用 Device 工厂构造本次参数实例。

## 三种光路实现方式

### 1. 显式 Reference 串联

普通 PD/BPD/DUAL 系统主要使用：

```python
bend = top.add_ref(EULER_BEND_REF)
bend.connect("opt_1", device.ports["opt_1"])

straight = top.add_ref(gf.components.straight(length=70, cross_section=xs.rib_Si))
straight.connect("o2", bend.ports["opt_2"])

smallbend = top.add_ref(SMALLBEND_REF)
smallbend.connect("opt_2", straight.ports["o1"])

gc = top.add_ref(GC_REF)
gc.connect("opt_2", smallbend.ports["opt_1"])
```

优点是每段位置与器件类型明确，适合固定拓扑。缺点是直线长度和弯曲顺序需要逐条维护。

### 2. `route_bundle`

MZM 系统将三只输入 GC 以 127 µm 间距放置后，用 `route_bundle` 一次连接到三个输入端：

```python
routes = gf.routing.route_bundle(
    component=top,
    ports1=gc_ports,
    ports2=device_ports,
    cross_section=xs.rib_Si,
    bend=EULER_BEND_REF,
    radius=10,
    separation=10,
    sort_ports=False,
    on_collision="warning",
)
```

端口列表顺序就是配对关系。`sort_ports=False` 时必须显式核对每一项，不能只看 bundle 成功返回。

### 3. `route_single` + waypoint

QUAD 系统为左右两侧八条光路逐条计算 waypoint：

- 每侧四只 GC，纵向间距固定 127 µm。
- 左/右光口按物理 y 顺序配对。
- 不同 route 使用 0.75/0.60/0.45/0.30 的横向转折比例。
- 使用固定 R10 PDK bend 和 `xs.rib_Si`。
- 对碰撞或无法路由采用明确的失败策略。

逐条 route 更适合需要镜像、长度可控且不能自动换序的多端口结构。

## 普通 PD/BPD 系统

### `PD_TEST_SYSTEM`

- 实例化 `PD_TEST_DEVICE`。
- 增加一只 1×2 MMI、两只 GC、两只 smallbend 和多段固定 R10/straight。
- PD 光口先绕到 MMI，再由 MMI 两个支路接两只 GC。
- 提升 G/S/G。

### `BPD_TEST_SYSTEM`

- 实例化 `BPD_TEST_DEVICE`。
- 左右两个光口分别经固定 bend/straight 接一只 GC。
- 不使用 MMI；当前源文件虽然导入 MMI，但没有实例化。
- 提升 G/S/G。

## DUAL MMI 系统

### `DUAL_PD_MMI_TEST_SYSTEM`

`DUAL_PD_SUM_MMI_TEST_DEVICE` 已在 Device 层把双 PD 接到一只 MMI并收敛成单光口。
System 又增加一只 MMI，将该光口分成两路到两只 GC。部分纵向长度由 `distance/2 + 5`
推导。

### `DUAL_BPD_MMI_TEST_SYSTEM`

`DUAL_BPD_SUM_MMI_TEST_DEVICE` 已包含两个输入组合光路并暴露两个光口。System 将两个光口
分别接两只 GC。当前两段纵向长度使用 `distance/2 + 5` 与 `distance/2 - 15`；若开放小
`distance` 参数，必须在外部验证直段长度为正，不要在工厂里悄悄改变拓扑。

两个 System 都只提升一个顶层光学 marker 和 G/S/G，未增加电路由。

## MZM 系统

当前 `MZM_PD_DRIVE_TEST_SYSTEM.py` 是模块顶层脚本，不是 `@gf.cell` 工厂：

1. 默认实例化 `MZM_PD_DRIVE_DEVICE` 和一个 `PD_TEST_DEVICE`。
2. 放置三只输入 GC，GC y 间距为 127 µm。
3. 用 `route_bundle` 连接 `opt_in1..3`。
4. 一个输出经固定弯曲/直波导接额外 PD，另一个输出接第四只 GC。
5. 写 GDS 并打开 viewer。

当前 MZM System 没有提升任何顶层端口。它适合作为最终版图脚本，但不适合被其他模块导入
复用。若要继续分层组合，应先把核心构图包进工厂，再把写出放进 main guard。

## QUAD 系统

`QUAD_BPD_SUM_TEST_SYSTEM` 是当前多端口逻辑最完整的例子：

- Device 提供八个光口和 G/S/G。
- 左四口物理上从下到上为 `opt_1..4`；右四口从上到下为 `opt_5..8`。
- System 路由顺序按 y 配对：左侧 top→bottom 使用 `4,3,2,1`，右侧使用 `5,6,7,8`。
- 左 GC 不旋转，右 GC 旋转 180°，波导端面朝 Device。
- 每侧 GC 的 fiber center 保持 127 µm pitch。
- 八条路线分别使用 `route_single` 和两段 waypoint。
- 顶层合成八个 `vertical_te` 端口，并提升 G/S/G。

这一结构还记录 route 长度和来源信息。若用户要求保持简洁手写风格，应把这些信息留在外部
测试/报告，除非项目明确需要在 Component metadata 中携带。

## GC 与顶层光端口

ICRD `GC_Focus_O` 有两类坐标：

- `waveguide_ports.opt_2`：平面波导端，存在于 `GC_REF.ports`，用来连接 smallbend/route。
- `vertical_ports.opt_1`：光纤中心，只在 manifest/info 中，不自动成为 Reference port。

当前普通四类 System 把已连接的 `GC1.ports["opt_2"]` 复制成顶层 `opt_1`。这只是 GC 波导
连接点 marker，不是自由的光纤垂直端口；第二只 GC 也没有提升。

新 System 若要表达真实光纤阵列接口，应采用 QUAD 的思想：

1. 从 manifest 按名称读取 local `opt_2` 与 vertical `opt_1`。
2. 计算二者 local delta。
3. 将 delta 经过 Reference 的旋转/镜像和平移。
4. 在 fiber center 添加 `port_type="vertical_te"` 或项目约定的垂直类型。
5. 不用 synthetic vertical port 参与平面 `route_single/connect`。

## Array 参数扫描

当前扫描矩阵：

| Array | 上游 System | 扫描参数 | 参数组 | 实例间距 |
|---|---|---|---|---:|
| ARRAY_1 | PD | `gap/metal_width` | `(4,12),(3,14),(5,10)` | 40 µm |
| ARRAY_2 | PD | `metal_length` | `100,600,1000,2000` | 40 µm |
| ARRAY_3 | BPD | `gap/metal_width` | `(4,12),(3,14),(5,10)` | 40 µm |
| ARRAY_4 | BPD | `metal_length` | `100,600,1000,2000` | 40 µm |
| ARRAY_5 | DUAL_PD MMI | `gap/metal_width` | `(4,12),(3,14),(5,10)` | 90 µm |
| ARRAY_6 | DUAL_PD MMI | `distance` | `100,600,1000,2000` | 90 µm |
| ARRAY_7 | DUAL_BPD MMI | `distance` | `100,600,1000,2000` | 120 µm |

ARRAY 使用显式 `add_ref`，没有调用 `gf.components.array`，也没有连接不同实例之间的光/电路。

## 阵列对齐逻辑

典型顺序：

1. 创建多个不同参数的 System Reference。
2. 用前一个与当前实例的 `opt_1.x` 差先对齐参考光口。
3. 再根据前一实例 `G_right.x`、当前实例 `G_left.x` 和 `PD_SPACING` 横向平移。
4. 对 length/distance 扫描，再让所有 `S_BPD_sum.y` 与首实例对齐。

简化表达：

```python
current.movex(previous.ports["opt_1"].x - current.ports["opt_1"].x)
current.movex(previous.ports["G_right"].x + spacing - current.ports["G_left"].x)
current.movey(first.ports["S_BPD_sum"].y - current.ports["S_BPD_sum"].y)
```

Array 当前没有公开顶层端口，输出 `with_metadata=False`。若下游需要再组合 Array，应明确添加
阵列级端口或将 Array 改成工厂。

## 导入副作用与 cell 命名

普通 PD/BPD/DUAL/QUAD System 有 main guard；导入会激活 PDK和加载全局 PDK refs，但不会写
System GDS。MZM 和 ARRAY_1..7 没有 main guard，导入即：

- 构造固定名顶层 Component；
- 创建输出目录；
- 覆盖 GDS；
- 调用 viewer。

因此不要把 MZM/ARRAY 当成普通库模块导入。自动测试时应在独立进程运行，或先重构成工厂 +
main guard。

已知命名问题：

- ARRAY_2 和 ARRAY_6 都创建 `PD_TEST_ARRAY_vs_length`，但 ARRAY_6 实际扫描 DUAL_PD distance。
- 固定名顶层脚本被 reload/runpy 重复执行时可能产生 cell already exists。
- 工厂内部的非返回 helper cell 若固定命名，会在同一进程不同参数调用时冲突。
- 同一文件不要同时用规范包名和本地路径/别名加载，否则会产生两套 Python wrapper。

使用本 Skill 的只读脚本检查这些结构：

```bash
python scripts/audit_layout_project.py <CORE_DIR>
python scripts/audit_layout_project.py <CORE_DIR> --json
```

## System 与 Array 检查清单

- [ ] System 参数原样传给 Device。
- [ ] 只从公开端口连接，不依赖 Device 内部坐标。
- [ ] 固定 bend、MMI、smallbend 来自批准 PDK。
- [ ] route/bundle 的端口顺序、半径、层、宽度和碰撞策略明确。
- [ ] 平面 GC port 与 vertical fiber center 没有混淆。
- [ ] G/S/G 端口转发正确。
- [ ] 同一进程可生成至少两个不同参数 System。
- [ ] Array cell 名与实际扫描变量一致。
- [ ] 需要复用的模块有 `@gf.cell`；写 GDS/show 放在 main guard。
- [ ] 自动测试不会覆盖正式 System GDS。
- [ ] GDS 写出后由新 Layout 回读成功。

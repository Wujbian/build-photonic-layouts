# Device/Module 层：从 PDK 黑盒组成可复用器件

## 目录

- [Device 层的职责](#device-层的职责)
- [文件骨架与代码风格](#文件骨架与代码风格)
- [参数化工厂](#参数化工厂)
- [放置与变换](#放置与变换)
- [显式几何](#显式几何)
- [PD/BPD M3 的当前逻辑](#pdbpd-m3-的当前逻辑)
- [布尔地平面](#布尔地平面)
- [Block 层](#block-层)
- [复合 Device](#复合-device)
- [公开端口](#公开端口)
- [输出逻辑](#输出逻辑)
- [修改现有手写器件的规则](#修改现有手写器件的规则)
- [当前代码中需要明确记录的问题](#当前代码中需要明确记录的问题)
- [Device 检查清单](#device-检查清单)

## Device 层的职责

Device 是最小的“项目级可复用功能单元”。它可以包含：

- 一个或多个 PDK 黑盒，例如 PD、PAD、MMI、phase shifter、固定 R10 bend。
- gdsfactory 生成的 straight/S-bend 等参数化波导。
- 手写的光、电、多层 block 多边形。
- 内部光路和电路连接。
- 稳定的顶层光端口和电端口。

Device 不应包含晶圆级参数阵列，也不应为了某个 System 重复实现 GC 排布。

## 文件骨架与代码风格

项目中的手写模块保持六个中文分区：

```text
1. 环境与路径
2. 读取 GDS 和 YAML 端口
3. 核心版图
4. 电布线
5. 光布线
6. 生成并输出 GDS
```

主要风格约定：

- 几何中间量使用全大写名称，例如 `TRANS_LINE_X_LEFT`。
- 坐标明确写出，关键多边形使用 `add_polygon([...], layer=...)`。
- 每个可复用顶层使用 `@gf.cell`。
- 使用 `add_ref` 保留 PDK 黑盒层级。
- 用 `connect`、`move`、`movex`、`movey`、`mirror_x`、`mirror_y` 表达变换。
- 顶层工厂只返回 Component；写 GDS 和 `show()` 放在 main。
- 不为了“更工程化”擅自加入与需求无关的验证框架、metadata 或 helper hierarchy。

路径导入骨架见 [templates.md](templates.md)。

## 参数化工厂

典型器件：

```python
@gf.cell
def PD_TEST_DEVICE(
    gap: float = 4.0,
    metal_width: float = 12.0,
    metal_length: float = 50.0,
) -> gf.Component:
    PD_TEST_GDS = gf.Component("PD_TEST_GDS")
    ...
    return PD_TEST_GDS
```

工厂参数只做三件事：

1. 决定本 Device 内的几何。
2. 通过同名参数传给直接子 Device。
3. 参与 `@gf.cell` 的参数化缓存键。

保持函数名、参数名、默认值和公开端口稳定。System 和 Array 会直接依赖这些接口。

同一进程必须能连续调用不同参数：

```python
a = PD_TEST_DEVICE(metal_length=50)
b = PD_TEST_DEVICE(metal_length=150)
```

不要在工厂内部创建固定命名且不作为返回值的 helper cell。它会留在全局 KLayout cell 表，
第二个参数实例可能报 `Cellname ... already exists`。需要 boolean scratch 时使用匿名
`gf.Component()`。

## 放置与变换

### 添加 Reference

```python
pd = top.add_ref(PD_REF)
pad = top.add_ref(PAD_REF)
```

Reference 保留原 GDS 层级，变换只记录在实例上。

### 连接端口

```python
bend = top.add_ref(R10_REF)
bend.connect("opt_1", pd.ports["opt_1"])
```

`connect` 会移动并旋转 `bend`，使 `bend.opt_1` 与目标端口重合并相向。

### 镜像

当前 gdsfactory 语义：

- `mirror_x()`：镜像 x 坐标，即关于 y 轴镜像。
- `mirror_y()`：镜像 y 坐标，即关于 x 轴镜像。

镜像 PDK 黑盒后，P/N 的空间位置也会跟着交换。BPD 中右侧 PD 的极性判断必须来自变换后的
实际结构，不能只看变量名。

### 平移

优先表达几何关系：

```python
ref.movex(target_x - ref.ports["opt_1"].x)
ref.movey(target_y - ref.ports["opt_1"].y)
```

这样下游 PDK bbox 略变时，比未经说明的绝对经验数更容易核查。

## 显式几何

矩形也可以用四点多边形明确表示：

```python
top.add_polygon(
    [
        (X_LEFT, Y_BOTTOM),
        (X_RIGHT, Y_BOTTOM),
        (X_RIGHT, Y_TOP),
        (X_LEFT, Y_TOP),
    ],
    layer=M3,
)
```

显式几何的计算顺序应保持：

1. 从 PDK 接触区坐标得到接触宽度/高度。
2. 从工厂参数得到线宽、间距、长度、排间距。
3. 计算 taper、传输线、PAD 中心和外框。
4. 再把最终点集加入顶层。

不要先画图再反推公开端口；端口和几何应由同一组坐标变量生成。

## PD/BPD M3 的当前逻辑

当前四类 PD 器件的信号路径遵循：

```text
PD P（或指定信号接触）
  -> 10 µm 等宽 EXTEND
  -> 严格 135° TAPER
  -> 12 µm 传输线
  -> 严格 135° PAD TAPER
  -> 80 µm PAD
```

### 接触侧

PD 接触宽 4.7 µm，默认传输线宽 12 µm。严格 135° 梯形要求斜边相对轴向 45°：

```python
CONTACT_TAPER_LENGTH = (TRANS_LINE_WIDTH - CONTACT_WIDTH) / 2
# 默认 (12 - 4.7) / 2 = 3.65 µm
```

先画 `10 × 4.7 µm` 等宽 EXTEND，再从 EXTEND 末端开始 taper。不要在 taper 后恢复旧的
15 µm 延伸段。

### PAD 侧

传输线 12 µm 展宽到 PAD 底边 80 µm：

```python
PAD_TAPER_LENGTH = (PAD_WIDTH - TRANS_LINE_WIDTH) / 2
# 默认 (80 - 12) / 2 = 34 µm
```

### 单 PD 与 DUAL_PD

- P 接触属于信号网，接中央 PAD。
- N 接触通过回接矩形接左右同一个 ground 平面。
- `DUAL_PD` 复制第二行，纵向位置增加 `distance`。
- 默认 M3 合并后应为 2 个连通网：signal 与 ground。

### BPD 与 DUAL_BPD

- 左 PD 的 P 与右侧镜像 PD 的 N 属于求和信号网。
- 左侧 N 接左 ground；右侧镜像后的 P 接右 ground。
- 左右 ground 之间保留 10 µm 全高隔离槽，绝不最终 OR。
- `DUAL_BPD` 再复制一排，纵向位置增加 `distance`。
- 默认 M3 合并后应为 3 个连通网：left ground、signal、right ground。

## 布尔地平面

布尔地平面只在需求确实要求净距和回接时使用。生产代码保持手写风格，临时组件匿名：

```python
M3_EXCLUDE = gf.Component()
# 将 signal、中央 PAD、P/N 接触按显式坐标或 Reference 聚合到 M3_EXCLUDE
M3_EXCLUDE = M3_EXCLUDE.extract([M3], recursive=True)
M3_EXCLUDE.offset(
    layer=M3,
    distance=TRANS_LINE_GAP,
    flatten=True,
    corner_mode=2,
)

GROUND = gf.boolean(
    A=GROUND_RAW,
    B=M3_EXCLUDE,
    operation="not",
    layer=M3,
)
top.add_ref(GROUND)
```

关键语义：

- `Component.offset` 原位修改对象；只对专用匿名 scratch 调用。
- `gf.boolean` 返回新 Component。
- 回接矩形在差集完成后再加回，否则会被 keepout 一起扣掉。
- BPD 左右 ground 分别做差集并分别添加，不能在末尾 `or`。
- 临时 Component 不使用固定名字，不写入 `.info`，不作为公开层级接口。

## Block 层

PD 系列会用同一外框同时画六个阻挡层：

```text
M1DUMB, M1SLK,
M2DUMB, M2SLK,
M3DUMB, M3SLK
```

外框由最终器件边界统一外扩得到。六层使用完全相同的 polygon，避免不同金属层的 block
边界漂移。几何改变后要同步重算外框，但不要改变未涉及的光口或 PDK Reference 变换。

## 复合 Device

复合 Device 可以调用另一个 `NEW_module_library` 工厂，例如：

```text
DUAL_PD_SUM_TEST_DEVICE
  -> DUAL_PD_SUM_MMI_TEST_DEVICE

DUAL_BPD_SUM_TEST_DEVICE
  -> DUAL_BPD_SUM_MMI_TEST_DEVICE

MZM_DEVICE
  -> MZM_PD_DRIVE_DEVICE
```

组合步骤：

1. 以相同参数实例化子 Device。
2. 添加所需 PDK MMI/bend/phase shifter。
3. 由实际端口差计算 S-bend offset 或直线长度。
4. 用 `connect` 完成内部光路。
5. 只转发新的最外层接口。

不要复制子 Device 的内部 P/N 或传输线多边形；修改只应发生在负责该几何的最底层 Device。

## 公开端口

典型 PD 类公开端口：

- `opt_1`, `opt_2`, ...：光学接口。
- `G_left`：左地 PAD 外侧电端口。
- `S_BPD_sum`：中央信号 PAD 电端口。
- `G_right`：右地 PAD 外侧电端口。

优先转发已有端口：

```python
top.add_port("opt_1", port=pd.ports["opt_1"])
top.add_port("G_left", port=pd.ports["G_left"])
```

手动创建电端口时，坐标必须落在对应 PAD 外边，orientation 向器件外侧，layer/type 与
System 预期一致。不要随意重命名，Array 会按名字做对齐。

## 输出逻辑

可复用模块的导入不应写文件或打开 GUI：

```python
if __name__ == "__main__":
    project = DEVICE_FACTORY()
    print_ports("Project public ports", project)
    GDS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = GDS_DIR / "DEVICE_NAME.gds"
    project.write_gds(output_path, with_metadata=True)
    print(f"\nGDS 已生成：{output_path}")
    project.show()
```

文件名要与模块目录和正式调用约定一致。自动回归时将输出重定向到临时目录并抑制 `show()`。

## 修改现有手写器件的规则

这套代码重视局部、可核对的修改：

1. 先读完整原文件和直接调用方。
2. 保留中文分区、变量命名、显式坐标和 main 写法。
3. 只改用户指定的几何段，不顺手重构其他代码。
4. 保持工厂签名和公开端口。
5. 用户要求仅 PDK 时，不调用 `Device_module_library` 成品。
6. 用户要求先审阅时，在独立目录生成候选 Python/GDS/预览，原文件保持不变。
7. 不擅自加入参数检查、断言、debug metadata、动态命名体系或额外层级。
8. 所需 boolean scratch 使用匿名 Component，避免同进程 cell 名冲突。
9. 修改后先测不同参数连续实例化，再测 System 和 Array。

## 当前代码中需要明确记录的问题

这些是代码现状，不应在新设计中照抄：

1. `DUAL_PD_SUM_MMI_TEST_DEVICE` 的第二只 S-bend 只接到 `PD.opt_1`，没有接
   `MMI.opt_3`；该 MMI 分支悬空。
2. `DUAL_BPD_SUM_MMI_TEST_DEVICE` 中对应的两只 S-bend 也没有分别接到两只 MMI 的
   `opt_3`，存在两个悬空分支。
3. `MZM_PD_DRIVE_DEVICE` 在模块导入时就构造默认 `MZM_DEVICE()`，自身工厂没有参数，所以上层
   无法传播 MZM 的 `gap/DIFF_LENGTH`；它只转发五个光口，丢失 MZM 的电端口。
4. `MZM_DEVICE` 的输出 MMI Reference 先按一个端口 connect，后又按另一个端口 connect；第二次
   会重新变换整个 Reference，对当前对称几何可能成立，但对 PDK 端口变化较脆弱。
5. PD、BPD 和 DUAL_BPD 的工厂返回顶层曾共用/沿用 `"PD_TEST_GDS"` 命名。返回顶层由
   `@gf.cell` 管理通常能够工作，但跨模块同名仍会降低调试可读性，新的独立器件应使用对应名称。
6. PAD 没有 PDK 逻辑电端口，PD 的 P/N 接触坐标又由上层硬编码；更新源 PD/PAD GDS 时必须重新
   核对接触和 bbox，不能只看 loader 成功。

本 Skill 只记录这些问题，不代表用户授权修改。诊断任务只报告；只有明确要求修复时才更改源码。

## Device 检查清单

- [ ] `@gf.cell` 工厂可复用且参数确定性明确。
- [ ] 只调用批准 PDK 和允许的直接子 Device。
- [ ] 所有层来自 `LAYER`，波导来自批准 cross-section/固定 PDK bend。
- [ ] Reference 的镜像、平移、连接顺序明确。
- [ ] 显式坐标由同一组几何变量推导。
- [ ] 135° taper 斜边满足 `|Δx|=|Δy|`。
- [ ] ground 回接、隔离槽和连通网语义正确。
- [ ] block 六层外框同步。
- [ ] 公开端口名、层、宽度、方向、类型稳定。
- [ ] 工厂内部没有固定命名的非返回 helper cell。
- [ ] 导入模块不会写 GDS 或打开 viewer。

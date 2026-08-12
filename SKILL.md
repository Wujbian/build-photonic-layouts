---
name: build-photonic-layouts
description: "Understand, design, modify, review, and validate gdsfactory photonic layouts organized from local ICRD/ZJLAB PDK through NEW_module_library Device and NEW_system_library System/Array to GDS. Use when working on this repository architecture; adding fixed PDK GDS and manifest ports; building PD, BPD, MMI, MZM, GC, or multi-channel devices; routing test systems; creating parameter arrays; diagnosing port, cache, cell-name, or import-side-effect failures; or preserving the project's hand-written Chinese-section and explicit-coordinate coding style."
---

# Build Photonic Layouts

## 核心目标

沿单向层次完成版图任务：

```text
工艺层/截面/固定GDS/manifest
    -> PDK loader
        -> Device/Module
            -> Test System
                -> Parameter Array
                    -> GDS + 回读验证
```

把工艺事实留在 PDK，把功能几何留在 Device，把 GC/测试光路留在 System，把参数扫描和排布
留在 Array。不要跨层复制内部几何。

当前工程基于 Python 3.12、gdsfactory 9.45.x/KLayout 语义。处理其他版本时先确认
`mirror_x/mirror_y`、`Component.offset`、routing 和 port API。

## 首先判断任务层级

| 用户请求 | 负责层 | 必读参考 |
|---|---|---|
| 登记 GDS、层号、截面、端口 manifest | PDK | [pdk.md](references/pdk.md) |
| 新建/修改 PD、BPD、DUAL、MMI、MZM 等可复用单元 | Device | [device.md](references/device.md) |
| 加 GC、弯曲、MMI、测试光路、系统接口 | System | [system.md](references/system.md) |
| gap/width/length/distance 扫描和晶圆排布 | Array | [system.md](references/system.md) |
| 报错、短路、端口错位、cell name 冲突、发布检查 | Validation | [validation.md](references/validation.md) |
| 从空文件按项目风格起步 | Template | [templates.md](references/templates.md) |

遇到跨层任务时先读 [architecture.md](references/architecture.md)，再只加载直接相关参考。

## 不可破坏的项目约束

1. 保持依赖方向：`PDK -> NEW_module_library -> NEW_system_library -> ARRAY`。
2. 用户要求“从零、只能调用 ZJLAB/ICRD PDK”时，禁止导入 `Device_module_library`。
3. 使用 `LAYER["..."]` 和已定义 cross-section，不在几何中散落裸 layer/datatype。
4. 从 manifest/实际 `Component.ports` 获取端口，不凭相似器件猜名称、坐标、宽度或方向。
5. 保持公开工厂名称、参数签名和端口契约，除非用户明确授权改变接口。
6. 模仿现有六个中文分区、全大写几何量、显式坐标、`add_polygon`、`@gf.cell` 和 main 写法。
7. 只实现用户要求的几何。不要顺手加入安全检查、断言、debug metadata、helper hierarchy、
   动态命名框架或不相关重构。
8. 所需 boolean/offset 临时组件使用匿名 `gf.Component()`；不要创建固定命名、非返回 helper cell。
9. 不直接修改缓存的 PDK Component；只通过 `add_ref` 使用。
10. 诊断/评价任务只读；“修改/实现”才授权写源码。用户要求先预览时，只写独立 review 目录。

## 工作流程

### 1. 建立真实上下文

定位 `<CORE_DIR>`，读取：

- 目标 Python 文件完整内容。
- 直接上游 PDK/Device 和直接下游 System/Array。
- 对应 manifest 记录与公开端口。
- 同目录正式 GDS 名称和当前 main 输出名。

先运行只读结构审计：

```bash
python scripts/audit_layout_project.py <CORE_DIR>
```

把脚本 WARN 当成调查入口，不自动改代码。现有 Array 的无 main guard、文件名漂移等是已知代码
现状，是否修复取决于用户范围。

### 2. 确认 PDK 真源

激活统一运行时：

```python
from pdk_library.components.ICRD_pdk import activate

ICRD_PDK = activate()
```

使用公开 loader：

```python
from pdk_library.components.ICRD_pdk import ICRD_PDK_import, component_data
from pdk_library.components.ZJLAB_pdk import ZJLAB_PDK_import

GC_REF = ICRD_PDK_import("GC_Focus_O")
PD_REF = ZJLAB_PDK_import("OA_11_PD_SI_WB_V1P1")
```

检查 `review_status`。ICRD loader 会拒绝未审核 waveguide port；ZJLAB loader 当前不会，因此
ZJLAB placeholder 必须人工核对。GC vertical port 只在 manifest/info，不在平面 `ports` 中。

### 3. 只在负责层实现

#### PDK

登记 GDS/top cell/bbox/端口，验证后由 loader 返回带端口 wrapper。不要在 Device 中直接
`gf.import_gds` 绕过 manifest。

#### Device

在参数化 `@gf.cell` 中：

1. 添加 PDK/子 Device Reference。
2. 先镜像/平移，再从变换后的端口读取连接关系。
3. 用同一组显式几何变量画 taper、line、PAD、ground、block。
4. 用 `connect` 完成内部光路。
5. 转发稳定的光、电端口并返回 Component。

#### System

原样下传 Device 参数，放置 GC/MMI/bend/straight，使用 `connect`、`route_single` 或
`route_bundle` 完成光路，并提升 G/S/G 与真实顶层光纤接口。不要修改 Device 内部 M3。

#### Array

只实例化不同参数的 System，按公开光口与 G/S/G 对齐、设置间距、写顶层 GDS。不要重画
Device。需要被导入复用时使用工厂 + main guard；维护现有脚本时先尊重其原形式。

### 4. 把端口当成正式 API

对每个顶层端口核对：

```text
name, center, width, orientation, layer, port_type
```

优先 `top.add_port(name, port=reference.ports[name])`。只有 PDK 没有注册的合成端口才手动创建。
不要把 `GC_Focus_O.opt_2` 的平面波导连接点冒充垂直光纤端。

### 5. 在生产代码之外验证

至少完成：

1. 默认实例化。
2. 同一 Python 进程连续实例化两组不同参数。
3. 直接 System caller 实例化。
4. 所有受影响 Array 在独立进程完整写出。
5. GDS 用新的 KLayout Layout 回读。
6. 端口、bbox、层、cell 数和必要连通域检查。
7. 几何声称不变时逐层递归 XOR。

PD/BPD M3 任务再检查 10 µm 等宽 EXTEND、3.65/34 µm 的 135°斜边、ground keepout、回接、
隔离槽和网络数量。完整方法见 [validation.md](references/validation.md)。

### 6. 交付

报告：

- 改了哪些负责层和文件。
- PDK/Device/System/Array 的调用关系。
- 端口或参数是否变化。
- 运行了哪些真实 caller。
- 正式 GDS 是否更新。
- 已知但未获授权修复的问题。

提供可点击的绝对文件路径。不要把临时 GDS、PNG、`__pycache__` 或审阅脚本混入生产库。

## 修改现有代码时的最小差异原则

先从原文件的目标几何段修改，不先重写整个工厂。保持：

- 原有中文注释与分区。
- 原有变量命名和显式点集。
- 原有 PDK 调用方式。
- 原有公开端口。
- 原有 main 输出流程。

如果某项改进虽合理但不属于请求，例如补参数校验、修另一个悬空 MMI 分支、统一文件名或增加
metadata，只在报告中指出并等待授权。

## 已知现状不能当模板照抄

- ZJLAB 多个端口仍是 placeholder；加载成功不代表审核完成。
- DUAL_PD/DUAL_BPD 的 MMI 包装层存在确定的悬空分支。
- 普通四类 System 的公开 `opt_1` 是已连接 GC 波导端 marker，不是真实 vertical fiber port。
- MZM System 与 ARRAY_1..7 是导入即构图/写盘/show 的顶层脚本。
- ARRAY_2 与 ARRAY_6 顶层 cell 名重复且 ARRAY_6 名称不描述真实扫描参数。
- MZM_PD_DRIVE 不传播 MZM 参数，也不提升电端口。

先确认用户是否要修复这些问题；不要把审阅发现扩展成未经授权的修改。

## 资源导航

- [architecture.md](references/architecture.md)：完整分层、真实调用图、目录和数据流。
- [pdk.md](references/pdk.md)：层表、截面、ICRD/ZJLAB loader、manifest、缓存和 GC 端口。
- [device.md](references/device.md)：手写 Device、PD/BPD M3、布尔 ground、block、组合器件。
- [system.md](references/system.md)：GC/route/MMI、普通/DUAL/MZM/QUAD System 与 ARRAY_1..7。
- [validation.md](references/validation.md)：审阅副本、同进程回归、GDS 回读、连通和故障定位。
- [templates.md](references/templates.md)：符合项目风格的 Device、System、Array 起始模板。
- [audit_layout_project.py](scripts/audit_layout_project.py)：不导入项目的只读 AST 结构审计。

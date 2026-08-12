# PDK → Device → System 总体架构

## 目录

- [设计目标](#设计目标)
- [单向依赖链](#单向依赖链)
- [四层分别负责什么](#四层分别负责什么)
- [当前工程的真实调用图](#当前工程的真实调用图)
- [目录契约](#目录契约)
- [数据如何逐层流动](#数据如何逐层流动)
- [参数如何逐层流动](#参数如何逐层流动)
- [端口是层与层之间的接口](#端口是层与层之间的接口)
- [一次完整任务的执行顺序](#一次完整任务的执行顺序)

## 设计目标

这套代码把“工艺事实”“器件几何”“测试系统”和“参数阵列”分开。这样做有四个目的：

1. PDK 的层号、端口和固定 GDS 只有一个真源。
2. Device 只描述可复用版图单元，不掺入晶圆测试阵列逻辑。
3. System 只围绕 Device 增加光栅、测试光路和对外接口。
4. Array 只做参数扫描、对齐和排布，不重新实现器件。

## 单向依赖链

```mermaid
flowchart LR
    L["Layer map"] --> P["Local PDK runtime"]
    X["Cross-sections"] --> P
    G["Fixed GDS + manifest ports"] --> P
    P --> D["NEW_module_library / Device"]
    D --> S["NEW_system_library / System"]
    S --> A["ARRAY_SYSTEM / parameter sweep"]
    A --> O["Top-level GDS"]
```

只允许依赖箭头从左向右：

- PDK 不导入 Device。
- Device 不导入 System。
- System 不导入 Array。
- 新器件从零实现时，只调用 PDK 和其他明确允许的 `NEW_module_library` 组合模块。
- 用户要求“只能调用 ZJLAB/ICRD PDK”时，禁止借用 `Device_module_library` 的成品结构。

## 四层分别负责什么

| 层 | 输入 | 核心职责 | 输出 | 不负责 |
|---|---|---|---|---|
| PDK | 工艺层表、截面、固定 GDS、manifest | 激活运行时 PDK；可靠导入黑盒；恢复审核端口；缓存组件 | 带真实端口的 PDK Component | 拼装具体测试结构 |
| Device/Module | PDK Component、尺寸参数 | 放置、镜像、连接、显式画多边形；形成一个可复用功能单元 | 参数化 `@gf.cell` 和稳定公开端口 | GC 阵列、晶圆参数扫描 |
| System | Device、GC、弯曲、MMI、直波导 | 完成测试光路、GC、电接口转发和系统级布局 | 可独立测试的 System Component | 改写 Device 内部几何 |
| Array | 多组 System 参数 | 实例化、按端口对齐、设置间距、输出整组测试结构 | 阵列 GDS | 新建 PDK/Device 物理结构 |

## 当前工程的真实调用图

```mermaid
flowchart TD
    PDK["ICRD/ZJLAB PDK"]

    PDK --> PD["PD_TEST_DEVICE"]
    PDK --> BPD["BPD_TEST_DEVICE"]
    PDK --> DPD["DUAL_PD_SUM_TEST_DEVICE"]
    PDK --> DBPD["DUAL_BPD_SUM_TEST_DEVICE"]
    PDK --> MZM["MZM_DEVICE"]
    PDK --> QD["QUAD_BPD_SUM_TEST_DEVICE"]

    DPD --> DPDMMI["DUAL_PD_SUM_MMI_TEST_DEVICE"]
    DBPD --> DBPDMMI["DUAL_BPD_SUM_MMI_TEST_DEVICE"]
    MZM --> MZMPD["MZM_PD_DRIVE_DEVICE"]

    PD --> PDS["PD_TEST_SYSTEM"]
    BPD --> BPDS["BPD_TEST_SYSTEM"]
    DPDMMI --> DPDS["DUAL_PD_MMI_TEST_SYSTEM"]
    DBPDMMI --> DBPDS["DUAL_BPD_MMI_TEST_SYSTEM"]
    QD --> QS["QUAD_BPD_SUM_TEST_SYSTEM"]
    MZMPD --> MZMS["MZM_PD_DRIVE_TEST_SYSTEM"]
    PD --> MZMS

    PDS --> A1["ARRAY_1: gap/width"]
    PDS --> A2["ARRAY_2: metal length"]
    BPDS --> A3["ARRAY_3: gap/width"]
    BPDS --> A4["ARRAY_4: metal length"]
    DPDS --> A5["ARRAY_5: gap/width"]
    DPDS --> A6["ARRAY_6: row distance"]
    DBPDS --> A7["ARRAY_7: row distance"]
```

`MZM_PD_DRIVE_DEVICE` 还会直接从 ZJLAB PDK 取 PD 和 PAD 黑盒。图中省略所有重复 PDK 边，
只突出 `NEW_*` 库之间的组合关系。

## 目录契约

以 `<CORE_DIR>` 表示工程根目录：

```text
<CORE_DIR>/
├── Rule_for_layout/
│   └── pdk_library/
│       ├── layers/icrd_layers.py
│       ├── cross_sections/cross_sections.py
│       └── components/
│           ├── ICRD_pdk/{loader.py, manifest.yml, ...}
│           └── ZJLAB_pdk/{loader.py, manifest.yml, *.gds, ...}
├── NEW_module_library/
│   └── <MODULE_NAME>/
│       ├── PYTHON/<MODULE_NAME>.py
│       └── GDS/<MODULE_NAME>.gds
└── NEW_system_library/
    └── <SYSTEM_NAME>/
        ├── PYTHON/<SYSTEM_NAME>.py
        └── GDS/<SYSTEM_NAME>.gds
```

代码依赖这个固定深度反推路径：

```python
SCRIPT_FILE = Path(__file__).resolve()
PROJECT_DIR = SCRIPT_FILE.parents[1]
CORE_DIR = SCRIPT_FILE.parents[3]
PDK_DIR = CORE_DIR / "Rule_for_layout" / "pdk_library"
GDS_DIR = PROJECT_DIR / "GDS"
```

若改变目录深度，先改路径推导，再执行任何 PDK 导入；不要把某台机器的盘符写进可发布模板。

## 数据如何逐层流动

### 1. 工艺数据

`icrd_layers.py` 把工艺层名映射成 `(layer, datatype)`。所有上层只使用 `LAYER["M3"]`
这类名称，不在几何代码中散落 `643/1`。

### 2. 黑盒数据

固定器件由 GDS 提供几何，由 manifest 提供顶层 cell、bbox 和端口。Loader 把两者组合成
带 gdsfactory 端口的 wrapper，并在同一进程缓存。

### 3. Device 数据

Device 将黑盒 Reference 和手写 polygon 放进一个参数化 Component，最后只通过公开端口
暴露必要接口。内部 Reference 名、绝对坐标和临时多边形不应成为下游依赖。

### 4. System 数据

System 从 Device 端口读取当前位置、方向、宽度和层，放置 GC/MMI/bend 并连接。System
不应靠复制 Device 内部坐标来猜连接点。

### 5. Array 数据

Array 从 System 的光口和 G/S/G 端口读取 bbox 与中心，做对齐和间距计算。Array 不知道
PD 的 P/N 接触、多层 block 或内部弯曲的细节。

## 参数如何逐层流动

参数从 Array 向下传，几何和端口从 PDK/Device 向上传：

```text
Array 参数组
    -> System(gap, metal_width, metal_length, distance)
        -> Device(同名参数)
            -> 显式坐标与 PDK Reference 变换
```

原则：

- 下游使用与上游相同的参数名和默认值，不在中途悄悄换语义。
- 新参数只影响它声明负责的几何。
- 保持工厂函数名、参数签名和公开端口稳定，避免所有调用方连锁修改。
- 测试至少包含同一进程连续构造两个不同参数实例；只测默认值会漏掉缓存和 cell 命名问题。

## 端口是层与层之间的接口

每个端口至少携带：

- `name`
- `center=(x, y)`
- `width`
- `orientation`
- `layer=(layer, datatype)`
- `port_type`

连接遵循“端口朝外”的定义。`reference.connect("source_port", target_port)` 会旋转并平移整个
Reference，使两个端口重合且方向相对。镜像会改变端口坐标和方向，因此应先明确镜像语义，
再连接或重新读取变换后的端口。

顶层公开端口通常直接转发：

```python
TOP.add_port("opt_1", port=GC.ports["opt_2"])
TOP.add_port("G_left", port=DEVICE.ports["G_left"])
```

不要重复手写已经存在的端口坐标；只有合成标记端口或 PDK 没有注册的垂直端口才需要显式创建。

## 一次完整任务的执行顺序

1. 确认任务属于 PDK、Device、System 还是 Array。
2. 读取目标文件及直接上游，不从相似成品复制未知结构。
3. 查 manifest 和实际端口，记录端口名、中心、方向、宽度、层、审核状态。
4. 建立或修改 `@gf.cell`，只实现本层负责的内容。
5. 转发公开端口，保持调用契约。
6. 在 main 中生成单个默认 GDS；自动测试时抑制 viewer 并写到临时目录。
7. 在同一进程测试至少两个参数，再测试直接 System 和 Array 调用方。
8. 写出后用新 Layout 回读，确认 top cell、端口、层、bbox 和连通性。

分别阅读 [pdk.md](pdk.md)、[device.md](device.md)、[system.md](system.md) 和
[validation.md](validation.md) 获取各层的具体实现规则。

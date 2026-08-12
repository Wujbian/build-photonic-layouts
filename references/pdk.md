# PDK 层：工艺与固定器件的唯一真源

## 目录

- [PDK 层的边界](#pdk-层的边界)
- [统一层表](#统一层表)
- [统一截面](#统一截面)
- [激活本地 ICRD PDK](#激活本地-icrd-pdk)
- [ZJLAB 固定器件加载](#zjlab-固定器件加载)
- [ICRD 固定器件加载](#icrd-固定器件加载)
- [manifest 的职责](#manifest-的职责)
- [GC 垂直端口的特殊处理](#gc-垂直端口的特殊处理)
- [缓存与 cell 生命周期](#缓存与-cell-生命周期)
- [新增固定 PDK 器件](#新增固定-pdk-器件)
- [PDK 层检查清单](#pdk-层检查清单)

## PDK 层的边界

PDK 层负责把工艺和固定 GDS 变成可靠、可复用的 gdsfactory 对象。它必须回答：

- 某个层名对应哪个 GDS layer/datatype？
- 某类波导使用哪些 core/cladding/trench 层、默认宽度和弯曲半径？
- 某个固定 GDS 的顶层 cell 是什么？
- 端口在哪里、朝向哪里、宽度和类型是什么？
- 同一进程重复调用时，是否返回仍然有效的同一缓存对象？

PDK 层不负责放置测试光栅、画某个 PD 的传输线或组成参数阵列。

## 统一层表

源文件：`Rule_for_layout/pdk_library/layers/icrd_layers.py`。

`LAYER` 是从 ICRD `.lyp` 生成的字典，例如：

```python
from pdk_library.layers.icrd_layers import LAYER

SIWG_CORE = LAYER["SIWG_CORE"]  # (600, 1)
SIWG_CLAD = LAYER["SIWG_CLD"]   # (600, 10)
M1 = LAYER["M1"]                # (641, 1)
M2 = LAYER["M2"]                # (642, 1)
M3 = LAYER["M3"]                # (643, 1)
V1 = LAYER["V1"]                # (651, 1)
V2 = LAYER["V2"]                # (652, 1)
```

规则：

- 上层代码只引用层名，不硬编码数字。
- 新增或修正层号只在统一层表处理。
- core、cladding、trench、dummy、slot、OPC block 是不同 datatype，不能因为 layer 主号相同而混用。
- 端口层必须与实际波导 core 层一致，否则 `connect` 或 netlist 检查可能产生伪断路。

## 统一截面

源文件：`Rule_for_layout/pdk_library/cross_sections/cross_sections.py`。

当前核心截面：

| 名称 | core | 默认宽度 | cladding/trench | 默认半径 |
|---|---|---:|---|---:|
| `rib_Si` | `SIWG_CORE` | 0.38 µm | SI cladding + NWG2/NWG3 trench | 10 µm |
| `rib_SiN` | `NWG2_CORE` | 1 µm | NWG2 cladding + NWG3/SI trench | 30 µm |
| `rib_SiN3` | `NWG3_CORE` | 1 µm | NWG3 cladding + NWG2/SI trench | 30 µm |

使用已有截面生成直波导和参数化弯曲：

```python
from pdk_library.cross_sections import cross_sections as xs

straight = gf.components.straight(length=50, cross_section=xs.rib_Si)
s_bend = gf.components.bend_s_offset(
    offset=vertical_distance,
    radius=10,
    p=1,
    with_arc_floorplan=False,
    cross_section=xs.rib_Si,
)
```

固定流片弯曲如果已经由 PDK GDS 给出，应优先调用该固定黑盒，而不是用通用几何冒充。

## 激活本地 ICRD PDK

公开入口：

```python
from pdk_library.components.ICRD_pdk import activate

ICRD_PDK = activate()
```

`activate()` 的真实逻辑：

1. 查询当前 active PDK。
2. 若已经是同名 `icrd_local`，直接复用。
3. 否则仅创建一份 `gf.Pdk`，注册 `LayerMap`、本地 cross-sections 和 `gf.gpdk.PDK` 基础能力。
4. 激活并返回。

所有 `NEW_*` 模块应共享这一份运行时 PDK。不要在每个器件中创建不同层表或不同 PDK 名称。
固定 ICRD/ZJLAB 黑盒并没有注册到 `gf.Pdk.cells`；激活 PDK 后仍必须显式调用对应 loader。
`pdk_library/__init__.py` 本身不会自动激活。

复用判断只比较 PDK 名称，不核对对象身份、版本、层表或截面；不要在同一进程激活另一个也叫
`icrd_local` 的 PDK。加载任一 ICRD/ZJLAB 器件还会把全局 active PDK 切回 `icrd_local`。

vendor 树中还包含 Luceda/IPKISS 技术代码和另一份层映射，但当前 gdsfactory runtime 不导入它；
这里的正式真源仍是本地 `icrd_layers.py`、`cross_sections.py` 和固定 GDS loader。

## ZJLAB 固定器件加载

公开 API：

```python
from pdk_library.components.ZJLAB_pdk import (
    ZJLAB_PDK_import,
    component_data,
    list_components,
    print_ports,
)

PD_REF = ZJLAB_PDK_import("OA_11_PD_SI_WB_V1P1")
PAD_REF = ZJLAB_PDK_import("EP_22_PAD_NA_80_WB_V1P1")
R10_REF = ZJLAB_PDK_import("OP_13_EULER_BEND_SI_R10_WB_V1P1")
```

Loader 的执行顺序：

1. 调用 `activate()`，确保处于统一 PDK。
2. 查询按器件名缓存的 wrapper；缓存 cell 仍存活则直接返回。
3. 从 `manifest.yml` 读取 GDS 文件、top cell 和端口。
4. 用 `gf.import_gds(..., rename_duplicated_cells=True)` 导入黑盒。
5. 将通用 `TOP` 等名称改成库内唯一名，避免导入下一份 GDS 时产生误导性冲突。
6. 新建 `<name>_WITH_PORTS` wrapper，引用黑盒并逐个恢复端口。
7. 将来源库和 GDS 名记录在 wrapper info，写入缓存并返回。

重要限制：当前 ZJLAB loader 会恢复 manifest 中的端口，但不会根据 `review_status` 拒绝
`placeholder`。所以使用 ZJLAB 器件前必须主动查看 `component_data(name)` 或 manifest。

当前需要特别留意：`OA_11_PD_SI_WB_V1P1` 和 `OP_13_EULER_BEND_SI_R10_WB_V1P1`
仍含 placeholder 端口记录。代码能够加载不等于端口已经完成工艺审核。

当前 ZJLAB manifest 有 27 个器件；其中 21 个器件共 62 个端口仍为 placeholder，只有
5 个器件共 18 个端口为 reviewed，PAD 条目没有逻辑端口。`list_components()` 表示“已登记”，
不表示“全部可安全自动布线”。

`component_data()` 只返回顶层字典的浅拷贝，嵌套端口列表仍来自 manifest 缓存；只读使用，
不要原地修改嵌套字段。Loader 返回的 Component 同样是共享缓存对象，应始终 `add_ref`，不要
直接移动、flatten、offset 或向其添加 polygon/port。

## ICRD 固定器件加载

公开 API：

```python
from pdk_library.components.ICRD_pdk import (
    ICRD_PDK_import,
    component_data,
    list_components,
    list_gds_files,
    load_raw_gds,
)

GC_REF = ICRD_PDK_import("GC_Focus_O")
```

ICRD 分成两种加载模式：

- `load_raw_gds(filename)`: 只导入原始 GDS，不猜测、不创建端口。适合人工检查或尚未审核的器件。
- `ICRD_PDK_import(name)`: 只加载 manifest 中登记且 waveguide port 已审核的器件。

当前正式 ICRD GDS 目录包含 46 个原始 GDS，但 manifest 只登记 `GC_Focus_O` 和
`MMI_Si_1x2_O` 两个可直接布线 wrapper；其余器件只能以无端口 raw GDS 使用，直到完成审核。

带端口加载还会：

1. 拒绝没有 `waveguide_ports` 的记录。
2. 拒绝 `review_status` 不属于 `reviewed/approved/verified` 的 waveguide port。
3. 核对实际 GDS bbox 与 `expected_bbox_um`，容差 0.002 µm。
4. 检查每个端口是否位于与其 orientation 对应的 bbox 边界。
5. 将 `vertical_ports` 序列化到 `component.info["vertical_ports_json"]`。

因此 ICRD `ICRD_PDK_import` 比 ZJLAB loader 的端口门槛更严格。

## manifest 的职责

manifest 是 GDS 与 gdsfactory 语义之间的桥梁。典型字段：

```yaml
devices:
  EXAMPLE:
    gds: EXAMPLE.gds
    top_cell: EXAMPLE_TOP
    expected_bbox_um: [-10.0, -5.0, 10.0, 5.0]
    waveguide_ports:
      - name: opt_1
        center: [-10.0, 0.0]
        width: 0.38
        orientation: 180.0
        layer: [600, 1]
        port_type: optical
        review_status: reviewed
```

端口定义原则：

- `center` 使用 µm。
- `orientation` 是端口从器件向外的方向，取 0/90/180/270 度。
- `width` 与连接截面 core 宽度一致。
- `layer` 使用真实 `(layer, datatype)`。
- `port_type` 区分 `optical`、`electrical`、`vertical_optical`。
- 不要依赖端口在 YAML 列表中的顺序；按 `name` 查找。

## GC 垂直端口的特殊处理

`GC_Focus_O` 的平面波导端口 `opt_2` 会注册到 `GC_REF.ports`：

```text
opt_2 = (10.0, 0.0), orientation=0, width=0.38, layer=(600, 1)
```

光纤中心 `opt_1=(-33.335, 0.0)` 位于 manifest 的 `vertical_ports`，不会自动成为
`GC_REF.ports["opt_1"]`。需要光纤阵列标记时：

1. 用 `component_data("GC_Focus_O")` 按名称读取 `vertical_ports`。
2. 根据 GC Reference 的镜像、旋转和平移变换该局部坐标。
3. 只将结果作为 `vertical_optical` 标记端口；不要用它参与平面波导 `connect`。

不可硬写 `GC_REF.ports["opt_1"]`，因为该端口不存在于 wrapper 的平面端口集合。

## 缓存与 cell 生命周期

两个 loader 都按名称缓存 Component，并通过 `component.kdb_cell.destroyed()` 判断缓存是否仍存活。
这解决了同一进程多模块反复导入相同固定 GDS 的成本和名称冲突。

缓存不比较源 GDS 或 manifest 的修改时间。在同一长进程中更新这些文件后，旧 wrapper 不会自动
刷新；发布/审核 PDK 更新时使用干净进程重新加载，而不是继续信任旧对象。

上层仍需遵守：

- 不要调用全局 cache clear 作为普通流程的一部分。
- 不要给非返回的临时 Component 固定 cell 名。
- 在 `@gf.cell` 中需要 boolean/offset scratch 时使用匿名 `gf.Component()`。
- `Component.offset(...)` 会原位修改对象，只能用于专用临时 Component，不能对 PDK 黑盒或顶层调用。
- `gf.boolean(...)` 返回新的 Component；将结果作为 Reference 加回顶层。

不要使用旧的 `Rule_for_layout/gds_library.py` facade 作为当前入口；它仍按旧目录结构寻找工程根
manifest，并维护另一套全局 library。当前唯一正式入口是
`pdk_library.components.ICRD_pdk` 与 `pdk_library.components.ZJLAB_pdk`。

## 新增固定 PDK 器件

1. 将 GDS 放到对应 PDK 的批准目录。
2. 用 KLayout/脚本确认 top cell、bbox、实际层和端口位置。
3. 在 manifest 登记器件，不在上层代码猜端口。
4. 端口按名称记录中心、宽度、方向、层、类型和审核状态。
5. 用公开 loader 加载，打印端口并做真实连接测试。
6. 写出临时 GDS，再用新的 KLayout Layout 回读。
7. 在独立进程运行项目已有 `pdk_library/verification/verify_pdk.py`；严格审核时增加 `--strict`。

现有 verifier 主要适配 GDS、manifest、Markdown 平铺在同一目录的 ZJLAB 结构。它只读取
`ports` 字段，不能替代 ICRD loader 对 `waveguide_ports/vertical_ports` 的验证；它还会调用
`gf.clear_cache()` 和 `gf.kcl.clear()`，绝不能嵌入正在构建设计的进程。当前 verifier 的 DRC/LVS
项目会被标为 SKIP，因此通过该脚本也不等同于通过 foundry DRC/LVS。

## PDK 层检查清单

- [ ] 层号只来自 `LAYER`。
- [ ] 波导只使用已定义 cross-section 或批准固定 GDS。
- [ ] GDS/top cell/端口都来自 manifest。
- [ ] 使用公开 loader，不在 Device 里直接 `gf.import_gds` 绕过端口审查。
- [ ] ZJLAB placeholder 端口已经人工复核。
- [ ] ICRD waveguide port 已通过 loader 审核。
- [ ] 垂直 GC 端口没有误当成平面连接端口。
- [ ] 同一进程重复加载不会产生 cell 名冲突。
- [ ] 写出和全新 Layout 回读成功。

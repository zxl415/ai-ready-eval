# FAIR 15 原则（Wilkinson et al. 2016）

来源：Wilkinson, M. D. et al. (2016). *The FAIR Guiding Principles for scientific data management and stewardship*. Scientific Data 3:160018. doi:10.1038/sdata.2016.18

> **本框架不判级。** FAIR 官方只发布 4 大原则 15 条细则，**没有定义任何就绪度等级或分级模型**。
> 本框架因此不产出等级——硬造 L0–L4 会让读者误以为存在官方分级口径。
> 输出的是：4 个维度的逐条判定、维度达标概览与整改清单。
> 若需要分级结论，请使用 `caict-2026` 框架（信通院 L0–L4）。

> **FAIR 与 AI 就绪度是两个不同问题。** FAIR 衡量数据的可发现/可访问/可互操作/可重用性，
> 面向的是数据共享与复用；「能否直接投入 AI 训练与部署」由 `caict-2026` 衡量。
> 两者可以同时跑，结论不可互相替代。

## 判定五态

`符合` / `部分符合` / `不符合` / `待核实` / `不适用`，与 `caict-2026` 一致。
判 `不适用` 只允许用于下表标注了适用条件的 4 项（A1.2、I2、I3、R1.3），且必须填 `na_reason`。

- **证据要求**：每项判定必须写 `evidence`（可定位的位置）；`符合` 项无证据一律降级为 `待核实`。
- **不判级**：本框架无锚点、无否决项、无封顶，不产出等级数字。

## 1. Findable（可发现）（F1、F2、F3、F4）

| # | 原则 | 原文 | 取证线索 | 常见失分点 |
| --- | --- | --- | --- | --- |
| F1 | 持久标识符 | (meta)data are assigned a globally unique and persistent identifier | DOI/ARK/Handle 等持久标识符；数据集页面上的 PID | 只有平台内部 ID，平台下线即失效；用 URL 充当标识符 |
| F2 | 丰富元数据 | data are described with rich metadata (defined by R1 below) | 元数据记录：标题、创建者、日期、格式、主题、覆盖范围、版本等 | 只有标题和简介，无结构化元数据 |
| F3 | 元数据含数据标识符 | metadata clearly and explicitly include the identifier of the data it describes | 元数据记录中的 identifier 字段与数据实际 PID 的对应关系 | 元数据与数据分离存放，无交叉引用 |
| F4 | 可检索注册 | (meta)data are registered or indexed in a searchable resource | 数据集在数据仓储/目录中的收录记录；仓储的检索接口 | 数据只放在个人网盘或内部服务器，无检索入口 |

## 2. Accessible（可访问）（A1、A1.1、A1.2、A2）

| # | 原则 | 原文 | 取证线索 | 常见失分点 |
| --- | --- | --- | --- | --- |
| A1 | 按标识符可检索 | (meta)data are retrievable by their identifier using a standardized communications protocol | 解析 PID 得到的访问地址；所用协议（HTTP/HTTPS/FTP/OAI-PMH 等） | 只能通过私有协议或人工申请获取 |
| A1.1 | 协议开放免费 | the protocol is open, free, and universally implementable | 协议规范名称与版本 | 使用需要商业授权的私有传输协议 |
| A1.2 | 认证与授权 | the protocol allows for an authentication and authorization procedure, where necessary | 访问控制说明；认证方式；受控访问的申请流程 | 敏感数据无访问控制机制，或全量公开无分级 |
| A2 | 元数据持久可访问 | metadata are accessible, even when the data are no longer available | 元数据与数据的分离存储安排；数据下线后元数据的留存策略 | 数据与元数据同生共死，数据下线后无任何记录 |

可判「不适用」的项：

- **A1.2**：数据集为完全公开且不含任何受控内容，无需认证与授权机制

## 3. Interoperable（可互操作）（I1、I2、I3）

| # | 原则 | 原文 | 取证线索 | 常见失分点 |
| --- | --- | --- | --- | --- |
| I1 | 正式表示语言 | (meta)data use a formal, accessible, shared, and broadly applicable language for knowledge representation | 所用格式与模式语言（JSON Schema、CSV+DCAT、RDF/OWL、Parquet schema 等） | 使用私有二进制格式或无模式的自定义文本 |
| I2 | 遵循 FAIR 的词汇表 | (meta)data use vocabularies that follow FAIR principles | 所用受控词表/本体及其 FAIR 符合性（是否为公开可解析的词汇表） | 字段取值用自由文本，无受控词表 |
| I3 | 限定引用 | (meta)data include qualified references to other (meta)data | 元数据中的关联数据集引用；引用关系是否带语义限定（如 derivedFrom、partOf） | 正文里提到相关数据集但无机器可解析的引用关系 |

可判「不适用」的项：

- **I2**：数据集不含需要受控词表描述的分类字段（全部字段为自由文本或数值）
- **I3**：数据集与其他数据集无任何关联关系（独立数据集）

## 4. Reusable（可重用）（R1、R1.1、R1.2、R1.3）

| # | 原则 | 原文 | 取证线索 | 常见失分点 |
| --- | --- | --- | --- | --- |
| R1 | 属性丰富准确 | meta(data) are richly described with a plurality of accurate and relevant attributes | 元数据属性清单；属性是否准确（与实际数据一致） | 属性稀少或与实际数据不符（如声明的格式与实际不符） |
| R1.1 | 清晰许可 | (meta)data are released with a clear and accessible data usage license | 许可文件或许可字段；许可条款是否可解析；各处声明是否一致 | 无许可声明；或多处许可声明自相矛盾 |
| R1.2 | 详细溯源 | (meta)data are associated with detailed provenance | 溯源记录：来源、采集方式、处理步骤、责任方、时间线 | 只有「由某团队整理」一句话，无处理链路 |
| R1.3 | 符合社区标准 | (meta)data meet domain-relevant community standards | 所遵循的社区标准名称与版本；符合性说明 | 未遵循任何领域标准，或声称遵循但未说明具体标准 |

可判「不适用」的项：

- **R1.3**：该数据领域尚无公认的社区标准可遵循

## 判定纪律

1. **不造等级**：本框架 `graded=false`，任何情况下都不输出 L0–L4。
2. **证据不足不判符合**：`符合` 项必须有可定位的证据；拿不到证据判 `待核实`。
3. **不适用不是逃逸口**：仅 A1.2、I2、I3、R1.3 四项可判不适用，必须写 `na_reason`。
4. **持久标识符不在数据目录里**：F1/F3/F4 取决于数据仓储侧的元数据，
   探针在本目录内测不到，判定上限是 `待核实`——需要人去仓储页面确认。
5. **许可一致性可自动核验**：R1.1 能用探针交叉核验 frontmatter、许可文件与正文三处声明，
   发现自相矛盾可直接判 `不符合`。

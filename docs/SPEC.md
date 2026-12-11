# 工位操作规范

所有坐标为整数，`rail-set` 的 `bounds` 是闭区间，`tick_mm` 为物理毫米的既约分数。一个档案有一条轨，允许多个独立的 `run`。每次巡检的 `window` 及目标印记由 `tooth-run` 建立。

## 到件

`tooth-enroll` 登记齿轮的传感器、齿距、安装偏移和方向。`tooth-ship` 接受某次巡检多条有齿轮号和帧号的原始相位。应填真实 `phase`，遮罩或未读使用 `masked` 或 `unread`，该行没有 `phase`。`tooth-read` 读取源证据和现有的物理余数。`tooth-point` 检查一个指定绝对槽是否符合有效证据，`verdict: null` 表示目前没有有效读数。

## 走位、补光和门台

`datum-set` 用静止时独立位置尺和控制盒读数签发有身份的基准。`scale` 表示每物理刻度的整数编码器步数，原始步数允许为负。后继基准在停车时记录前一基准号。`datum-point` 可以读取旧基准下的原始换算。

`move-plan` 接收 `run`、`move`、`physical` 和 `purpose`，其中 `scan` 指巡检窗口内的槽，`index` 指轨道服务门。随后 `move-go` 按 `move`、`controller` 给出数字指令；`move-arrive` 用 `observed_raw` 和读数头 `gauge` 回报实到位置。`at_target` 为假时，已测的物理到位仍留下日志。重复查询或重传同一个 `move` 时沿用已有回执，控制台按该身份去重。

先通过 `camera-set` 登记相机。`camera-snap` 要附到位编号、巡检编号、曝光号、读到的标签、相机绝对槽和实际像素。空像素用 `null`。`camera-receipt` 从曝光号取回保存的照片证据；`camera-log` 按巡检列实际曝光次数。参考门台按 `gate-enroll` 设置绝对区号标尺。在门台停车后，`gate-read` 保存该班巡检的标记、读到的区号和校验位；`gate-proof` 读取区号范围。

## 多齿相定位与跨班续扫

`tooth-locate` 读取某次 `run` 的全部有效 `present` 齿相，把每条相位按该齿头登记的齿距、安装偏移和朝向换算成同余 `物理槽 ≡ residue (mod pitch)`，用广义 CRT 合并（齿距不要求互素），再与 `tooth-run` 登记的闭窗口求交，返回 `status`（`insufficient` 无有效读数、`conflict` 同余矛盾或窗口内无解、`unique`、`multiple`、`many` 超出枚举上限）、`candidates`、`congruence` 和每条 `constraints`；`masked`/`unread` 只列入 `ignored`，不产生约束。结论只依赖档案中的相位事件，分片顺序、重新切分和同身份重报都不改变它。

`campaign-route` 是只读走位报价：`strategy` 为 `sweep`（不进门，按 `order` 的 `nearest`/`slot` 对全部候选排序）或 `gate`（先规划到 `service_gate` 的 `index` 腿；给出已归档的 `gate_proof` 后再按区号 `supported` 范围规划扫描腿）；每条腿给出建议的确定性 `move` 身份、目标物理槽、`distance_ticks` 和当前基准下的 `raw_current_epoch`，并汇总 `route_ticks` 与计划曝光数。`from_physical` 可用于从发车点做前瞻估算。`campaign-choose` 把选定策略和路线快照存为 `campaign` 事件（名字默认为 `run`）；同名同策略重放返回旧档，绑定别的策略才报错。

`campaign-status` 是重新开机后的进度视图：定位结果、门区证书及其限制范围、每个有效候选槽的全部移动回执与照片血缘、`photographed_slots`/`cleared_slots`/`pending_slots`、行车与曝光合计，以及用当前基准为待办槽生成的 `next` 命令建议。进度按**绝对槽**从已归档的 `arrival`/`exposure` 重建，与控制盒基准编号无关。

`handover-deliver`（`handover` 名字默认等于 `run`）汇总交接包，`handover-read` 按名字取回。判定规则：

- 齿相冲突或无有效证据时，结论分别为 `phase_conflict` / `insufficient_evidence`，不指定槽；
- 有合格门区证书时，候选先与证书 `supported` 求交；门区只缩小范围，不替代照片；
- 每个仍可能的候选槽都必须有一条质量合格、且与到位读数三方一致的独立照片：目标印记正照（`hit`）或合格的异印记负照；
- 恰好一个候选有正照、其余候选均有合格负照（或门区缩区后只剩一个候选且有正照）时为 `confirmed`，给出唯一 `confirmed_slots`；
- 多个候选同时有正照时为 `multiple_target_imprints`，列出全部槽，不得任选；尚有候选未拍或照片不可用时为 `in_progress`，`confirmed_slots` 只放已有正照的槽，`pending_slots` 如实列出。

每个确认槽的 `deliveries` 同时嵌入三份可独立核对的凭证：控制盒发出的 `control_receipt`（`sent_raw`、`controller`、`epoch`、`from`）、读数头的 `arrival_receipt`（`observed_raw`、`gauge`、`physical`、`at_target`、`distance`）和 `photo_receipt`（曝光号、读到的标签、相机槽位、像素），外加 `lineage` 三方一致性。这些事件与 `move-record`、`move-wire-check`、`camera-receipt`、`camera-lineage`、`gate-audit` 一样，在关闭并重开档案后仍可查。

目标未确认时，允许车在一个已 `at_target` 的槽合法停车，用 `datum-set` 在当前 `observed_physical`/`observed_raw` 上签认新零点（`previous` 指向前一基准）。旧基准的 `plan` 不能再 `move-go`（报 `older datum`）；续扫必须用新基准下的新移动身份重新计划，旧的原始步数数值在新控制盒里仍可能是可执行整数但对应别的物理槽（可用 `datum-point` 核实）。所有移动、曝光、交接都使用确定性身份，重传同一巡检动作只返回既有回执，不增加实际行车或曝光次数；该续扫规则对“先到过服务门、门区内仍有多个候选”的策略同样成立。

`scripts/replay_campaign.py` 用真实生产入口（每个动作一次 `python -m toothwatch --journal … apply <action> <请求文件>` 子进程）复跑题设 0..47 案例：三路齿相为 (pitch 6, phase 4)、(8, 2)、(4, 2)，车从 28 出发，旧零点以槽 36 为 raw 0、向小槽每刻度 +2 步，门在 0、24 刻度分区的第 1 区为 [24,47]（校验位 4），模拟相机在槽 34 拍到目标印记。`all` 依次演示门区先行正常交付（28→0→34，62 刻度、1 次曝光）、首照后在 34 换零的跨进程续扫（28→34→10，30 刻度、2 次曝光，槽 10 为合格负照）、行车地址失手（raw 68 落到槽 2）和相机槽位失手（到 34 却报槽 10）。

## 查询与人工复盘

运行 `apply <动作> <JSON 文件>`，可把文件替换成 `-` 从标准输入读取。HTTP 使用 `POST /control/<动作>`，动作参数与 CLI 一致。`book-history` 支持 `after` 序号和可选事件类别。`book-checkpoint` 可查历史游标；`book-prefix` 检查已知游标的摘要；档案可在进程退出后重新打开。CLI 的操作输入错误用退出码 2，HTTP 用 400，服务状态和动作发现分别见 `/healthz` 和 `/routes`。

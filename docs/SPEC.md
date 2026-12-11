# 工位操作规范

所有坐标为整数，`rail-set` 的 `bounds` 是闭区间，`tick_mm` 为物理毫米的既约分数。一个档案有一条轨，允许多个独立的 `run`。每次巡检的 `window` 及目标印记由 `tooth-run` 建立。

## 到件

`tooth-enroll` 登记齿轮的传感器、齿距、安装偏移和方向。`tooth-ship` 接受某次巡检多条有齿轮号和帧号的原始相位。应填真实 `phase`，遮罩或未读使用 `masked` 或 `unread`，该行没有 `phase`。`tooth-read` 读取源证据和现有的物理余数。`tooth-point` 检查一个指定绝对槽是否符合有效证据，`verdict: null` 表示目前没有有效读数。

## 走位、补光和门台

`datum-set` 用静止时独立位置尺和控制盒读数签发有身份的基准。`scale` 表示每物理刻度的整数编码器步数，原始步数允许为负。后继基准在停车时记录前一基准号。`datum-point` 可以读取旧基准下的原始换算。

`move-plan` 接收 `run`、`move`、`physical` 和 `purpose`，其中 `scan` 指巡检窗口内的槽，`index` 指轨道服务门。随后 `move-go` 按 `move`、`controller` 给出数字指令；`move-arrive` 用 `observed_raw` 和读数头 `gauge` 回报实到位置。`at_target` 为假时，已测的物理到位仍留下日志。重复查询或重传同一个 `move` 时沿用已有回执，控制台按该身份去重。

先通过 `camera-set` 登记相机。`camera-snap` 要附到位编号、巡检编号、曝光号、读到的标签、相机绝对槽和实际像素。空像素用 `null`。`camera-receipt` 从曝光号取回保存的照片证据；`camera-log` 按巡检列实际曝光次数。参考门台按 `gate-enroll` 设置绝对区号标尺。在门台停车后，`gate-read` 保存该班巡检的标记、读到的区号和校验位；`gate-proof` 读取区号范围。

## 查询与人工复盘

运行 `apply <动作> <JSON 文件>`，可把文件替换成 `-` 从标准输入读取。HTTP 使用 `POST /control/<动作>`，动作参数与 CLI 一致。`book-history` 支持 `after` 序号和可选事件类别。`book-checkpoint` 可查历史游标；`book-prefix` 检查已知游标的摘要；档案可在进程退出后重新打开。CLI 的操作输入错误用退出码 2，HTTP 用 400，服务状态和动作发现分别见 `/healthz` 和 `/routes`。

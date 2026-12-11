# 齿巡台 ToothWatch

齿巡台用于轨道工位的已知槽巡检。它接收齿相，签发单次移动，核对独立轴读数和照片，并保存值班档案。使用 Python 3.11 标准库。
## 本机运行

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m toothwatch --journal /tmp/toothwatch-shift.ndjson demo
PYTHONPATH=src python3 -m toothwatch --journal /tmp/toothwatch-shift.ndjson apply camera-receipt examples/receipt.json
PYTHONPATH=src python3 -m toothwatch --journal /tmp/toothwatch-bench.ndjson bench --rounds 40
PYTHONPATH=src python3 -m toothwatch --journal /tmp/toothwatch-fault.ndjson fault --seed 37
```

演示档案将已知槽 34 的移动和光斑照片关联起来。重复使用同一档案时，回签仍可读回。若要走一条手工链，先沿 `rail-set`、`tooth-enroll`、`tooth-run`、`tooth-ship`、`datum-set` 配置基本数据，再按 [操作规范](docs/SPEC.md) 的工序对位和回签。

## 多齿相定位与跨班续扫复跑

新增 `tooth-locate` / `campaign-route` / `campaign-choose` / `campaign-status` /
`handover-deliver` / `handover-read` 一组动作：把同一巡检的零散齿相按广义 CRT
合并成绝对候选槽（齿距不必互素，遮罩/未读不约束），结合登记窗口与合格门区区号，
再用每个候选槽的独立照片确认印记；交接包同时保留控制盒原始步数回执、独立到位
读数和照片槽位血缘，重开档案即可复查。

用题设的 0..47 轨道一键复跑（驱动脚本本身只依赖标准库，它对每个动作都启动真实的
`python -m toothwatch apply <动作> <JSON 文件>` 生产入口进程）：

```sh
python3 scripts/replay_campaign.py all --workdir /tmp/toothwatch-replay
# 也可分段演示跨进程交班（两个脚本进程，共用同一档案）：
python3 scripts/replay_campaign.py resume-a --workdir /tmp/toothwatch-replay/resume
python3 scripts/replay_campaign.py resume-b --workdir /tmp/toothwatch-replay/resume
```

案例算术：三路齿相 `(pitch 6, phase 4)`、`(8, 2)`、`(4, 2)` 在 0..47 内合并为
`x ≡ 10 (mod 24)`，候选恰为 **槽 10 与槽 34**；旧控制盒以槽 36 为 raw 0、向小槽
每刻度 +2 步，故槽 34 的指令地址是 `raw=4`，槽 10 是 `raw=52`；门台 24 刻度分区的
第 1 区是 `[24,47]`（校验位 `(1*3+1) mod 7 = 4`），读到后候选只剩 34。

脚本实际跑五条线并在末尾输出 `REPLAY_SUMMARY`：

| 演示线 | 策略 | 实际行车 | 补光曝光 | 结论 |
| --- | --- | --- | --- | --- |
| `delivery` 正常交付 | 门区先行：28→门 0 读 1 区→34 实拍 | 62 刻度（28+34） | 1 次（门读不补光） | `confirmed` 槽 34 |
| `resume-a/b` 跨进程续扫 | 逐候选近邻：首照 34 成功后在 34 换零，新基准 raw 0@34，续扫 10 | 30 刻度（6+24） | 2 次（34 正照、10 合格负照） | `confirmed` 槽 34 |
| `fault-address` | 计划槽 10（地址 52 正确），独立读数 raw 68→槽 2 | 失手留档 | 0（照片被定位闸拦截） | `in_progress` + 行车故障 |
| `fault-camera` | 车正确到 34，相机却报槽 10 | 6 | 0（`image locator disagrees` 被拒） | `in_progress` |

策略取舍：门区先行把行程从逐槽近邻的 30 刻度增加到 62 刻度，但把补光次数从 2 降到
1（用一次不耗补光的门区读数排除槽 10）；没有合格区号时必须拍完所有仍可能的槽，
本例逐槽路线更省行车但多一次曝光。续扫线验证：首照进度按绝对槽保留、换零后旧
基准计划被拒（`older datum`）、旧数值 52 在新盒（34 为零、同向 2 步/刻度）下换算成
槽 8 而非 10、续扫用新地址 `raw=48` 正确到槽 10；`resume-b` 重跑与交付段重传都不
增加游标、行车或曝光。覆盖这些不变量的测试为 `tests/test_campaign.py`（14 个处理器
级用例，含门区后多候选换零续扫）和 `tests/test_replay_cli.py`（2 个生产入口子进程
用例，含两条失手线与重复续扫）。

## 操作接口

```sh
PYTHONPATH=src python3 -m toothwatch --journal /tmp/toothwatch-shift.ndjson serve --port 22920
curl -s http://127.0.0.1:22920/healthz
curl -s http://127.0.0.1:22920/routes
curl -s -H 'Content-Type: application/json' --data-binary @examples/receipt.json http://127.0.0.1:22920/control/camera-receipt
```

Linux 与 macOS 档案使用相邻的 `.guard` 文件协调多个本地进程。把档案放在允许创建同级锁文件的目录中。

## 容器

```sh
docker compose up --build
```

服务绑定宿主回环的 22920 端口。相同容器数据卷可续查之前的巡检回执。

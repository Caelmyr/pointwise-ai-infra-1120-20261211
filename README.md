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

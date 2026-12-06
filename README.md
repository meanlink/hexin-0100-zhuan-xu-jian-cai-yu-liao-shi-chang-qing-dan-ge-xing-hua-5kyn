# 砖序

澄湾余料市场把工地剩下的成包砖板交给附近合作社，接单员常受到尺寸混批、仓批突然浸水和车辆实际载重影响。砖序将买方需求、仓批状况、运载限制和已批准替代规格合并，交付可通知买方的收料候选与现场装载回执。

```sh
python3 -m app demo
python3 -m unittest -q
python3 -m app seed
docker compose up --build -d --wait
```

Python 3.11.2、标准库 HTTP 与 CLI、SQLite WAL。Docker 入口为 `127.0.0.1:18909`，由 API、转发、后台处理、存储快照和审计五项组成。默认样例账号为 `viewer / viewer-demo`、`operator / operator-demo` 和 `admin / admin-demo`。现场分别使用查询、仓务操作和规则签发权限。

`domain/` 实现材料入库、承运约束、订阅、候选管理、通知及交付。仓储录入和审批先引导演示说明 [东堤装车场](docs/loading-desk.md)。所有业务接口的统一调用方式见 [命令接口](docs/http.md)。代码按 MIT 许可分发。

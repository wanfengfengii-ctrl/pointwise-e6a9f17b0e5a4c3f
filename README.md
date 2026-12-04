# 社区剧场联排与中场交班

舞监从剧团口令稿校对并发行联排，两端确认同一冻结稿后开场。舞监发令，侧台接纳并亮牌，侧台的现场报备由舞监核认。中场留档固定两端当时的实绩及在途原号，下一班凭留档号读取并逐项追查。

## 运行

需要 Python 3.11 标准库。在项目根目录执行控制台提供的完整回归入口 `python3 -B check_project.py`。也可用 `python3 -B -m unittest discover` 直接运行全部测试。`python3 -B demo.py` 使用两份隔离库及两个回环 HTTP 端点演示乱序、失答和重开后的原件复领。

手工服务用 `python3 -B service.py` 启动。默认舞监 `127.0.0.1:8101`，侧台 `127.0.0.1:8102`。`--state` 选择状态目录，`--desk-port` 与 `--wing-port` 可指定端口。重启沿用状态目录，初始化保留已有稿、确认、现场日志和复盘。端点用于可信本机联排，绑定名是冻结业务身份，来源由接纳端查本场配置的另一端。

## 请求顺序

发送 JSON 对象，成功返回 JSON 对象。以下请求以 `samples/rehearsal.json` 的场次 S 和端点名为例。重复请求沿用原业务号。各请求接受表中的字段，只有注明可选的字段可省略。

| 接口 | 端点 | 请求字段与结果 |
| --- | --- | --- |
| I1 校稿 | 舞监 `POST /drafts` | 提交样例的 `draft` 对象。口令定义的 `kind` 为 `cue` 或 `report`。`references` 的每对 `report`、`cue` 必须解析到本稿内正确类别。稿号对应固定校样，修改稿使用新稿号。`GET /drafts?draft=matinee-v1` 读取校样。 |
| I2 发行 | 舞监 `POST /sessions` | 提交样例 `session` 对象，得到 `card`、`revision`、`loaded`、`open`。卡片按请求指定的校样冻结口令、报备关系和绑定。 |
| I2 加载 | 两端 `POST /load` | 分别发送 `session`、本端 `endpoint` 和发行返回的 `revision`。舞监使用 `stage-desk`，侧台使用 `left-wing`。 |
| I2 开场 | 两端 `POST /open` | 先在舞监、再在侧台发送 `{"session":"S"}`。舞监核实两端加载，侧台核实舞监开场记录。两端 `GET /sessions?session=S` 均可读回冻结卡和开场状态。 |
| I3 发令 | 舞监 `POST /cues` | `{"session":"S","id":"M1","cue":"A"}` 取得原发送回执。`GET /sent-cue?session=S&id=M1` 查已提交的原发送。 |
| I4 接纳亮牌 | 侧台 `POST /accept` | `{"session":"S","id":"M1","cue":"A","source":"stage-desk"}`。也可由舞监 `POST /deliver-cue` 提交 `session`、`id`，从已发送记录投递。 |
| I5 发送报备 | 侧台 `POST /reports` | `{"session":"S","id":"R","report":"READY","cue":"A"}`。`GET /sent-report?session=S&id=R` 查指定原发送。 |
| I6 核认报备 | 舞监 `POST /acknowledge` | `{"session":"S","id":"R","report":"READY","cue":"A","source":"left-wing"}`。也可由侧台 `POST /deliver-report` 提交 `session`、`id`，从已发送记录投递。 |
| I7 受理或续办 | 舞监 `POST /archives` | 发送 `session`、`id`，可选 `label` 默认 `中场`。首次受理固定舞监截点。返回 `202 pending` 或 `200 official`。留档号在舞监库唯一，同号重投比较场次及标签。 |
| I8 原件读取 | 舞监 `GET /archives?session=S&id=K` | 返回 `pending` 或含 `archive` 和 `receipt` 的 `official`。查询待读件返回 HTTP 200，读取本身不发起续办。 |

现场查询为侧台 `GET /displays?session=S` 和舞监 `GET /acknowledgments?session=S`，均可加 `id`、`seq` 筛选实际动作。投递调用收到正式回执后保存传输答复，分别从舞监 `GET /cue-reply?session=S&id=M1`、侧台 `GET /report-reply?session=S&id=R` 查找。投递返回 `202 unconfirmed` 时可原号重投，发送记录仍可查。接纳原执包含 `source_seq`，可定位另一端的原发送。两端的本地 `seq` 各自排序。

留档交接走侧台 `POST /handoff` 和舞监 `GET /archive-request`，字段均为 `session`、`id`。它们是端点之间的业务接口。交接时的侧台截点须处在舞监受理之后、侧台首次办妥本次交接之前。两端截内的实际接纳须有截内原发送。舞监至侧台在途为截内发令扣除截内实显，侧台至舞监在途为截内报备扣除截内核认。明细按各接纳端本地任次排列，在途原号各按发送顺序排列，空集合为 `[]`。持久的截点和原件允许交接回包丢失后原参续办，正式原件保持不变。

错误统一返回 `error` 和 `detail`。字段错误为 400，未知场次、原号或校样为 404，身份重用冲突、未加载或未开场为 409，无有效业务来源、未发行口令或稿内关系不允许为 422。接纳端无法向来源端查证时返回 503，协作投递将无法确认的答复表示为 202。留档证据未齐时只有待核状态，其他现场调用继续办理。

## 样例核账

舞监先发 M0，侧台亮牌后丢回复，再从侧台发 R。舞监发 M1 后受理 K，M1 暂未投递。M2 出现在舞监截点之后并抢先亮牌，R 也在舞监截点之后核认。两端复盘截点为 2 和 2，正式亮牌仅 M0，核认为空，向侧台的在途为 M1，向舞监的在途为 R。此时现场仍见 M0 和 M2。后来送达 M1，现场添上 M1，重开后原号复领仍返回原件。`demo.py` 比较这些手算结果和真实请求结果，并输出场景记录。

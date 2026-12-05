# 抓包接口覆盖矩阵（本地 HAR 抓包样本）

更新：2026-12-05。状态口径：✅已接入后端 / 🟡已抓到待适配 / ⬜产品范围外不接 / ⚪运营位暂不接 / 🔒登录托管。

## 一、核心业务（座位 / 订单 / 卡 / 门店）

### ✅ 已接入后端
| 上游接口 | 后端 action | 说明 |
|---|---|---|
| `fp/store/org/getStoreArea` | areas | 城市列表 |
| `fp/store/org/getStoreBrief` | stores（内部映射用） | 全量门店卡片，用于给可抵扣门店补城市/照片/座位数 |
| `card/available-stores` | stores（主数据源） | 年卡可抵扣门店 221 家，按城市筛选；带 userCardId |
| `sp/store/org/getStoreDetail` | store | 门店详情（已补 isOpen） |
| `store/live_situation/query` | seats / live | 房间平面图 + 座位坐标 + 占用头像 |
| `store/live_situation/iz_open` | isOpen | 营业状态 |
| `seat/querySeatSpareTime` | occupancy | 单座占用时段（已修时间窗参数，否则上游超时） |
| `card/user_cards` | cards | 我的卡列表 |
| `seat/order/queryOrderDetails` | order | 订单详情 + 开门设备 |
| `seat/order/querySeatOrderList` | orders | 订单列表（进行中 + 历史，分页） |
| `seat/order/chooseSeatNow` | chooseSeat | 选座预校验（路由留，待联调） |
| `seat/order/openDoor/judgment_condition` | door | 开门判断/执行（路由留，待联调） |
| `seat/order/openLight` | light | 开灯（路由留，待联调） |
| （本地运维）`/api/hars` | — | 扫描 private/*.har，列出各抓包 token 有效期/UA |
| （本地运维）`/api/token` | — | 校验并保存新凭证（token 或 HAR 文本/路径），需口令登录 |
| `card/userCards/detail` | cardDetail | 单卡详情：类型/时长说明/有效期说明/可享天数，「我的」页卡详情面板 |
| `card/user_card_detail` | cardFlow | 卡流水（扣/加天数分页，total 265），「我的」页使用记录 |
| `seat/order/{storeId}/queryCancelRule` | cancelRule | 取消规则分钟数，门店详情「预约规则」 |
| `seat/order/queryWeeklyCancelCount` | weeklyCancel | 本周取消次数 / 是否禁约，「我的」页凭证区 |
| `store-space-booking-prices/list` | prices | 空间价格表（后端按 spaceId 映射；价格单位未确证，前端暂不渲染金额） |

### 🟡 已抓到，暂不接
| 上游接口 | 用途 | 备注 |
|---|---|---|
| `seat/querySpacePhoto` | 空间照片 | 两份 HAR 实测 `data` 为空，疑似无数据或参数不匹配，暂不接 |

### ✅ 人脸两步（已接通，真机到店刷脸验证通过）
| 上游接口 | 用途 | 入参 / 响应 |
|---|---|---|
| `store/home/page/upload/file`（无 applet 段） | 照片传 OSS | multipart 字段 `file` → `data[0]` 为图片 URL；后端 `_face_create` 第一步 |
| `user-face/create` | 人脸建档 | `{url, appId}` → `data:true`；后端 `_face_create` 第二步；前端「我的」人脸面板提交 |

**排查结论（2026-12-05，已闭环）**
- 抓包核对：上传 multipart 字段名 `file`、建档 body `{url, appId}`、请求头（Authorization/UA/Referer/xweb_xhr）与后端复刻一致；两接口均不带 appId query。
- 远程开门 `seat/order/openDoor/judgment_condition` 入参为 lat/lon/storeId/orderId/hardwareMessageId，**只校验订单+定位+硬件，不做人脸比对**；点开门按钮能开，与人脸档是否替换无关。人脸比对发生在门禁设备侧。
- HAR 中**没有**查询本人人脸状态/人脸图的 GET 接口（`getUserTogether` 仅返回头像昵称，无人脸字段）；平台也无删除人脸接口。
- 后端已把两步上游 code/msg、图片字节数、OSS 文件名全量回显到前端。
- **真机结果**：用户到店刷脸验证，人脸建档生效，链路正常。此前"旧脸仍能开"系走远程开门按钮、未比对人脸导致的误判。

## 二、范围外，不接入
- **储物柜**：`wxa/api/v2/stores/cabinets/*`（boxes / rental-plans / orders / cancel 等）
- **商城**：`mall-categories/list`、`mall-categories/{id}/cards`
- **租赁/条款**：`stores/rental-terms`、`cabinet/{id}/rental-plans`
- **自助设备**：`stores/{id}/printers`、`stores/{id}/auto-service-functions`
- **包间**：`study-pr-rooms/{storeId}`，两份 HAR 实测均返回 `false`（无包间），忽略

## 三、运营展示位（⚪ 暂不接，后续做页面美化再评估）
- `console_show/bannerShow`、`console_show/personPageShow`、`console_show/colorShow`、`console_show/systemPhotoShow`
- `popups/query`、`store/popups/query`
- `fp/photo/org/getAppletMessage`、`user_coupons/notice/template/part`
- `fp/store/org/store-count`、`fp/store/org/store-relevance-display-label`
- `op/store/org/getUserTogether`
- `card/sel_cards_style/{cardId}`：卡面样式图（showTypeModel 图床），暂不接

## 四、登录 / 设备
- 🔒 `org/login/appletLogin`：换 token 需微信 `wx.login` 临时 code，服务端无法自换，只能重新抓包更新托管凭证。
- `org/login/getUserLoginDevice`：登录设备查询，暂不需要。

## 四之二、范围外支付
- ⬜ `op/recharge/org/paymentPage`：充值/购买套餐支付页；本工具不做在线支付，下单只走年卡天数抵扣。

## 五、仍缺的写动作（等当前这笔订单结束后补抓 HAR）

> 抓包前提：Windows + Fiddler Classic，微信小程序里用本人年卡账号操作；每一步都保留完整请求头（Authorization、UA、Referer、appId）和响应原文。下面按操作顺序列出需要抓到的接口。

| 操作 | 要抓的接口 / 动作 | 重点观察 |
|---|---|---|
| 正式下单 / 扣天数 | `chooseSeatNow` 之后真正创建订单的接口（确认提交、年卡扣天数） | 入参：门店、座位、spaceId、起止时间、userCardId；响应：orderId、扣减后天数、订单状态码；确认是否先返回待支付、再走抵扣 |
| 签到入座 | 进入座位/开灯相关的签到接口 | 入参 orderId/seatId；响应是否转「使用中」、灯光状态 |
| 退座 / 离座 | 释放座位接口 | 入参 orderId；响应座位释放、天数是否退还（口径：立即释放、天数不退） |
| 取消预约 | 取消已支付订单接口 | 入参 orderId；响应与周取消次数回写；对照取消规则分钟数 |
| 换座 | 同店内换座位接口 | 入参原 orderId、新 seatId/spaceId |
| 延长时长 | 订单续约接口 | 入参 orderId、新结束时间；续约需提前的分钟数 |
| 开门 / 开灯 | 现有 `openDoor/judgment_condition`、`openLight` 已留路由，需在真实订单上抓一次成功请求与成功响应 | 入参设备号/orderId；响应 code、门锁/灯光状态；核对开灯接口为何此前返回 500 |

### 六、顺带待确证的只读项（抓包时一并留意）
- **价格单位**：`store-space-booking-prices/list` 里 price=600 的单位（分 / 元 / 分钟），换算成门店原价；前端目前只估金额、不下单。
- **缺失订单状态码**：1 / 2 / 3 / 5 的中文文案与颜色（现有样本只确证 4/6/7/8）。
- **整店时段聚合**：`agenda` 后端仍 501 占位；确认是否就是逐座 `querySeatSpareTime` 聚合，还是另有整店时段接口。
- **人脸建档回读**：是否有「查询本人是否已建档 / 人脸状态」的接口，便于前端提示是否需要补传。


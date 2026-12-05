# 前端改造备忘（以 frontend/index.html 参考站快照为底稿）

## 已确认要改的点

1. **凭证入口移除**：参考站前端有「粘贴 token / 上传 HAR」的页面；本项目凭证由后端托管（private/credentials.json），前端不出现 token 录入入口，抓包后由部署侧填写。
2. **站点口令流程**：
   - 参考站 `askKeyOnce` 直接弹一个密钥；本项目改为：
     - 首次打开 → `/api/setup` 自设口令（≥6 位）→ 拿 session；
     - 之后打开 → `/api/login` 校验口令 → 拿 session；
     - session 存 localStorage（复用现有 `wzz.accessKey` 机制，可改名 `wzz.session`）。
   - 写操作（下单/开门/签到/退座/取消/换座/延长）校验；订单/我的需登录；门店/座位浏览免登录。
3. **抵扣文案**：所有「月卡 0 元覆盖 / 月卡抵扣 / ¥0」改为「年卡剩余天数抵扣」；不做在线支付。
4. **我的页面**：卡券展示年卡类型与剩余天数（接口实时返回，不写死 139）；人脸录入入口保留；凭证状态改为只读展示（不提供前端更新）。
5. **接口契约**：保持相对路径 `/api/*`（stores/store/seats/occupancy/agenda/live/order/orders/har/status + book/changeSeat/extend/checkin/door/leave/cancel/settle/face/token），由后端 `UPSTREAM_ROUTES` 适配真实上游。
6. **mock 阶段**：后端 `mock:true` 时返回示例数据，前端空态/占位文案要能兜住。

## 待抓包后核对的平台规则（参考站注释里的旧值，需以现网为准）

- 开门时间窗：参考站 `advanceOpeningTime` 实测 45 分钟；
- 取消规则：开始前 ahead 分钟以上取消不扣减，之后扣 deduct 分钟；
- 订单状态码：1 待支付 / 2 ？ / 3 已支付 / 4 已取消 / 5 已关闭 / 6 使用中 / 7 已退款 / 8 已结束；
- 人脸：先传 OSS 再调建档接口；平台无删除接口；是否以新脸替换旧脸以到店刷脸为准；
- 抵扣：参考站 `settle` 原为月卡扣 1 天；年卡扣减字段以现网接口为准。

## 页面结构（底稿现状）

- 四 tab：orders 我的订单 / book 选座下单 / stores 门店 / me 我的
- 子页：store 门店详情、order 预约详情、token 更新 token（本项目删除）
- 路由：push/replace/back/go；render(page)
- 请求：jget / jpostAuth / jpost，带 `X-Access-Key` 头

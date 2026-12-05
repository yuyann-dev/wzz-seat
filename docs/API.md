# 上游自习室平台接口规格（基于本地 Fiddler HAR 解析）

## 0. 连接与鉴权

- 上游业务域名：`https://<upstream-api-host>`（抓包后填入后端配置）
- 静态/资源：`<static-host>`、OSS `<oss-bucket>.oss-<region>.aliyuncs.com`
- 鉴权头：`Authorization: Bearer <JWT>`（无 Cookie 鉴权）
- 每次请求带 `appId=<appId>`（query 或 body；值来自抓包凭证，不写死在仓库）
- **UA 与 token 绑死**：转发时必须原样携带抓包时的 `User-Agent`，UA 变版本号可能返回 12002 Token 失效。
- JWT 有效期约 30 天；过期需重新走小程序 `appletLogin` 换 token（该接口要微信 `wx.login` 临时 code，服务端无法自换，只能重新抓包更新托管凭证）。

## 1. 已确认接口（HAR 实测 200）

### 门店 / 城市
| 用途 | 方法 | 路径 | 入参 | 响应要点 |
|---|---|---|---|---|
| 城市列表 | GET | `/opsli-boot/api/v1/applet/fp/store/org/getStoreArea` | lon, lat, appId | `data.areaResults[]`：id, areaName |
| 全量门店卡片 | GET | `/opsli-boot/api/v1/applet/fp/store/org/getStoreBrief` | pageNo, pageSize, lon, lat, appId | `data.storeBriefList[]`：id, storeName, lon/lat, storeSeatAll/Used, 地址 |
| 年卡可用门店 | GET | `/opsli-boot/api/v1/applet/card/available-stores` | userCardId, storeId, appId | `data.rows[]`：storeId, storeName, distance, storeAreaName, storeBusinessTime, currentStore；`data.total` |
| 门店详情 | GET | `/opsli-boot/api/v1/applet/sp/store/org/getStoreDetail` | id(=storeId), storeLon, storeLat, appId | data：storeName, storeLon/Lat, storeSeatAll/Used, storePhotoAll[], 营业时间, 取消/预约规则字段, storePassword 等 |

### 座位图 / 座位状态
| 用途 | 方法 | 路径 | 入参 | 响应要点 |
|---|---|---|---|---|
| 座位图（房间+座位坐标） | GET | `/opsli-boot/api/v1/applet/store/live_situation/query` | storeId, startTime(`YYYY-MM-DD HH:mm:ss`), endTime, chooseWay=1, appId | `data[]`：roomId, roomName, spaceIndex, bgImgUrl, bgImgLength/Width, `seatSelectionConfigs[]`：seatId, spaceId, spaceName, seatName, coordinateX/Y, iconId, seatStatus, openBookingStatus, userId, userPhoto |
| 单座空闲时段 | GET | `/opsli-boot/api/v1/applet/seat/querySeatSpareTime` | storeId, spaceId, seatId, appId | `data[]`（空数组表示当前时段不可约） |
| 空间照片 | GET | `/opsli-boot/api/v1/applet/seat/querySpacePhoto` | storeId/spaceId | — |

### 年卡 / 卡券
| 用途 | 方法 | 路径 | 入参 | 响应要点 |
|---|---|---|---|---|
| 我的卡列表 | GET | `/opsli-boot/api/v1/applet/card/user_cards` | status, appId | `data[]`：userCardId, status, expiredTime, **remainValue（剩余天数/时长）**, cardId, showImage |
| 卡详情 | GET | `/opsli-boot/api/v1/applet/card/userCards/detail` | cardCode=DAY, userCardId, appId | data：cardName, cardTypeVo{cardTypeCode,cardTypeName}, 规则字段 |
| 卡消费流水 | GET | `/opsli-boot/api/v1/applet/card/user_card_detail` | userCardId, cardTypeCode, currentPage | `data.rows[]`：operateTime, recordType, bizType, value(负为扣减)；`data.total` |

### 订单
| 用途 | 方法 | 路径 | 入参 | 响应要点 |
|---|---|---|---|---|
| 订单列表（进行中+历史，分页） | GET | `/opsli-boot/api/v1/applet/seat/order/querySeatOrderList` | pageNo, pageSize, storeId(可选), appId | `data.seatOrderListList[]`：orderId, fullName(门店), orderStatus, areaName, studyDate, startTime, endTime, spaceName, seatName, seatId；`data.pageNo/pageCount/pageSize` |
| 订单详情 | GET | `/opsli-boot/api/v1/applet/seat/order/queryOrderDetails` | orderId, appId | data：orderId, buttonNames[]{hardwareMessageId,buttonName,deviceId,manufacturerCode,deviceType}, seatId, storeId, fullName, spaceName, seatName, studyDate, endStudyDate, orderStatus, orderType, extendStatus, lightOpenStatus, 地址, 时间规则 |
| 取消规则 | GET | `/opsli-boot/api/v1/applet/seat/order/{storeId}/queryCancelRule` | appId | data：aheadCancelBookingMinutes, bookingAheadCloseDeductMinutes, seatAheadCloseDeductMinutes, operateHardwareTime 等（均为分钟） |
| 本周取消次数 | GET | `/opsli-boot/api/v1/applet/seat/order/queryWeeklyCancelCount` | appId | data：canceledAppointmentCount, disableAppointment, autoRecoveryTime |
| 空间价格表 | GET | `/opsli-boot/api/v1/applet/store-space-booking-prices/list` | seatType, storeId, appId | `data[]`：seatType, izOpen, spacePriceList[]{spaceId, price} |

### 已抓到的写动作
| 用途 | 方法 | 路径 | 入参 | 响应要点 |
|---|---|---|---|---|
| 选座前预校验 | POST | `/opsli-boot/api/v1/applet/seat/order/chooseSeatNow` | storeId, startTime(`YYYY-MM-DD HH:mm:ss`), endTime, chooseWay=2, timeStep=60, storeAdvanceReservation=30, seatType=1, appId | `data.code` 308「可进行下一步」，`data.message` |
| 开门（判断+执行） | POST | `/opsli-boot/api/v1/applet/seat/order/openDoor/judgment_condition` | lat, lon, storeId, wifiName, lockData, hardwareMessageId, orderId, appId | `data.code` 2000「门已开 灯已开」 |
| 开灯/关灯 | POST | `/opsli-boot/api/v1/applet/seat/order/openLight` | orderId, type, lat, lon, wifiName, appId | `data.code` 316「开灯成功」 |
| 人脸照片上传 OSS | POST | `/opsli-boot/api/v1/store/home/page/upload/file`（注意：无 applet 段） | multipart/form-data，字段名 `file`（图片） | `data[]`：OSS 图片 URL 数组，取 `data[0]` |
| 人脸建档 | POST | `/opsli-boot/api/v1/applet/user-face/create` | `{url: OSS图片URL, appId}` | `data: true` |

### 登录
| 用途 | 方法 | 路径 | 入参 | 响应要点 |
|---|---|---|---|---|
| 小程序登录换 token | POST | `/opsli-boot/api/v1/applet/org/login/appletLogin` | code(wx.login 临时码), appId | `data.token`(JWT), encryptedUserId, userId |

## 2. 本次未抓到（需补抓或反编译小程序包）

- **正式确认下单 / 扣天数**：`chooseSeatNow` 之后的创建订单接口未触发（用户未真下单）。
- **换座 changeSeat、延长 extend、签到 checkin、退座 leave、取消预约 cancel**：写动作均未触发（账号上还有另一笔进行中订单，未点这些操作）。
- **实际开门指令**：需确认 `judgment_condition` 是否即完成开门，还是另有 openDoor 执行接口。
- 储物柜 v2 接口（cabinets/boxes/orders）本项目不做。

### 第二批 HAR 样本新增确认
- 订单列表 `querySeatOrderList`、人脸两步（上传 OSS → `user-face/create`）、取消规则、周取消次数、空间价格表已抓到，待后端适配。
- `study-pr-rooms/{storeId}` 实测返回 `false`（无包间），可忽略。

## 3. 前端 action → 上游映射（后端路由表依据）

| 前端 `/api/<action>` | 上游 | 状态 |
|---|---|---|
| stores | available-stores（兜底 getStoreBrief） | 已对接 |
| store | getStoreDetail | 已对接 |
| seats / live | live_situation/query | 已对接 |
| occupancy | querySeatSpareTime | 已对接 |
| order | queryOrderDetails | 已对接 |
| cards | user_cards | 已对接 |
| door | openDoor/judgment_condition | 已对接 |
| light | openLight | 已对接 |
| chooseSeat | chooseSeatNow | 已对接 |
| orders | querySeatOrderList | 已抓到，待后端适配 |
| agenda | 待补抓 | 占位 501 |
| book / settle | 待补抓 | 占位 501 |
| changeSeat / extend / checkin / leave / cancel | 待补抓 | 占位 501 |
| face | upload/file → user-face/create | 已抓到，待后端适配 |
| token | appletLogin（需 wx code） | 说明：托管凭证，不能服务端自换 |

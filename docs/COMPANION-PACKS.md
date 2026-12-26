# 露弥 / Lume desktop companion (experimental, 0.4.3.00 Beta)

在主窗口的 **外观** 设置启用露弥，默认关闭。露弥是同一个 Agent 的桌面视图，不会创建第二个进程、账户或模型请求。拖动改变位置，双击回到现有对话，右键可置顶／取消置顶、锁定／解除锁定、重置位置和隐藏。隐藏暂停动画和状态轮询；重新启用使用原窗口。完整退出和更新会关闭该窗口。

文件拖入只暂存到当前主对话草稿，请在主窗口查看附件和接收方后主动发送；不会自动发送。忙碌、对话／工作区／模型切换或弹窗阻止接收时需重新拖放。支持现有文件解析类别、最多 5 个文件（普通文件 5 MiB，PDF、DOCX、XLSX 16 MiB，整批 20 MiB）。不支持拖入视频。

初始形象使用官方标志，正式角色立绘尚未随包发布。右键更换本地图片，或指定待机、思考、接收文件、执行、完成、错误六种状态形象。PNG、JPEG、WebP 静态图像（5 MiB、最多 1600 万像素）会转换为保留透明度、去元数据、哈希标识的本地 PNG。右键可导入／导出仅包含图像的 `.lumecompanion` 包；导入需明确确认，校验失败不替换原形象，导出不会覆盖已有文件。形象及显示设置仅保存在当前用户本地配置，安装包不包含私人图像。

Enable Lume in Appearance settings. Lume is off by default and shares the existing Agent. Drag to move, double-click to reopen the main chat; the context menu offers topmost, position lock/reset, hide and local images. A drop stages attachments only. Review the draft and explicitly send through the existing model/permission flow. Hidden windows do not run companion animations or status polling. Private images or packs are never bundled in the public release.


## Local interaction development (.01)

单击轻点反馈；双击在 320 ms 静默窗口后打开已有主对话一次。三次及以上连续点击只给出连击反馈，避免抢先打开对话。按住约 420 ms 拾起；移动时随方向倾斜，释放后平滑归位。锁定位置不禁止轻点或打开对话；隐藏、失焦或取消手势会停止未完成的交互。系统减少动效设置下，以静态反馈代替移动动画。任务阶段文字和颜色保持真实状态，不触发模型请求。

右键「动作形象（本机）」可单独导入轻点、拾起、拖动、放下、连击五个透明静态图像；未配置动作使用当前任务图像或默认官方标志及 CSS 动作。导入与任务图相同的图像验证限制。动作图仅保留本机，旧六任务态 .lumecompanion v1 格式、导入、导出均保持兼容，不会携带动作图，也不会覆盖本地动作配置。

Tap once for local feedback, twice to reopen the existing chat after a 320 ms quiet interval; three or more consecutive taps show feedback without opening the chat. Hold 420 ms to pick up, lean while moving, settle on release. Position lock still allows taps; hidden or blurred windows cancel pending gestures. Reduced motion substitutes static feedback. Task state remains accurate, and no additional model request is sent. Optional five interaction images are local-only and deliberately excluded from legacy v1 six-state image packs.


### 正式 Q 版素材接入门禁 / Official Q-character art acceptance gate

- 7 头身角色设定及三视图是设计母本；桌面形象使用 2.5–3 头身的同一角色。当前公版仅官方标志占位，不将设计母本图或私有设定图当作软件素材。
- 首轮验收提交独立、透明背景的 PNG（推荐），角色轮廓干净、鼻眼与羽饰可辨识、无白底/图框/水印，站姿及五动作图尽量共享同一画布、重心与脚底锚点。支持静态 PNG/JPEG/WebP 5 MiB 以内、最多 1600 万像素；本机清理元数据并缩放到最多 384×384。预览时以实际 210×240 桌面窗的可读性为准，不靠放大设定图判断。
- 最小可用素材是一个默认透明 Q 版；六任务态与五动作态可以逐项导入，不齐时使用当前任务图或默认头像、CSS 姿态反馈。只调整手势的姿态和本地图片，任务文字/状态仍来自真实 Agent。旧六态包 v1 不携带动作图，且导入不改本机动作映射。禁止为动作调用模型或上传本地图。
- 正式公版发布前须获得用户明确授权、确认素材归属与公开许可，逐张检查 alpha、画布边缘、尺寸、色彩、无第三方水印，并验证轻点/长按/左右倾斜/释放/连击、任务态与动作态切换、隐退/重新启用、减少动效、100%/150% DPI 显示及旧主题包兼容。真实正式素材未提供或许可未确认时仍保留官方标志占位，不替换为私图。

The full-height 7-head reference is a design source, not a runtime asset. The Q desktop avatar should be independently exported as consistently framed transparent art. All public art requires explicit authorisation and licence/provenance checks plus actual display, alpha, gesture, reduced-motion, DPI and compatibility QA. The current public default remains the official mark until these gates are satisfied; private art is not read, generated or published by this implementation.

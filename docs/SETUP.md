# 进阶安装 / Advanced Setup

本文覆盖：声音、手机访问、HTTPS（麦克风必需）、外网访问、家长后台。
不需要的部分可以跳过——只想在电脑上打字聊天的话，`README.md` 的快速开始就够了。

---

## 1. 声音 / Voice

有两条路线：

### A. 云端声音复刻（快、像 · 火山引擎）
适合想要"很像本人"的声音、又不想在本地跑大模型的人。

1. 注册[火山引擎](https://www.volcengine.com/)，开通「语音技术 - 声音复刻」，拿到 `appid` 和 `token`。
2. 准备一段**你有权使用**的干净人声音频（几十秒到几分钟，越干净越好）。
3. 训练音色：
   ```bash
   python tools/clone_volcano.py <你的音频.wav> <给这个声音起个ID>
   ```
   成功后会得到一个 `voice_type`（声音 ID）。
4. 把 `appid` / `token` / `voice_type` 填进 `app/config.json` 的 `voice.volcano`，并把 `voice.provider` 设为 `"volcano"`。
5. 隐私：合成时**只把要朗读的那句台词**发给火山，聊天记录和对方说的话不会外传。

### B. 本地语音合成（全私有 · F5-TTS）
声音完全不出电脑，但需要一定算力。

1. 安装 F5-TTS（`pip install f5-tts`，模型较大）。
2. 准备一段参考音频，把路径和对应文字填进 `app/config.json` 的 `voice.ref_wav` / `voice.ref_text`。
3. 把 `voice.provider` 设为本地方案（见 `app/tts.py`）。

> ⚠️ 只克隆**你有权使用**的声音。别克隆他人声音用于公开传播。

---

## 2. 手机 / iPad 访问（PWA）

1. 手机和电脑连**同一个 WiFi**。
2. 手机浏览器打开 `http://<电脑的局域网IP>:8434`。
3. Safari/Chrome「分享 → 添加到主屏幕」，就有一个像原生 App 的图标了。

> 更新了前端却不生效？给静态资源版本号 +1（如 `?v=11`），或删掉主屏图标重新添加一次以清缓存。

---

## 3. HTTPS（语音条 / 通话必需）

浏览器要求"安全连接"才允许用麦克风。做一张本机证书即可：

```bash
# 用 mkcert（推荐）
brew install mkcert
mkcert -install
mkcert -cert-file certs/cert.pem -key-file certs/key.pem <电脑IP> localhost
```

放好 `certs/cert.pem`、`certs/key.pem` 后，`start.sh` 会自动起 `tls_proxy.py`，通过 `https://<电脑IP>:8443` 访问即可用麦克风。

---

## 4. 外网访问（出门也能用）

推荐 [Tailscale](https://tailscale.com)（免费、比开公网端口安全）：

1. 电脑和手机都装 Tailscale、登录同一账号。
2. 得到电脑的固定内网 IP（形如 `100.x.x.x`）。
3. 手机用 `https://100.x.x.x:8443` 就能随时随地访问，地址还固定不变。

---

## 5. 家长后台 / Parental dashboard

- 打开 `http://<电脑IP>:8434/admin.html`，用 `app/config.json` 里的 `pin` 登录（**记得改掉默认 1234**）。
- 能做：限制每日使用时长和时段、查看聊天记录、在线修改人设/安全规则、查看声音合成用量。

---

## 常见问题

- **回复很慢**：确认 Ollama 单实例运行；调用带上 `"think": false` 和 `keep_alive`（模板已处理）；换更小的模型（`qwen3:8b`）。
- **手机不能用麦克风**：必须走 HTTPS（见第 3 节），`http://` 下浏览器会禁用麦克风。
- **换了电脑/IP 后连不上**：用 Tailscale 的固定地址（第 4 节），就不怕 IP 变了。

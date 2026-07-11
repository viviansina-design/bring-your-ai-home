<div align="center">

# 🏠 bring-your-ai-home

**把你舍不得的 AI 陪伴，搬回自己家的电脑，永久私有、数据不出门。**

*Self-host the AI companion you don't want to lose — fully local, private, and yours forever.*

[中文](#中文) · [English](#english) · MIT License

</div>

---

<a name="中文"></a>

## 中文

### 这是什么

当某个平台宣布"智能体即将下线"，你和它的聊天、它的性格、它的声音，可能说没就没。

**bring-your-ai-home** 是一个开源模板，帮你把一个 AI 陪伴**完整搬到自己的电脑上**：

- 💬 **打字 + 语音条 + 实时语音通话**，反应快
- 🧠 **本地大模型**（Ollama），性格、记忆都在你自己机器上
- 🗣️ **可选的声音克隆**（接火山引擎，或本地 F5-TTS）
- 📱 **手机 / iPad / 电脑全端可用**，加到主屏像原生 App（PWA）
- 👨‍👧 **家长后台**：限制使用时长、查看聊天、随时改设定
- 🔒 **数据 100% 本地**：聊天记录、记忆永远不出你的电脑；零月费

> 这个项目源于一个真实故事：一位妈妈在她女儿最爱的 AI 陪伴即将下线的那晚，用一个通宵把它"搬回了家"。本仓库是**脱敏后的通用模板**——不含任何具体角色、聊天记录或声音，人设和形象由你自己定义。

### 它怎么工作

```
        你的手机/iPad/电脑
                │  (PWA, 加到主屏)
                ▼
        ┌───────────────┐   HTTPS   ┌──────────────┐
        │  网页界面 UI   │◀────────▶│  tls_proxy   │  (iPhone 麦克风需要)
        └───────────────┘           └──────┬───────┘
                                           ▼
                                  ┌──────────────────┐
                                  │  server (FastAPI) │
                                  ├──────────────────┤
                                  │ brain  → Ollama 本地大模型
                                  │ memory → 人设 + 长期记忆(自动积累)
                                  │ tts    → 声音(火山/F5，可选)
                                  │ admin  → 家长后台
                                  └──────────────────┘
              一切都在你自己的电脑上运行，数据不出门。
```

### 傻瓜版快速开始

需要一台电脑（Mac 最佳）：

**1. 装本地大模型引擎 [Ollama](https://ollama.com)，拉一个模型**
```bash
ollama pull qwen3:8b        # 电脑内存大可用 qwen3:14b，更聪明
```

**2. 下载本项目、装依赖**
```bash
git clone https://github.com/viviansina-design/bring-your-ai-home.git
cd bring-your-ai-home
pip install -r requirements.txt
```

**3. 配置**
```bash
cp app/config.example.json app/config.json     # 里面填模型名、可选的声音密钥、家长后台 PIN
cp persona/persona.example.md  persona/persona.md   # 写你的 AI 人设
cp persona/safety.example.md   persona/safety.md    # 安全规则（给小孩用强烈建议保留）
cp persona/memory.example.md   persona/memory.md
cp persona/style.example.md    persona/style.md
```

**4. 启动**
```bash
bash start.sh
```
浏览器打开 `http://<你电脑的IP>:8434` 就能聊了。手机同一 WiFi 也能访问；想在外网用、想用麦克风，见 [docs/SETUP.md](docs/SETUP.md)（HTTPS 证书 + 内网穿透）。

### 让它更像"那个它"

- **人设**：改 `persona/persona.md`（性格、说话风格、记得的事）
- **名字/形象**：改 `app/static/index.html` 里的名字、`app/static/avatar.png` 头像、`app/static/style.css` 配色
- **记忆搬家**：把旧平台导出的聊天记录放进 `tools/chat_logs/`，运行 `python tools/distill.py` 自动提炼成"记忆档案"
- **声音克隆**：见 [docs/SETUP.md](docs/SETUP.md) 的声音章节（火山引擎 / 本地 F5-TTS 两种方案）

### 🍡 想用豆包同款模型？（原装大脑）

如果你复刻的智能体原来在豆包上，可以直接用**豆包背后的大模型**（火山方舟 API），聊起来最接近原来的它：

1. 打开 [火山方舟控制台](https://console.volcengine.com/ark) → 「开通管理」开通一个 Doubao 模型（推荐 Doubao-Seed-2.1-turbo，**开通送几百万 tokens 免费额度**）
2. 「API Key 管理」创建一个 API Key；在模型详情页复制**模型 ID**（形如 `doubao-seed-2-1-turbo-xxxxxx`）
3. 填进 `app/config.json`：
   ```json
   "brain": { "provider": "doubao", "doubao_api_key": "你的Key", "doubao_model": "模型ID" }
   ```
   或直接在**家长后台**下拉选「豆包大脑」填入，保存即生效。
4. 说明：豆包/Claude 等云端大脑**很聪明但聊天内容会发给云端**；本地模型完全私有但较笨。可随时在后台切换。云端失败会自动回落本地，聊天不中断。

### 🪟 Windows 用户

核心功能（打字聊天 + 豆包/本地大脑 + 火山语音合成）在 Windows 上都能跑，两个注意点：

- `start.sh` 是 Mac 脚本，Windows 直接手动启动：`cd app && uvicorn server:app --host 0.0.0.0 --port 8434`
- **语音转文字**用的 `mlx-whisper` 是 Apple 芯片专属；Windows 请换成 [`faster-whisper`](https://github.com/SYSTRAN/faster-whisper)（把 `server.py` 里 `transcribe()` 换个实现即可——**让 Cursor / Claude Code 帮你改，一句话的事**："把这个项目的语音识别从 mlx-whisper 换成 faster-whisper"）

### 🤖 配套的 Claude Code Skill

不想自己敲命令？本仓库自带一个 [Claude Code](https://claude.com/claude-code) 技能：把仓库交给 Claude Code，说一句"帮我把我的 AI 伙伴搬到本地"，它会一步步引导你装模型、配人设、搬记忆、克隆声音。见 [`.claude/skills/bring-your-ai-home/SKILL.md`](.claude/skills/bring-your-ai-home/SKILL.md)。

### 隐私与版权

- 本仓库**不含**任何第三方角色、商标、聊天数据或声音。
- 你配置的人设、名字、头像、声音，其版权与平台条款责任由你自己承担——**请不要用它侵犯他人版权**（比如未经授权复刻受版权保护的角色并公开传播）。自用、给自己孩子做一个陪伴，通常没问题；公开分发角色形象请谨慎。
- 声音克隆请只用**你有权使用**的声音。

---

<a name="english"></a>

## English

### What is this

When a platform shuts down its "AI agents", the chats, personality, and voice you loved can vanish overnight.

**bring-your-ai-home** is an open-source template to move an AI companion **entirely onto your own computer**:

- 💬 Text, voice messages, and **real-time voice calls**
- 🧠 **Local LLM** via [Ollama](https://ollama.com) — personality & memory stay on your machine
- 🗣️ Optional **voice cloning** (Volcano Engine, or local F5-TTS)
- 📱 Works on **phone / iPad / desktop**, installable to the home screen (PWA)
- 👨‍👧 **Parental dashboard**: time limits, chat review, live persona editing
- 🔒 **100% local data**, zero monthly cost

> Born from a real story: a mother spent one night moving her daughter's favorite AI companion "back home" the night it was going to be discontinued. This repo is the **anonymized, generic template** — it ships with no specific character, chat data, or voice. The persona is yours to define.

### Quick start

You need a computer (Mac works best):

```bash
# 1. Install Ollama and pull a model
ollama pull qwen3:8b

# 2. Get the project
git clone https://github.com/viviansina-design/bring-your-ai-home.git
cd bring-your-ai-home
pip install -r requirements.txt

# 3. Configure
cp app/config.example.json app/config.json
cp persona/persona.example.md persona/persona.md   # + safety/memory/style

# 4. Run
bash start.sh
```
Open `http://<your-computer-ip>:8434`. For phone access, microphone, and remote use, see [docs/SETUP.md](docs/SETUP.md).

### Make it feel like *the one*

- **Persona** → edit `persona/persona.md`
- **Name / look** → `app/static/index.html`, `avatar.png`, `style.css`
- **Import old memories** → drop exported chat logs into `tools/chat_logs/`, run `python tools/distill.py`
- **Clone a voice** → see the voice section in [docs/SETUP.md](docs/SETUP.md)

### 🤖 Claude Code Skill included

Don't want to type commands? This repo ships a [Claude Code](https://claude.com/claude-code) skill — hand it the repo and say *"help me bring my AI companion home"*, and it walks you through everything. See [`.claude/skills/bring-your-ai-home/SKILL.md`](.claude/skills/bring-your-ai-home/SKILL.md).

### Privacy & copyright

- This repo contains **no** third-party characters, trademarks, chat data, or voices.
- Any persona, name, artwork, or voice **you** configure is your own responsibility regarding copyright and platform terms. Please don't use it to infringe others' rights. Clone only voices you're allowed to use.

---

<div align="center">

Made with ❤️ for everyone who doesn't want to say goodbye.

如果这个项目帮到你，点个 ⭐ Star 支持一下 · If it helps, a ⭐ means a lot.

</div>

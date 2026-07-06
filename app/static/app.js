const chat = document.getElementById('chat');
const player = document.getElementById('player');
const textInput = document.getElementById('textInput');
const sendBtn = document.getElementById('sendBtn');
const modeBtn = document.getElementById('modeBtn');
const holdBtn = document.getElementById('holdBtn');
const callBtn = document.getElementById('callBtn');
const callOverlay = document.getElementById('callOverlay');
const callHold = document.getElementById('callHold');
const callEnd = document.getElementById('callEnd');
const callState = document.getElementById('callState');
const callText = document.getElementById('callText');
const callAvatar = document.getElementById('callAvatar');

let voiceMode = false;
let currentVoiceBubble = null;

// ---------- 气泡渲染 ----------
function fmtRonText(t) {
  return t.replace(/（[^）]*）/g, m => `<span class="act">${m}</span>`);
}

function addBubble(role, { text, audio, transcript, thinking }) {
  const div = document.createElement('div');
  div.className = `msg ${role}` + (thinking ? ' thinking' : '');
  const mini = role === 'ron'
    ? `<div class="mini">🦁<img src="/avatar.png" alt="" onerror="this.remove()"></div>`
    : `<div class="mini">🌹</div>`;
  let inner;
  if (audio) {
    inner = `<div class="bubble"><div class="voice-bubble" data-audio="${audio}"><span class="play">▶️</span><span class="bars">${'<i></i>'.repeat(7)}</span></div>${text ? `<div class="transcript">${role === 'ron' ? fmtRonText(text) : escapeHtml(text)}</div>` : ''}</div>`;
  } else {
    inner = `<div class="bubble">${role === 'ron' ? fmtRonText(text) : escapeHtml(text)}</div>`;
  }
  div.innerHTML = role === 'user' ? inner + mini : mini + inner;
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  const vb = div.querySelector('.voice-bubble');
  if (vb) vb.addEventListener('click', () => playVoice(vb));
  return div;
}

function escapeHtml(s) {
  const d = document.createElement('div'); d.textContent = s; return d.innerHTML;
}

function playVoice(vb) {
  if (currentVoiceBubble) currentVoiceBubble.classList.remove('playing');
  currentVoiceBubble = vb;
  vb.classList.add('playing');
  player.src = vb.dataset.audio;
  player.play().catch(() => {});
}
player.addEventListener('ended', () => {
  if (currentVoiceBubble) currentVoiceBubble.classList.remove('playing');
  callAvatar.classList.remove('speaking');
  if (inCall && !queuePlaying) callState.textContent = live.active ? '我在听，说吧' : '按住下面的按钮说话';
});

// 让AI 伙伴立刻闭嘴（打断）：停播放、清空待播队列、终止正在生成的流
function stopRonSpeaking() {
  try { player.pause(); player.currentTime = 0; } catch (e) {}
  if (typeof audioQueue !== 'undefined') audioQueue.length = 0;
  queuePlaying = false;
  if (currentVoiceBubble) currentVoiceBubble.classList.remove('playing');
  callAvatar.classList.remove('speaking');
  if (typeof live !== 'undefined' && live.abort) { try { live.abort.abort(); } catch (e) {} live.abort = null; }
}

// ---------- 历史记录 ----------
async function loadHistory() {
  const rows = await fetch('/api/history?limit=40').then(r => r.json()).catch(() => []);
  for (const m of rows) {
    addBubble(m.role === 'user' ? 'user' : 'ron',
      { text: m.content, audio: m.kind === 'voice' ? m.audio : null });
  }
  if (!rows.length) {
    addBubble('ron', { text: '（兴奋地挥挥手）嘿！我在这儿呢！今天想聊点什么？' });
  }
}

// ---------- 发文字 ----------
async function sendText() {
  const t = textInput.value.trim();
  if (!t) return;
  stopRonSpeaking();            // 打字发送时也打断AI 伙伴当前的语音
  textInput.value = '';
  addBubble('user', { text: t });
  const think = addBubble('ron', { text: '正在想…', thinking: true });
  try {
    const r = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: t, want_audio: false })
    }).then(r => r.json());
    think.remove();
    addBubble('ron', { text: r.text, audio: r.audio });
    if (r.audio) playLast();
  } catch (e) {
    think.querySelector('.bubble').textContent = '（挠挠头）猫头鹰好像迷路了，再试一次？';
    think.classList.remove('thinking');
  }
}
function playLast() {
  const vbs = chat.querySelectorAll('.voice-bubble');
  if (vbs.length) playVoice(vbs[vbs.length - 1]);
}
sendBtn.addEventListener('click', sendText);
textInput.addEventListener('keydown', e => { if (e.key === 'Enter') sendText(); });

// ---------- 录音 ----------
let mediaRecorder = null, chunks = [];

async function startRecording() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm'
    : MediaRecorder.isTypeSupported('audio/mp4') ? 'audio/mp4' : '';
  mediaRecorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  chunks = [];
  mediaRecorder.ondataavailable = e => chunks.push(e.data);
  mediaRecorder.start();
}

function stopRecording() {
  return new Promise(resolve => {
    if (!mediaRecorder || mediaRecorder.state === 'inactive') return resolve(null);
    mediaRecorder.onstop = () => {
      mediaRecorder.stream.getTracks().forEach(t => t.stop());
      const type = mediaRecorder.mimeType || 'audio/webm';
      resolve(new Blob(chunks, { type }));
    };
    mediaRecorder.stop();
  });
}

// ---------- 语音排队播放器（流式分句语音按顺序连播）----------
const audioQueue = [];
let queuePlaying = false;
function enqueueAudio(url) {
  audioQueue.push(url);
  if (!queuePlaying) playNextInQueue();
}
function playNextInQueue() {
  const url = audioQueue.shift();
  if (!url) {
    queuePlaying = false;
    callAvatar.classList.remove('speaking');
    if (inCall) callState.textContent = live.active ? '我在听，说吧' : '按住下面的按钮说话';
    return;
  }
  queuePlaying = true;
  callAvatar.classList.add('speaking');
  player.src = url;
  player.onended = playNextInQueue;
  player.play().catch(() => { queuePlaying = false; });
}

async function sendVoiceBlob(blob, { inCallMode }) {
  if (!blob || blob.size < 1200) return; // 太短，当误触
  const fd = new FormData();
  const ext = blob.type.includes('mp4') ? 'm4a' : 'webm';
  fd.append('file', blob, `msg.${ext}`);
  // 优先流式（边想边说）；失败回落旧接口
  try {
    await sendVoiceStreaming(fd, blob, inCallMode);
    return;
  } catch (e) { /* 回落 */ }
  const think = inCallMode ? null : addBubble('ron', { text: '正在听…', thinking: true });
  if (inCallMode) callState.textContent = '正在听…';
  try {
    // 第一步：快速拿到文字回复
    const r = await fetch('/api/voice?defer=1', { method: 'POST', body: fd }).then(r => r.json());
    if (think) think.remove();
    if (r.transcript) {
      if (!inCallMode) {
        const url = URL.createObjectURL(blob);
        addBubble('user', { text: r.transcript, audio: url });
      }
    }
    let ronDiv = null;
    if (inCallMode) {
      callText.innerHTML = fmtRonText(r.text);
      callState.textContent = '🪶 正在录语音…';
    } else {
      ronDiv = addBubble('ron', { text: r.text });
      const note = document.createElement('div');
      note.className = 'transcript';
      note.textContent = '🪶 正在录语音…';
      ronDiv.querySelector('.bubble').appendChild(note);
    }
    if (r.blocked || !r.id) return;
    // 第二步：后台生成语音，好了自动播放
    const t = await fetch('/api/tts_msg', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: r.id })
    }).then(r => r.ok ? r.json() : null).catch(() => null);
    if (!t || !t.audio) {
      if (ronDiv) ronDiv.querySelector('.transcript')?.remove();
      if (inCallMode) callState.textContent = '按住下面的按钮说话';
      return;
    }
    if (inCallMode) {
      callAvatar.classList.add('speaking');
      callState.textContent = '正在说话…';
      player.src = t.audio; player.play().catch(() => {});
    } else {
      ronDiv.remove();
      addBubble('ron', { text: r.text, audio: t.audio });
      playLast();
    }
  } catch (e) {
    if (think) { think.querySelector('.bubble').textContent = '（挠挠头）猫头鹰好像迷路了，再试一次？'; think.classList.remove('thinking'); }
    if (inCallMode) callState.textContent = '出了点小问题，再试一次';
  }
}

async function sendVoiceStreaming(fd, blob, inCallMode) {
  const think = inCallMode ? null : addBubble('ron', { text: '正在听…', thinking: true });
  if (inCallMode) callState.textContent = '正在听…';
  const resp = await fetch('/api/voice_stream', { method: 'POST', body: fd });
  if (!resp.ok || !resp.body) throw new Error('stream unavailable');
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let lineBuf = '', ronDiv = null, ronText = '';
  audioQueue.length = 0;

  const handle = (ev) => {
    if (ev.type === 'transcript') {
      if (!inCallMode) {
        const url = URL.createObjectURL(blob);
        addBubble('user', { text: ev.text, audio: url });
      }
      if (inCallMode) callState.textContent = '正在想…';
    } else if (ev.type === 'delta' || ev.type === 'text') {
      ronText += (ev.text || '');
      if (inCallMode) {
        callText.innerHTML = fmtRonText(ronText);
      } else {
        if (think) think.remove();
        if (!ronDiv) ronDiv = addBubble('ron', { text: '' });
        ronDiv.querySelector('.bubble').innerHTML = fmtRonText(ronText);
        chat.scrollTop = chat.scrollHeight;
      }
    } else if (ev.type === 'audio') {
      if (inCallMode) callState.textContent = '正在说话…';
      enqueueAudio(ev.url);
    } else if (ev.type === 'error') {
      if (inCallMode) callState.textContent = '出了点小问题，再试一次';
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    lineBuf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = lineBuf.indexOf('\n')) >= 0) {
      const line = lineBuf.slice(0, idx).trim();
      lineBuf = lineBuf.slice(idx + 1);
      if (line) { try { handle(JSON.parse(line)); } catch (e) {} }
    }
  }
  if (think && think.parentNode) think.remove();
}

function bindHold(btn, inCallMode) {
  let recording = false;
  const isIcon = !!btn.querySelector('svg');   // 图标按钮不覆盖内容，只切换样式
  const setLabel = t => { if (!isIcon) btn.textContent = t; };
  const start = async e => {
    e.preventDefault();
    if (recording) return;
    stopRonSpeaking();          // 按住说话就打断AI 伙伴（发消息模式的打断）
    recording = true;
    btn.classList.add('recording');
    setLabel('松开发送');
    if (inCallMode) callState.textContent = '我在听，说吧！';
    try { await startRecording(); } catch (err) {
      recording = false; btn.classList.remove('recording');
      setLabel(inCallMode ? '🎤 按住说话' : '按住说话');
      alert('麦克风打不开：' + err.message);
    }
  };
  const stop = async e => {
    e.preventDefault();
    if (!recording) return;
    recording = false;
    btn.classList.remove('recording');
    setLabel(inCallMode ? '🎤 按住说话' : '按住说话');
    const blob = await stopRecording();
    sendVoiceBlob(blob, { inCallMode });
  };
  btn.addEventListener('touchstart', start, { passive: false });
  btn.addEventListener('touchend', stop);
  btn.addEventListener('touchcancel', stop);
  btn.addEventListener('mousedown', start);
  btn.addEventListener('mouseup', stop);
  btn.addEventListener('mouseleave', e => { if (recording) stop(e); });
}
bindHold(holdBtn, false);   // 聊天页的语音条仍是按住说话；通话页已改为自动聆听

// ---------- 模式切换（线描图标，风格统一）----------
const IC_MIC = '<svg viewBox="0 0 24 24" class="ic"><rect x="9" y="3" width="6" height="12" rx="3" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M6 11 C6 15 8.5 17 12 17 C15.5 17 18 15 18 11" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M12 17 V21 M9 21 H15" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
const IC_KEYBOARD = '<svg viewBox="0 0 24 24" class="ic"><rect x="2.5" y="6.5" width="19" height="11" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M6 10h.01M9.5 10h.01M13 10h.01M16.5 10h.01M6 13h.01M9.5 13h.01M13 13h.01M16.5 13h.01M8 15.6h8" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>';
modeBtn.addEventListener('click', () => {
  voiceMode = !voiceMode;
  modeBtn.innerHTML = voiceMode ? IC_KEYBOARD : IC_MIC;
  textInput.classList.toggle('hidden', voiceMode);
  sendBtn.classList.toggle('hidden', voiceMode);
  holdBtn.classList.toggle('hidden', !voiceMode);
});

// ---------- 通话模式：真·实时对话（自动听/自动答/可打断） ----------
let inCall = false;
const live = {
  active: false, muted: false,
  stream: null, ctx: null, analyser: null, data: null,
  recorder: null, chunks: [],
  state: 'listen',      // listen | recording | processing
  speechFrames: 0, silenceFrames: 0,
  timer: null, abort: null,
};
const VAD = { threshold: 0.02, startFrames: 3, endFrames: 11, bargeFactor: 2.3, bargeFrames: 6, interval: 50 };  // 静默550ms判定说完；打断更灵敏

function rmsNow() {
  live.analyser.getByteTimeDomainData(live.data);
  let sum = 0;
  for (let i = 0; i < live.data.length; i++) {
    const v = (live.data[i] - 128) / 128;
    sum += v * v;
  }
  return Math.sqrt(sum / live.data.length);
}

async function startLiveCall() {
  live.stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
  });
  live.ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = live.ctx.createMediaStreamSource(live.stream);
  live.analyser = live.ctx.createAnalyser();
  live.analyser.fftSize = 1024;
  live.data = new Uint8Array(live.analyser.fftSize);
  src.connect(live.analyser);
  live.active = true;
  live.state = 'listen';
  live.timer = setInterval(vadTick, VAD.interval);
  callHold.classList.remove('muted');
  callState.textContent = '我在听，说吧';
}

function vadTick() {
  if (!live.active || live.muted || live.state === 'processing') return;
  const rms = rmsNow();
  const speaking = queuePlaying;                    // 正在说话
  const th = speaking ? VAD.threshold * VAD.bargeFactor : VAD.threshold;

  if (live.state === 'listen') {
    if (rms > th) {
      live.speechFrames++;
      const need = speaking ? VAD.bargeFrames : VAD.startFrames;
      if (live.speechFrames >= need) {
        if (speaking) bargeIn();
        beginUtterance();
      }
    } else {
      live.speechFrames = 0;
    }
  } else if (live.state === 'recording') {
    if (rms < VAD.threshold * 0.6) {
      live.silenceFrames++;
      if (live.silenceFrames >= VAD.endFrames) endUtterance();
    } else {
      live.silenceFrames = 0;
    }
  }
}

function bargeIn() {
  stopRonSpeaking();           // 通话中打断AI 伙伴：停播+清队列+终止生成
  callState.textContent = '我在听，说吧';
}

function beginUtterance() {
  live.state = 'recording';
  live.speechFrames = 0; live.silenceFrames = 0;
  live.chunks = [];
  const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm'
    : MediaRecorder.isTypeSupported('audio/mp4') ? 'audio/mp4' : '';
  live.recorder = new MediaRecorder(live.stream, mime ? { mimeType: mime } : undefined);
  live.recorder.ondataavailable = e => live.chunks.push(e.data);
  live.recorder.start();
  callState.textContent = '🎙 听到了，继续说…';
}

function endUtterance() {
  live.state = 'processing';
  callState.textContent = '正在想…';
  const rec = live.recorder;
  rec.onstop = async () => {
    const type = rec.mimeType || 'audio/webm';
    const blob = new Blob(live.chunks, { type });
    if (blob.size < 3000) { live.state = 'listen'; callState.textContent = '我在听，说吧'; return; }
    const fd = new FormData();
    fd.append('file', blob, type.includes('mp4') ? 'msg.m4a' : 'msg.webm');
    try {
      live.abort = new AbortController();
      await liveStream(fd, live.abort.signal);
    } catch (e) { /* 被打断或网络问题 */ }
    live.abort = null;
    if (live.active && live.state === 'processing') {
      live.state = 'listen';
      if (!queuePlaying) callState.textContent = '我在听，说吧';
    }
  };
  rec.stop();
}

async function liveStream(fd, signal) {
  const resp = await fetch('/api/voice_stream', { method: 'POST', body: fd, signal });
  if (!resp.ok || !resp.body) throw new Error('bad');
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let lineBuf = '', ronText = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    lineBuf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = lineBuf.indexOf('\n')) >= 0) {
      const line = lineBuf.slice(0, idx).trim();
      lineBuf = lineBuf.slice(idx + 1);
      if (!line) continue;
      let ev; try { ev = JSON.parse(line); } catch (e) { continue; }
      if (ev.type === 'delta' || ev.type === 'text') {
        ronText += (ev.text || '');
        callText.innerHTML = fmtRonText(ronText);
        // 允许边说边听：一旦AI 伙伴开始回答就回到聆听态（可打断）
        if (live.state === 'processing') live.state = 'listen';
      } else if (ev.type === 'audio') {
        callState.textContent = '正在说话…（开口可打断）';
        enqueueAudio(ev.url);
      } else if (ev.type === 'transcript') {
        callState.textContent = '正在想…';
      }
    }
  }
}

function stopLiveCall() {
  live.active = false;
  if (live.timer) clearInterval(live.timer);
  if (live.abort) { try { live.abort.abort(); } catch (e) {} }
  if (live.recorder && live.recorder.state !== 'inactive') { try { live.recorder.stop(); } catch (e) {} }
  if (live.stream) live.stream.getTracks().forEach(t => t.stop());
  if (live.ctx) { try { live.ctx.close(); } catch (e) {} }
  live.stream = live.ctx = live.analyser = live.recorder = null;
}

// ---------- 护眼息屏：通话满1分钟自动变黑，只留挂断 ----------
let dimTimer = null;
function scheduleDim(delay) {
  clearTimeout(dimTimer);
  dimTimer = setTimeout(() => { if (inCall) callOverlay.classList.add('dimmed'); }, delay);
}
function cancelDim() { clearTimeout(dimTimer); callOverlay.classList.remove('dimmed'); }
// 点黑屏（挂断键除外）短暂唤醒15秒，之后自动再变黑
callOverlay.addEventListener('click', (e) => {
  if (!callOverlay.classList.contains('dimmed')) return;
  if (e.target.closest('#callEnd')) return;
  callOverlay.classList.remove('dimmed');
  scheduleDim(15000);
});

callBtn.addEventListener('click', async () => {
  inCall = true;
  document.documentElement.classList.add('call-open'); document.body.classList.add('call-open');
  callOverlay.classList.remove('hidden');
  callOverlay.classList.remove('dimmed');
  callText.textContent = '';
  scheduleDim(60000);          // 1分钟后息屏护眼
  // 解锁音频（iOS需要在手势里先播一次）
  try { player.src = 'data:audio/mp3;base64,SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjU4Ljc2LjEwMAAAAAAAAAAAAAAA//tQAAAAAAAAAAAAAAAAAAAAAAAASW5mbwAAAA8AAAACAAABhgC7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7u7v/////////////////////////////////AAAAAExhdmM1OC4xMwAAAAAAAAAAAAAAACQCgAAAAAAAAAGGm0Z5vQAAAAAAAAAAAAAAAAAAAAD/+xDEAAPAAAGkAAAAIAAANIAAAARMQU1FMy4xMDBVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV'; player.play().catch(()=>{}); } catch (e) {}
  try {
    await startLiveCall();
  } catch (e) {
    // 麦克风或VAD不可用 → 回退按住说话
    callState.textContent = '按住麦克风按钮说话';
    if (!callBtn._holdBound) { bindHold(callHold, true); callBtn._holdBound = true; }
  }
});
callHold.addEventListener('click', () => {
  if (!live.active) return;
  live.muted = !live.muted;
  live.stream.getAudioTracks().forEach(t => t.enabled = !live.muted);
  callHold.classList.toggle('muted', live.muted);
  callState.textContent = live.muted ? '已静音 · 点麦克风恢复' : '我在听，说吧';
});
callEnd.addEventListener('click', () => {
  inCall = false;
  document.documentElement.classList.remove('call-open'); document.body.classList.remove('call-open');
  cancelDim();
  stopLiveCall();
  player.pause();
  audioQueue.length = 0;
  queuePlaying = false;
  callOverlay.classList.add('hidden');
  loadHistoryTail();
});
async function loadHistoryTail() {
  chat.innerHTML = '';
  await loadHistory();
}

// ---------- 启动 ----------
// 主动注销旧的 Service Worker 并清空缓存（治手机主屏幕App卡在旧版本）
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.getRegistrations().then(rs => rs.forEach(r => r.unregister())).catch(() => {});
}
if (window.caches) caches.keys().then(ks => ks.forEach(k => caches.delete(k))).catch(() => {});
loadHistory();
// 演示/截图用：#call 直接展示通话页（不启麦克风）
if (location.hash === '#call') {
  inCall = true;
  document.documentElement.classList.add('call-open'); document.body.classList.add('call-open');
  callOverlay.classList.remove('hidden');
  callState.textContent = '你可以开始说话…';
}

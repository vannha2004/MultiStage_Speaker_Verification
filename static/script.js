/* ═══════════════════════════════════════════════════════
   VoiceGuard Banking — Script Controller
   Handles: Recording, Auth Flow, Shield Animation,
            Waveform Canvas, Console Logging, Replay Attack
   ═══════════════════════════════════════════════════════ */

// ──────────────── STATE ────────────────
let mediaRecorder = null;
let audioChunks = [];
let isRecording = false;
let currentTier = 0;
let currentPhrase = '';
let waveformAnimId = null;
let analyserNode = null;
let audioContext = null;

// ──────────────── INIT ────────────────
document.addEventListener('DOMContentLoaded', () => {
    // Request mic access early
    navigator.mediaDevices.getUserMedia({ audio: true })
        .then(stream => {
            window.audioStream = stream;
            consoleLog('Microphone access granted.', 'success');
        })
        .catch(err => {
            consoleLog('Microphone access DENIED: ' + err.message, 'error');
        });

    // Bind navigation buttons
    document.getElementById('toggle-enroll-btn').addEventListener('click', openEnroll);
    document.getElementById('close-enroll').addEventListener('click', closeEnroll);
    document.getElementById('enroll-overlay').addEventListener('click', e => {
        if (e.target === e.currentTarget) closeEnroll();
    });

    document.getElementById('close-auth').addEventListener('click', closeAuth);
    document.getElementById('auth-overlay').addEventListener('click', e => {
        if (e.target === e.currentTarget) closeAuth();
    });

    // Console toggle
    document.getElementById('toggle-console-btn').addEventListener('click', () => {
        document.getElementById('console-panel').classList.toggle('hidden');
    });

    // Tier cards
    document.getElementById('tier1-card').addEventListener('click', () => startTierAuth(1));
    document.getElementById('tier2-card').addEventListener('click', () => startTierAuth(2));
    document.getElementById('tier3-card').addEventListener('click', () => startTierAuth(3));

    // Replay attack
    document.getElementById('replay-attack-btn').addEventListener('click', simulateReplayAttack);
    document.getElementById('breach-dismiss').addEventListener('click', () => {
        document.getElementById('breach-overlay').classList.remove('active');
    });

    // Success overlay auto-dismiss
    document.getElementById('success-overlay').addEventListener('click', () => {
        document.getElementById('success-overlay').classList.remove('active');
    });

    // Deposit
    const depositBtn = document.getElementById('deposit-btn');
    if (depositBtn) depositBtn.addEventListener('click', openDeposit);
    const closeDeposit = document.getElementById('close-deposit');
    if (closeDeposit) closeDeposit.addEventListener('click', () => document.getElementById('deposit-overlay').classList.remove('active'));
    const depositOverlay = document.getElementById('deposit-overlay');
    if (depositOverlay) depositOverlay.addEventListener('click', e => { if (e.target === e.currentTarget) depositOverlay.classList.remove('active'); });
    const depositConfirm = document.getElementById('deposit-confirm');
    if (depositConfirm) depositConfirm.addEventListener('click', handleDeposit);

    // Bio overlay auto-dismiss
    const bioOverlay = document.getElementById('bio-overlay');
    if (bioOverlay) bioOverlay.addEventListener('click', () => bioOverlay.classList.remove('active'));

    // ── Enrollment phrase suggestion ──
    const enrollRefresh = document.getElementById('enroll-phrase-refresh');
    if (enrollRefresh) enrollRefresh.addEventListener('click', refreshEnrollPhrase);

    // ── Auth phrase edit controls ──
    const phraseChangeBtn = document.getElementById('phrase-change-btn');
    if (phraseChangeBtn) phraseChangeBtn.addEventListener('click', changePhraseRandom);
    const phraseEditBtn = document.getElementById('phrase-edit-btn');
    if (phraseEditBtn) phraseEditBtn.addEventListener('click', openPhraseEditor);
    const phraseApplyBtn = document.getElementById('phrase-apply-btn');
    if (phraseApplyBtn) phraseApplyBtn.addEventListener('click', applyCustomPhrase);
    const phraseCancelBtn = document.getElementById('phrase-cancel-btn');
    if (phraseCancelBtn) phraseCancelBtn.addEventListener('click', closePhraseEditor);

    // Load balance from server
    fetchBalance();

    consoleLog('System initialized. VoiceGuard AI Engine active.', 'info');
    initWaveform();
});

// ──────────────── CONSOLE LOG ────────────────
function consoleLog(msg, type = 'info') {
    const box = document.getElementById('console-log');
    const now = new Date();
    const ts = now.toTimeString().slice(0, 8);
    const cls = type === 'success' ? 'log-success' : type === 'error' ? 'log-error' : type === 'warn' ? 'log-warn' : 'log-info';
    const line = document.createElement('div');
    line.className = 'log-line';
    line.innerHTML = `<span class="log-time">${ts}</span> <span class="${cls}">${msg}</span>`;
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
}

// ──────────────── WAVEFORM ────────────────
function initWaveform() {
    const canvas = document.getElementById('waveform-canvas');
    const ctx = canvas.getContext('2d');

    function resize() {
        canvas.width = canvas.clientWidth * 2;
        canvas.height = canvas.clientHeight * 2;
    }
    resize();
    window.addEventListener('resize', resize);

    // Idle animation
    function drawIdle() {
        const w = canvas.width, h = canvas.height;
        ctx.clearRect(0, 0, w, h);

        // Draw subtle idle wave
        const t = Date.now() / 1000;
        ctx.beginPath();
        ctx.strokeStyle = 'rgba(0, 212, 255, 0.15)';
        ctx.lineWidth = 2;
        for (let x = 0; x < w; x++) {
            const y = h / 2 + Math.sin(x / 40 + t * 2) * 4 + Math.sin(x / 20 + t * 3) * 2;
            if (x === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.stroke();

        // Center line
        ctx.beginPath();
        ctx.strokeStyle = 'rgba(0, 212, 255, 0.05)';
        ctx.lineWidth = 1;
        ctx.moveTo(0, h / 2);
        ctx.lineTo(w, h / 2);
        ctx.stroke();

        if (!isRecording) waveformAnimId = requestAnimationFrame(drawIdle);
    }
    drawIdle();
}

function startLiveWaveform() {
    if (!window.audioStream) return;

    if (!audioContext) {
        audioContext = new (window.AudioContext || window.webkitAudioContext)();
    }
    const source = audioContext.createMediaStreamSource(window.audioStream);
    analyserNode = audioContext.createAnalyser();
    analyserNode.fftSize = 256;
    source.connect(analyserNode);

    const canvas = document.getElementById('waveform-canvas');
    const ctx = canvas.getContext('2d');
    const bufferLength = analyserNode.frequencyBinCount;
    const dataArray = new Uint8Array(bufferLength);

    function draw() {
        if (!isRecording) {
            // Fade out and return to idle
            initWaveform();
            return;
        }
        waveformAnimId = requestAnimationFrame(draw);
        analyserNode.getByteFrequencyData(dataArray);

        const w = canvas.width, h = canvas.height;
        ctx.clearRect(0, 0, w, h);

        const barWidth = (w / bufferLength) * 2;
        let x = 0;
        for (let i = 0; i < bufferLength; i++) {
            const barHeight = (dataArray[i] / 255) * h * 0.8;
            const gradient = ctx.createLinearGradient(0, h / 2 - barHeight / 2, 0, h / 2 + barHeight / 2);
            gradient.addColorStop(0, 'rgba(0, 212, 255, 0.8)');
            gradient.addColorStop(0.5, 'rgba(59, 130, 246, 0.6)');
            gradient.addColorStop(1, 'rgba(139, 92, 246, 0.4)');
            ctx.fillStyle = gradient;

            const y = h / 2 - barHeight / 2;
            ctx.fillRect(x, y, barWidth - 1, barHeight);
            x += barWidth;
        }
    }
    draw();
}

// ──────────────── RECORDING UTILS ────────────────
function initRecord(btnSelector) {
    if (!window.audioStream) {
        alert('Chưa cấp quyền microphone!');
        return false;
    }
    mediaRecorder = new MediaRecorder(window.audioStream);
    audioChunks = [];
    isRecording = true;

    mediaRecorder.ondataavailable = e => {
        if (e.data.size > 0) audioChunks.push(e.data);
    };
    mediaRecorder.start();

    const btn = document.querySelector(btnSelector);
    if (btn) btn.classList.add('recording');

    if (waveformAnimId) cancelAnimationFrame(waveformAnimId);
    startLiveWaveform();

    return true;
}

function stopRecord(btnSelector, callback) {
    if (!isRecording || !mediaRecorder) return;
    mediaRecorder.onstop = () => {
        const blob = new Blob(audioChunks, { type: 'audio/webm' });
        callback(blob);
    };
    mediaRecorder.stop();
    isRecording = false;

    const btn = document.querySelector(btnSelector);
    if (btn) btn.classList.remove('recording');
}

// ──────────────── ENROLL ────────────────
const ENROLL_PHRASES = [
    'Xin chào, tôi muốn đăng ký tài khoản tại ngân hàng VoiceGuard',
    'Hôm nay trời đẹp quá, tôi muốn mở sổ tiết kiệm',
    'Tôi là khách hàng mới và muốn trải nghiệm dịch vụ',
    'Giọng nói của tôi là mật khẩu duy nhất để đăng nhập',
    'Công nghệ trí tuệ nhân tạo giúp bảo vệ tài khoản của tôi',
    'VoiceGuard mang đến trải nghiệm ngân hàng thế hệ mới',
    'Xác thực sinh trắc học giọng nói an toàn và tiện lợi',
];
let enrollPhraseIndex = 0;

function refreshEnrollPhrase() {
    enrollPhraseIndex = (enrollPhraseIndex + 1) % ENROLL_PHRASES.length;
    const el = document.getElementById('enroll-phrase-text');
    if (el) {
        el.style.opacity = '0';
        setTimeout(() => {
            el.textContent = ENROLL_PHRASES[enrollPhraseIndex];
            el.style.opacity = '1';
        }, 150);
    }
}

function openEnroll() {
    document.getElementById('enroll-overlay').classList.add('active');
}
function closeEnroll() {
    document.getElementById('enroll-overlay').classList.remove('active');
}

function startEnroll() {
    const username = document.getElementById('username').value.trim();
    if (!username) {
        alert('Vui lòng nhập tên người dùng trước!');
        return;
    }
    const ok = initRecord('#enroll-btn');
    if (ok) {
        const st = document.getElementById('enroll-status');
        st.className = 'enroll-status';
        st.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang ghi âm mẫu giọng nói...';
        consoleLog(`ENROLL: Recording voice sample for "${username}"...`, 'info');
    }
}

function stopEnroll() {
    if (!isRecording || !mediaRecorder) return;
    const username = document.getElementById('username').value.trim();
    if (!username) return;

    stopRecord('#enroll-btn', blob => {
        const st = document.getElementById('enroll-status');
        st.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang xử lý AI...';

        // Playback
        const url = URL.createObjectURL(blob);
        const playback = document.getElementById('enroll-audio-playback');
        if (playback) { playback.src = url; playback.style.display = 'block'; }

        const fd = new FormData();
        fd.append('audio', blob, 'enroll.wav');
        fd.append('username', username);

        fetch('/enroll', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(data => {
                if (data.status === 'success') {
                    st.className = 'enroll-status success';
                    st.innerHTML = '<i class="fas fa-circle-check"></i> ' + data.text;
                    consoleLog('ENROLL: ' + data.text, 'success');
                } else {
                    st.className = 'enroll-status error';
                    st.innerHTML = '<i class="fas fa-circle-xmark"></i> ' + data.text;
                    consoleLog('ENROLL FAIL: ' + data.text, 'error');
                }
            })
            .catch(err => {
                st.className = 'enroll-status error';
                st.innerHTML = '<i class="fas fa-circle-xmark"></i> Lỗi kết nối server';
                consoleLog('ENROLL ERROR: ' + err, 'error');
            });
    });
}

// ──────────────── TIER AUTH FLOW ────────────────
const TIER_CONFIG = {
    0: {
        icon: 'fa-plus-circle',
        iconClass: '',
        title: 'Nạp tiền',
        subtitle: 'Nạp tiền qua Email OTP',
        phrase: null,
        shieldsNeeded: 0,
        amount: null,
    },
    1: {
        icon: 'fa-eye',
        iconClass: '',
        title: 'Xem Số dư Tài khoản',
        subtitle: 'Xác thực Tầng 1: Chỉ cần xác minh giọng nói',
        phrase: null,
        shieldsNeeded: 1,
        amount: null,
    },
    2: {
        icon: 'fa-paper-plane',
        iconClass: 'amber',
        title: 'Chuyển tiền ₫5,000,000',
        subtitle: 'Xác thực Tầng 2: Giọng nói + Xác nhận nội dung',
        phrase: null,
        shieldsNeeded: 2,
        amount: '5,000,000',
    },
    3: {
        icon: 'fa-vault',
        iconClass: 'red',
        title: 'Chuyển tiền ₫500,000,000',
        subtitle: 'Xác thực Tầng 3: Toàn bộ hệ thống bảo mật',
        phrase: null,
        shieldsNeeded: 3,
        amount: '500,000,000',
    }
};

function startTierAuth(tier) {
    currentTier = tier;
    const cfg = TIER_CONFIG[tier];

    // Reset shields
    resetShields();

    // Set modal display
    const txIcon = document.getElementById('tx-icon');
    txIcon.className = 'tx-icon ' + cfg.iconClass;
    txIcon.innerHTML = `<i class="fas ${cfg.icon}"></i>`;
    document.getElementById('auth-title').textContent = cfg.title;
    document.getElementById('auth-subtitle').textContent = cfg.subtitle;

    // Result area
    document.getElementById('auth-result').className = 'auth-result';
    document.getElementById('auth-result').textContent = '';

    // Mark which shields are active vs skipped
    for (let s = 1; s <= 3; s++) {
        const el = document.getElementById('shield-' + s);
        if (s > cfg.shieldsNeeded) {
            el.className = 'shield-item skipped';
            document.getElementById('shield-' + s + '-status').textContent = 'Không cần';
        } else {
            el.className = 'shield-item';
            document.getElementById('shield-' + s + '-status').textContent = 'Chờ xử lý';
        }
    }

    // Phrase section
    const phraseSection = document.getElementById('phrase-section');
    const phraseNote = document.getElementById('phrase-note');
    const phraseDisplay = document.getElementById('phrase-display');

    if (tier === 1) {
        currentPhrase = 'Chào ngân hàng cho tôi xem số dư';
        updatePhraseDisplay(currentPhrase, false);
        phraseSection.classList.add('visible');
    } else if (tier === 2) {
        currentPhrase = 'Tôi muốn chuyển năm triệu cho nguyễn văn an';
        updatePhraseDisplay(currentPhrase, false);
        phraseSection.classList.add('visible');
    } else if (tier === 3) {
        // Fetch from server (has emphasis words)
        phraseSection.classList.add('visible');
        phraseDisplay.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang tạo mật lệnh...';
        phraseNote.textContent = '';

        fetch('/get_phrase')
            .then(r => r.json())
            .then(data => {
                currentPhrase = data.phrase;
                updatePhraseDisplay(currentPhrase, true);
            })
            .catch(() => {
                phraseDisplay.textContent = 'Lỗi tải mật lệnh!';
            });
    }

    consoleLog(`AUTH: Starting Tier ${tier} authentication...`, 'info');
    document.getElementById('auth-overlay').classList.add('active');
}

// ── Phrase display + edit helpers ──
function updatePhraseDisplay(phrase, showEmphasisNote) {
    const phraseDisplay = document.getElementById('phrase-display');
    const phraseNote = document.getElementById('phrase-note');
    currentPhrase = phrase;

    // Highlight uppercase words
    const html = phrase.split(' ').map(w => {
        const stripped = w.replace(/[^\wÀ-ỹ]/g, '');
        if (stripped && stripped === stripped.toUpperCase() && stripped.length > 1) {
            return `<span class="emphasis-word">${w}</span>`;
        }
        return w;
    }).join(' ');
    phraseDisplay.innerHTML = html;

    if (showEmphasisNote) {
        phraseNote.textContent = '⚠️ BẮT BUỘC đọc to hơn hẳn những từ được gạch chân!';
    } else {
        phraseNote.textContent = '';
    }

    // Close editor if open
    closePhraseEditor();
}

function changePhraseRandom() {
    const phraseDisplay = document.getElementById('phrase-display');
    phraseDisplay.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang tạo câu mới...';

    if (currentTier === 3) {
        fetch('/get_phrase')
            .then(r => r.json())
            .then(data => {
                currentPhrase = data.phrase;
                updatePhraseDisplay(currentPhrase, true);
            })
            .catch(() => phraseDisplay.textContent = 'Lỗi!');
    } else {
        const samplePhrases = {
            1: [
                'Chào ngân hàng cho tôi xem số dư',
                'Tôi muốn kiểm tra tài khoản của mình',
                'Vui lòng hiển thị số dư cho tôi',
                'Cho tôi xem lịch sử giao dịch gần đây',
            ],
            2: [
                'Tôi muốn chuyển năm triệu cho nguyễn văn an',
                'Chuyển hai triệu rưỡi vào tài khoản tiết kiệm',
                'Thanh toán ba triệu tiền điện nước tháng này',
                'Gửi một triệu cho bạn bè qua số điện thoại',
            ]
        };
        const options = samplePhrases[currentTier] || samplePhrases[1];
        const filtered = options.filter(p => p !== currentPhrase);
        const picked = filtered[Math.floor(Math.random() * filtered.length)] || options[0];
        setTimeout(() => updatePhraseDisplay(picked, false), 300);
    }
}

function openPhraseEditor() {
    const editArea = document.getElementById('phrase-edit-area');
    const input = document.getElementById('phrase-custom-input');
    if (editArea && input) {
        input.value = currentPhrase;
        editArea.style.display = 'block';
        input.focus();
    }
}

function closePhraseEditor() {
    const editArea = document.getElementById('phrase-edit-area');
    if (editArea) editArea.style.display = 'none';
}

function applyCustomPhrase() {
    const input = document.getElementById('phrase-custom-input');
    if (input && input.value.trim()) {
        const hasEmphasis = currentTier === 3;
        updatePhraseDisplay(input.value.trim(), hasEmphasis);
        consoleLog(`AUTH: Custom phrase applied: "${input.value.trim()}"`, 'info');
    }
}

function resetShields() {
    for (let s = 1; s <= 3; s++) {
        document.getElementById('shield-' + s).className = 'shield-item';
        document.getElementById('shield-' + s + '-status').textContent = 'Chờ xử lý';
    }
    document.querySelectorAll('.shield-connector').forEach(c => c.classList.remove('active'));
}

function closeAuth() {
    document.getElementById('auth-overlay').classList.remove('active');
    document.getElementById('phrase-section').classList.remove('visible');
    currentTier = 0;
}

// ──────────────── AUTH RECORDING ────────────────
function startAuth() {
    const ok = initRecord('#auth-btn');
    if (ok) {
        document.getElementById('auth-result').className = 'auth-result';
        document.getElementById('auth-result').textContent = 'Đang thu âm...';
        consoleLog('AUTH: Recording voice input...', 'info');
    }
}

function stopAuth() {
    if (!isRecording || !mediaRecorder) return;

    stopRecord('#auth-btn', blob => {
        document.getElementById('auth-result').textContent = 'Đang phân tích AI...';
        consoleLog('AUTH: Processing audio through AI pipeline...', 'info');

        const fd = new FormData();
        fd.append('audio', blob, 'auth.wav');
        fd.append('phrase', currentPhrase);

        // Start shield scanning animation
        const tier = currentTier;
        const shieldsNeeded = TIER_CONFIG[tier].shieldsNeeded;

        // Shield 1: scanning immediately
        setShieldState(1, 'scanning', 'Đang xác minh...');

        fetch('/authenticate', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(data => {
                processAuthResult(data, tier, shieldsNeeded);
            })
            .catch(err => {
                setShieldState(1, 'failed', 'Lỗi kết nối');
                document.getElementById('auth-result').className = 'auth-result error';
                document.getElementById('auth-result').textContent = 'Lỗi kết nối server!';
                consoleLog('AUTH ERROR: ' + err, 'error');
            });
    });
}

function processAuthResult(data, tier, shieldsNeeded) {
    // Update console scores
    const voiceScore = data.score !== undefined ? data.score : 0;
    const similarity = data.similarity !== undefined ? data.similarity : 0;
    const verifiedUser = data.user || '—';

    // Animate shields sequentially
    let delay = 0;

    // Shield 1: Voice
    setTimeout(() => {
        if (data.status === 'error' && data.text.includes('giọng')) {
            setShieldState(1, 'failed', `Từ chối (${(voiceScore * 100).toFixed(0)}%)`);
            updateScoreBar('voice', voiceScore * 100, true);
            consoleLog(`SHIELD 1: Voice REJECTED (Score: ${voiceScore.toFixed(2)})`, 'error');
            showAuthError(data.text);
        } else {
            setShieldState(1, 'passed', `Khớp (${(voiceScore * 100).toFixed(0)}%)`);
            updateScoreBar('voice', voiceScore * 100, false);
            consoleLog(`SHIELD 1: Voice PASSED (Score: ${voiceScore.toFixed(2)})`, 'success');
            activateConnector(0);
        }
    }, delay += 600);

    // If voice failed, stop
    if (data.status === 'error' && data.text.includes('giọng')) {
        markRemainingSkipped(2, shieldsNeeded);
        return;
    }

    // Shield 2: STT (if needed)
    if (shieldsNeeded >= 2) {
        setTimeout(() => {
            setShieldState(2, 'scanning', 'Đang kiểm tra...');
        }, delay += 300);

        setTimeout(() => {
            if (data.status === 'error' && data.text.includes('nội dung')) {
                setShieldState(2, 'failed', 'Không khớp');
                updateScoreBar('stt', similarity * 100, true);
                consoleLog(`SHIELD 2: STT REJECTED (Similarity: ${(similarity * 100).toFixed(0)}%)`, 'error');
                showAuthError(data.text);
            } else {
                setShieldState(2, 'passed', `Khớp (${(similarity * 100).toFixed(0)}%)`);
                updateScoreBar('stt', similarity * 100, false);
                consoleLog(`SHIELD 2: STT PASSED (Similarity: ${(similarity * 100).toFixed(0)}%)`, 'success');
                activateConnector(1);
            }
        }, delay += 600);

        if (data.status === 'error' && (data.text.includes('nội dung') || data.text.includes('STT'))) {
            markRemainingSkipped(3, shieldsNeeded);
            return;
        }
    }

    // Shield 3: Liveness (if needed)
    if (shieldsNeeded >= 3) {
        setTimeout(() => {
            setShieldState(3, 'scanning', 'Đang phân tích...');
        }, delay += 300);

        setTimeout(() => {
            if (data.status === 'error' && data.text.includes('nhấn mạnh')) {
                setShieldState(3, 'failed', 'Không phát hiện');
                updateScoreBar('live', 15, true);
                consoleLog('SHIELD 3: Liveness REJECTED (Emphasis not detected)', 'error');
                showAuthError(data.text);
            } else if (data.status === 'success') {
                setShieldState(3, 'passed', 'Phát hiện');
                updateScoreBar('live', 95, false);
                consoleLog('SHIELD 3: Liveness PASSED (Emphasis detected)', 'success');
            }
        }, delay += 600);
    }

    // Final result
    setTimeout(() => {
        if (data.status === 'success') {
            consoleLog('AUTH: ✅ All shields passed — Transaction AUTHORIZED', 'success');
            closeAuth();
            showBiometricCard(verifiedUser, tier);
        } else {
            // Catch unhandled errors that bypassed shields
            if (document.getElementById('auth-result').className !== 'auth-result error') {
                showAuthError(data.text || 'Lỗi không xác định từ máy chủ!');
                consoleLog('AUTH REJECTED: ' + (data.text || 'Unknown Error'), 'error');
            }
        }
    }, delay + 400);
}

function setShieldState(num, state, statusText) {
    const el = document.getElementById('shield-' + num);
    el.className = 'shield-item ' + state;
    document.getElementById('shield-' + num + '-status').textContent = statusText;
}

function activateConnector(index) {
    const connectors = document.querySelectorAll('.shield-connector');
    if (connectors[index]) connectors[index].classList.add('active');
}

function markRemainingSkipped(from, total) {
    for (let s = from; s <= total; s++) {
        setTimeout(() => {
            const el = document.getElementById('shield-' + s);
            if (!el.classList.contains('passed') && !el.classList.contains('failed')) {
                el.className = 'shield-item skipped';
                document.getElementById('shield-' + s + '-status').textContent = 'Bỏ qua';
            }
        }, (s - from) * 200);
    }
}

function showAuthError(text) {
    const r = document.getElementById('auth-result');
    r.className = 'auth-result error';
    r.textContent = text;
}

function updateScoreBar(type, pct, isFail) {
    pct = Math.max(0, Math.min(100, pct));
    const fill = document.getElementById('score-' + type);
    const val = document.getElementById('score-' + type + '-val');
    fill.style.width = pct + '%';
    if (isFail) fill.classList.add('fail');
    else fill.classList.remove('fail');
    val.textContent = pct.toFixed(0) + '%';
}

// ──────────────── USER AVATAR MAPPING ────────────────
const USER_AVATAR_MAP = {
    'duongvanloc': '/static/images/verified-done/duongvanloc.png',
    'hotrongdanh': '/static/images/verified-done/hotrongdanh.png',
    'kieubaloc': '/static/images/verified-done/kieubaloc.png',
    'letiencuong': '/static/images/verified-done/letiencuong.png',
    'nguyenhuycuong': '/static/images/verified-done/nguyenhuycuong.png',
    'tranvannha': '/static/images/verified-done/tranvannha.png',
    'vanthanhlan': '/static/images/verified-done/vanthanhlan.png',
};

function findUserAvatar(userName) {
    if (!userName) return null;
    const key = userName.toLowerCase().replace(/[\s_\-\.]/g, '');
    for (const [k, v] of Object.entries(USER_AVATAR_MAP)) {
        if (key.includes(k) || k.includes(key)) return v;
    }
    // Fuzzy: match partial
    const parts = key.split('');
    for (const [k, v] of Object.entries(USER_AVATAR_MAP)) {
        if (key.length > 3 && k.includes(key.slice(0, 5))) return v;
    }
    return null;
}

// ──────────────── BIOMETRIC ID CARD ────────────────
function showBiometricCard(userName, tier) {
    const bioOverlay = document.getElementById('bio-overlay');
    const bioName = document.getElementById('bio-name');
    const bioAvatar = document.getElementById('bio-avatar-area');
    if (bioName) bioName.textContent = userName;
    
    // Generate random but deterministic ID based on name length
    const idEl = document.getElementById('bio-id-num');
    if (idEl) {
        idEl.textContent = userName.length.toString().padStart(4, '0') + Math.floor(Math.random()*99);
    }

    // Set avatar image or fallback to icon
    if (bioAvatar) {
        const avatarUrl = findUserAvatar(userName);
        if (avatarUrl) {
            bioAvatar.innerHTML = `<img src="${avatarUrl}" alt="${userName}" class="bio-avatar-img" onerror="this.outerHTML='<div class=\\'bio-fallback\\'><i class=\\'fas fa-fingerprint\\'></i><div class=\\'bio-fallback-text\\'>BIOMETRIC SCANNED</div></div>'">`;
        } else {
            bioAvatar.innerHTML = `<div class="bio-fallback">
                <i class="fas fa-fingerprint"></i>
                <div class="bio-fallback-text">BIOMETRIC MATCH</div>
            </div>`;
        }
    }

    if (bioOverlay) bioOverlay.classList.add('active');

    // After bio card animation, show success
    setTimeout(() => {
        if (bioOverlay) bioOverlay.classList.remove('active');
        showSuccess(tier);
    }, 3500);
}

// ──────────────── SUCCESS OVERLAY ────────────────
function showSuccess(tier) {
    const cfg = TIER_CONFIG[tier];
    const overlay = document.getElementById('success-overlay');
    document.getElementById('success-title').textContent =
        tier === 1 ? 'Xác thực Thành công!' : 'Giao dịch Thành công!';

    let desc = '';
    if (tier === 1) {
        desc = 'Đã xác minh danh tính. Hiển thị số dư tài khoản.';
        revealBalance();
    } else {
        desc = `Đã chuyển thành công ₫${cfg.amount}`;
        // Deduct from server
        const rawAmount = parseInt(cfg.amount.replace(/,/g, ''));
        if (rawAmount > 0) {
            fetch('/api/deduct', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({amount: rawAmount, description: cfg.title})
            }).then(r => r.json()).then(d => {
                if (d.status === 'success') {
                    updateBalanceDisplay(d.formatted);
                    consoleLog(`BANK: Trừ ₫${cfg.amount} → Số dư mới: ${d.formatted}`, 'info');
                }
            });
        }
    }
    document.getElementById('success-desc').textContent = desc;
    overlay.classList.add('active');

    addHistoryItem(true, cfg.title, tier);

    setTimeout(() => {
        overlay.classList.remove('active');
    }, 3500);
}

function revealBalance() {
    const badge = document.getElementById('auth-status-badge');
    badge.className = 'balance-badge verified';
    badge.innerHTML = '<i class="fas fa-lock-open"></i> Đã xác thực';

    const hidden = document.querySelector('.amount-hidden');
    const value = document.querySelector('.amount-value');
    hidden.style.display = 'none';
    value.style.display = 'inline';
}

function updateBalanceDisplay(formatted) {
    const el = document.getElementById('balance-value');
    if (el) el.textContent = formatted;
}

function fetchBalance() {
    fetch('/api/balance').then(r => r.json()).then(d => {
        const el = document.getElementById('balance-value');
        if (el) el.textContent = d.formatted;
    }).catch(() => {});
}

// ──────────────── DEPOSIT ────────────────
function openDeposit() {
    const overlay = document.getElementById('deposit-overlay');
    if (overlay) overlay.classList.add('active');
}

function handleDeposit() {
    const amount = parseInt(document.getElementById('deposit-amount').value);
    const email = document.getElementById('deposit-email').value;
    const status = document.getElementById('deposit-status');
    const btn = document.getElementById('deposit-confirm');
    if (!amount || amount <= 0) { status.className = 'enroll-status error'; status.innerHTML = '<i class="fas fa-circle-xmark"></i> Số tiền không hợp lệ'; return; }
    if (!email) { status.className = 'enroll-status error'; status.innerHTML = '<i class="fas fa-circle-xmark"></i> Vui lòng nhập email'; return; }

    // Mock OTP flow
    btn.disabled = true;
    status.className = 'enroll-status'; status.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang gửi mã OTP đến ' + email + '...';
    consoleLog(`DEPOSIT: Sending OTP to ${email}...`, 'info');

    setTimeout(() => {
        status.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang xác thực mã OTP...';
    }, 1500);

    setTimeout(() => {
        status.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Đang xử lý giao dịch nạp tiền...';
    }, 3000);

    setTimeout(() => {
        // Call deposit API
        fetch('/api/deposit', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({amount: amount})
        }).then(r => r.json()).then(d => {
            if (d.status === 'success') {
                status.className = 'enroll-status success';
                status.innerHTML = `<i class="fas fa-circle-check"></i> Nạp thành công ${amount.toLocaleString('vi-VN')} VNĐ`;
                updateBalanceDisplay(d.formatted);
                consoleLog(`DEPOSIT: +${amount.toLocaleString('vi-VN')} VNĐ → Số dư mới: ${d.formatted}`, 'success');
                addHistoryItem(true, 'Nạp tiền qua Email OTP', 0);
            } else {
                status.className = 'enroll-status error';
                status.innerHTML = '<i class="fas fa-circle-xmark"></i> ' + d.text;
            }
            btn.disabled = false;
        }).catch(() => {
            status.className = 'enroll-status error';
            status.innerHTML = '<i class="fas fa-circle-xmark"></i> Lỗi kết nối server';
            btn.disabled = false;
        });
    }, 4500);
}

// ──────────────── HISTORY ────────────────
function addHistoryItem(success, title, tier) {
    const list = document.getElementById('history-list');
    // Remove empty state
    const empty = list.querySelector('.history-empty');
    if (empty) empty.remove();

    const now = new Date();
    const ts = now.toLocaleTimeString('vi-VN');
    const cfg = TIER_CONFIG[tier] || { amount: null };
    const tierLabel = tier > 0 ? ` (Tier ${tier})` : '';

    const item = document.createElement('div');
    item.className = 'history-item';
    item.innerHTML = `
        <div class="history-icon ${success ? 'success' : 'fail'}">
            <i class="fas ${success ? 'fa-check' : 'fa-xmark'}"></i>
        </div>
        <div class="history-info">
            <div class="h-title">${title}${tierLabel}</div>
            <div class="h-time">${ts}</div>
        </div>
        <div class="history-amount ${success ? 'success' : 'fail'}">
            ${cfg.amount ? '₫' + cfg.amount : '—'}
        </div>
    `;
    list.prepend(item);
}

// ──────────────── REPLAY ATTACK SIMULATION ────────────────
function simulateReplayAttack() {
    consoleLog('⚠️ PENETRATION TEST: Simulating Replay Attack on Tier 3...', 'warn');

    // Open auth modal for Tier 3
    currentTier = 3;
    const cfg = TIER_CONFIG[3];

    resetShields();

    document.getElementById('tx-icon').className = 'tx-icon red';
    document.getElementById('tx-icon').innerHTML = '<i class="fas fa-vault"></i>';
    document.getElementById('auth-title').textContent = '[ REPLAY ATTACK SIMULATION ]';
    document.getElementById('auth-subtitle').textContent = 'Mô phỏng cuộc tấn công bằng bản ghi âm cũ';
    document.getElementById('auth-result').className = 'auth-result';
    document.getElementById('auth-result').textContent = '';

    // Set all 3 shields to required
    for (let s = 1; s <= 3; s++) {
        document.getElementById('shield-' + s).className = 'shield-item';
        document.getElementById('shield-' + s + '-status').textContent = 'Chờ xử lý';
    }

    // Set a fake phrase
    const fakePhrase = 'Tôi xác nhận chuyển tiền vào lúc MƯỜI GIỜ';
    currentPhrase = fakePhrase;
    const phrases = document.getElementById('phrase-section');
    phrases.classList.add('visible');
    const pd = document.getElementById('phrase-display');
    pd.innerHTML = fakePhrase.split(' ').map(w => {
        const s = w.replace(/[^\wÀ-ỹ]/g, '');
        if (s && s === s.toUpperCase() && s.length > 1) return `<span class="emphasis-word">${w}</span>`;
        return w;
    }).join(' ');
    document.getElementById('phrase-note').textContent = '⚠️ BẮT BUỘC đọc to hơn hẳn những từ được gạch chân!';

    // Hide mic area during simulation
    document.querySelector('.auth-mic-area').style.display = 'none';

    document.getElementById('auth-overlay').classList.add('active');

    // Simulate sequential shield processing
    let delay = 800;

    // Shield 1: Voice — PASS
    setTimeout(() => {
        setShieldState(1, 'scanning', 'Đang xác minh...');
        consoleLog('ATTACK: Sending pre-recorded audio to Voice Engine...', 'warn');
    }, delay);

    setTimeout(() => {
        setShieldState(1, 'passed', 'Khớp (94%)');
        updateScoreBar('voice', 94, false);
        consoleLog('ATTACK SHIELD 1: Voice PASSED — recorded voice matches enrolled print', 'warn');
        activateConnector(0);
    }, delay += 1000);

    // Shield 2: STT — PASS
    setTimeout(() => {
        setShieldState(2, 'scanning', 'Đang kiểm tra...');
        consoleLog('ATTACK: Comparing STT transcript with expected phrase...', 'warn');
    }, delay += 500);

    setTimeout(() => {
        setShieldState(2, 'passed', 'Khớp (91%)');
        updateScoreBar('stt', 91, false);
        consoleLog('ATTACK SHIELD 2: STT PASSED — transcript matches expected phrase', 'warn');
        activateConnector(1);
    }, delay += 1000);

    // Shield 3: Liveness — FAIL
    setTimeout(() => {
        setShieldState(3, 'scanning', 'Đang phân tích...');
        consoleLog('ATTACK: Analyzing emphasis patterns for Liveness...', 'warn');
    }, delay += 500);

    setTimeout(() => {
        setShieldState(3, 'failed', 'KHÔNG PHÁT HIỆN');
        updateScoreBar('live', 12, true);
        consoleLog('🚨 ATTACK SHIELD 3: Liveness FAILED — No emphasis detected!', 'error');
        consoleLog('🚨 REPLAY ATTACK BLOCKED! Transaction DENIED.', 'error');

        // Show breach overlay
        setTimeout(() => {
            closeAuth();
            document.querySelector('.auth-mic-area').style.display = '';
            document.getElementById('breach-detail').textContent =
                'Liveness Score: 12% | Emphasis: NONE | Verdict: REPLAY DETECTED';
            document.getElementById('breach-overlay').classList.add('active');
            addHistoryItem(false, '⚠️ Replay Attack — BLOCKED', 3);
        }, 600);
    }, delay += 1200);
}
import os
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"
import shutil
import tempfile
import torchaudio
import random
import difflib
import string
import json
import traceback
from pydub import AudioSegment
from flask import Flask, render_template, request, jsonify, session

if not hasattr(torchaudio, 'list_audio_backends'):
    torchaudio.list_audio_backends = lambda: ['soundfile']
    if not hasattr(torchaudio, 'get_audio_backend'):
         torchaudio.get_audio_backend = lambda: 'soundfile'

def force_copy(src, dst, *args, **kwargs):
    try:
        if os.path.exists(dst):
            os.remove(dst)
        shutil.copy2(src, dst)
    except Exception as e:
        pass

if os.name == 'nt':
    print("⚠️ Windows Mode: Đang tắt Symlink để tránh lỗi Admin...")
    os.symlink = force_copy
    import pathlib
    def force_symlink_to(self, target, target_is_directory=False):
        try:
            if self.exists(): self.unlink()
            shutil.copy2(str(target), str(self))
        except Exception: pass
    pathlib.Path.symlink_to = force_symlink_to

# ── Engine modules ──
from source.speech_engine import stt_engine
from source.speaker_verification import SpeakerAuth
from source.emphasis import analyze_emphasis

# ── Gemini SDK ──
try:
    import google.generativeai as genai
    from dotenv import load_dotenv
    load_dotenv()
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    genai.configure(api_key=GEMINI_API_KEY)
    gemini_model = genai.GenerativeModel("gemini-2.5-flash")
    print("✅ Gemini 2.5 Flash Ready!")
except Exception as e:
    print(f"⚠️ Gemini không khả dụng: {e}")
    gemini_model = None

# ── Flask App ──
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "voiceguard-secret-2025")
print("🔄 Đang khởi tạo hệ thống...")

spk_auth = SpeakerAuth()
print("✅ Speaker Verification Ready!")

# ── Shared State (in-memory for demo) ──
bank_state = {
    "balance": 1_000_000_000,
    "transactions": [],
    "fraud_log": [],
}

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "voiceguard2025")

# ══════════════════════════════════════
#  UTILITY FUNCTIONS
# ══════════════════════════════════════
def save_temp_audio(file_storage):
    fd1, raw_path = tempfile.mkstemp(suffix='.webm')
    fd2, wav_path = tempfile.mkstemp(suffix='.wav')
    try:
        os.close(fd1); os.close(fd2)
        file_storage.save(raw_path)
        audio = AudioSegment.from_file(raw_path)
        audio = audio.set_frame_rate(16000).set_channels(1)
        audio.export(wav_path, format="wav")
        os.remove(raw_path)
        return wav_path
    except Exception as e:
        print("Lỗi chuyển đổi âm thanh:", e)
        if os.path.exists(raw_path): os.remove(raw_path)
        if os.path.exists(wav_path): os.remove(wav_path)
        raise e

def normalize_text(t):
    t = t.lower()
    t = t.translate(str.maketrans('', '', string.punctuation))
    return t.strip()

def format_vnd(amount):
    return f"{amount:,.0f}".replace(",", ".")

# ── Anti-replay phrases ──
PHRASES = [
    "Tôi xin xác thực DANH TÍNH",
    "Mở khóa HỆ THỐNG cho tôi vào",
    "Đây là giọng nói của tôi để kiểm TRA",
    "Trời hôm nay rất đẹp tôi muốn ĐĂNG NHẬP",
    "Công nghệ trí tuệ nhân tạo NHẬN DIỆN giọng nói"
]

# ══════════════════════════════════════
#  ROUTES — PAGES
# ══════════════════════════════════════
@app.route('/')
def landing():
    return render_template('landing.html')

@app.route('/dashboard')
def dashboard():
    return render_template('dashboard.html')

@app.route('/admin')
def admin_page():
    return render_template('admin.html')

@app.route('/chatbot')
def chatbot_page():
    return render_template('chatbot.html')

# ══════════════════════════════════════
#  API — BANK STATE
# ══════════════════════════════════════
@app.route('/api/balance', methods=['GET'])
def get_balance():
    return jsonify({
        "balance": bank_state["balance"],
        "formatted": format_vnd(bank_state["balance"])
    })

@app.route('/api/transactions', methods=['GET'])
def get_transactions():
    return jsonify(bank_state["transactions"][-50:])

@app.route('/api/deduct', methods=['POST'])
def deduct_balance():
    data = request.get_json()
    amount = data.get("amount", 0)
    desc = data.get("description", "Chuyển tiền")
    if amount <= 0 or amount > bank_state["balance"]:
        return jsonify({"status": "error", "text": "Số tiền không hợp lệ"})
    bank_state["balance"] -= amount
    tx = {
        "type": "debit",
        "amount": amount,
        "description": desc,
        "balance_after": bank_state["balance"],
        "time": __import__('datetime').datetime.now().strftime("%H:%M:%S %d/%m/%Y")
    }
    bank_state["transactions"].insert(0, tx)
    return jsonify({
        "status": "success",
        "new_balance": bank_state["balance"],
        "formatted": format_vnd(bank_state["balance"]),
        "transaction": tx
    })

@app.route('/api/deposit', methods=['POST'])
def deposit_balance():
    data = request.get_json()
    amount = data.get("amount", 0)
    if amount <= 0:
        return jsonify({"status": "error", "text": "Số tiền không hợp lệ"})
    bank_state["balance"] += amount
    tx = {
        "type": "credit",
        "amount": amount,
        "description": "Nạp tiền qua Email OTP",
        "balance_after": bank_state["balance"],
        "time": __import__('datetime').datetime.now().strftime("%H:%M:%S %d/%m/%Y")
    }
    bank_state["transactions"].insert(0, tx)
    return jsonify({
        "status": "success",
        "new_balance": bank_state["balance"],
        "formatted": format_vnd(bank_state["balance"]),
        "transaction": tx
    })

# ══════════════════════════════════════
#  API — ADMIN
# ══════════════════════════════════════
@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    data = request.get_json()
    if data.get("password") == ADMIN_PASSWORD:
        return jsonify({"status": "success"})
    return jsonify({"status": "error", "text": "Sai mật khẩu"})

@app.route('/api/admin/fraud_log', methods=['GET'])
def get_fraud_log():
    return jsonify(bank_state["fraud_log"])

@app.route('/api/admin/stats', methods=['GET'])
def get_admin_stats():
    total_tx = len(bank_state["transactions"])
    blocked = len(bank_state["fraud_log"])
    return jsonify({
        "total_transactions": total_tx,
        "blocked_attacks": blocked,
        "balance": format_vnd(bank_state["balance"]),
        "enrolled_users": len(spk_auth.enrolled_users)
    })

# ══════════════════════════════════════
#  API — VOICE ENROLL & AUTH (existing core)
# ══════════════════════════════════════
@app.route('/enroll', methods=['POST'])
def enroll_voice():
    if not spk_auth:
        return jsonify({'status': 'error', 'text': 'Hệ thống chưa sẵn sàng'})
    if 'audio' not in request.files:
        return jsonify({'status': 'error', 'text': 'Thiếu file audio'})
    username = request.form.get("username", "").strip()
    if not username:
        return jsonify({'status': 'error', 'text': 'Vui lòng nhập tên người dùng'})
    temp_path = None
    try:
        temp_path = save_temp_audio(request.files['audio'])
        status, clean_name = spk_auth.enroll(temp_path, username)
        return jsonify({'status': 'success', 'text': f'Đăng ký giọng mẫu thành công cho: {clean_name}'})
    except Exception as e:
        print(f"ERROR ENROLL: {e}")
        return jsonify({'status': 'error', 'text': 'Lỗi xử lý âm thanh (Thiếu FFmpeg?)'})
    finally:
        if temp_path and os.path.exists(temp_path):
            try: os.remove(temp_path)
            except: pass

@app.route('/get_phrase', methods=['GET'])
def get_phrase():
    phrase = random.choice(PHRASES)
    return jsonify({"phrase": phrase})

@app.route('/authenticate', methods=['POST'])
def authenticate():
    if not spk_auth:
        return jsonify({'status': 'error', 'text': 'Lỗi hệ thống xác thực'})
    if 'audio' not in request.files:
        return jsonify({'status': 'error', 'text': 'Thiếu âm thanh gửi lên'})

    expected_phrase = request.form.get("phrase", "").strip()
    temp_path = None
    try:
        temp_path = save_temp_audio(request.files['audio'])

        # STEP 1: Speaker Verification
        is_verified, best_user, score = spk_auth.verify(temp_path)
        if not is_verified:
            msg = f"Từ chối! Không đúng giọng người đăng nhập. (Độ khớp: {score:.2f})"
            return jsonify({'status': 'error', 'text': msg, 'score': round(float(score) if isinstance(score, float) else 0.0, 2)})

        # STEP 2: STT + Phrase match
        text = stt_engine.transcribe(temp_path)
        if text is None: text = ""

        norm_expected = normalize_text(expected_phrase)
        norm_actual = normalize_text(text)
        similarity = difflib.SequenceMatcher(None, norm_expected, norm_actual).ratio()

        if similarity < 0.6:
            return jsonify({
                'status': 'error',
                'text': f'Từ chối! Sai nội dung câu (STT: "{text}")',
                'score': round(float(score) if isinstance(score, float) else 0.0, 2),
                'similarity': similarity
            })

        # STEP 3: Emphasis / Liveness check
        target_emphasized_words = [w.strip(string.punctuation) for w in expected_phrase.split() if w.strip(string.punctuation).isupper()]
        target_norm = set([normalize_text(w) for w in target_emphasized_words])

        emphasis_res = analyze_emphasis(temp_path)
        actual_emphasized_words = emphasis_res['emphasized'] if emphasis_res else []
        actual_norm = set([normalize_text(w) for w in actual_emphasized_words])

        if target_norm:
            intersect = target_norm.intersection(actual_norm)
            if not intersect:
                # Log fraud attempt
                bank_state["fraud_log"].insert(0, {
                    "type": "liveness_fail",
                    "time": __import__('datetime').datetime.now().strftime("%H:%M:%S %d/%m/%Y"),
                    "detail": f"Expected emphasis: {', '.join(target_emphasized_words)}, Got: {', '.join(actual_emphasized_words) if actual_emphasized_words else 'None'}",
                    "user": best_user
                })
                return jsonify({
                    'status': 'error',
                    'text': f'Từ chối! Không nhấn mạnh đúng chỗ. Mật lệnh yêu cầu nhấn mạnh: "{", ".join(target_emphasized_words)}". (Bạn đã nhấn: {", ".join(actual_emphasized_words) if actual_emphasized_words else "Không từ nào"})',
                    'score': round(float(score) if isinstance(score, float) else 0.0, 2),
                    'similarity': similarity
                })

        return jsonify({
            'status': 'success',
            'text': f'Xác thực thành công đa tầng!\n1. Giọng nói: {best_user}\n2. STT: Đoạn văn bản đúng\n3. Liveness: Nhấn mạnh đúng từ ({", ".join(actual_emphasized_words) if actual_emphasized_words else "None"}).',
            'score': round(float(score) if isinstance(score, float) else 0.0, 2),
            'similarity': similarity,
            'user': best_user
        })

    except Exception as e:
        traceback.print_exc()
        print(f"ERROR AUTH: {e}")
        return jsonify({'status': 'error', 'text': 'Lỗi xử lý âm thanh trong quá trình xác thực'})
    finally:
        if temp_path and os.path.exists(temp_path):
            try: os.remove(temp_path)
            except: pass

# ══════════════════════════════════════
#  API — STT ONLY (for chatbot voice input)
# ══════════════════════════════════════
@app.route('/api/stt', methods=['POST'])
def stt_only():
    if 'audio' not in request.files:
        return jsonify({'status': 'error', 'text': ''})
    temp_path = None
    try:
        temp_path = save_temp_audio(request.files['audio'])
        text = stt_engine.transcribe(temp_path)
        return jsonify({'status': 'success', 'text': text or ''})
    except Exception as e:
        print(f"STT Error: {e}")
        return jsonify({'status': 'error', 'text': ''})
    finally:
        if temp_path and os.path.exists(temp_path):
            try: os.remove(temp_path)
            except: pass

# ══════════════════════════════════════
#  API — GEMINI CHAT
# ══════════════════════════════════════
SYSTEM_PROMPT = """Bạn là VoiceGuard Assistant — trợ lý AI của ngân hàng VoiceGuard Smart Banking.

Về VoiceGuard:
- VoiceGuard là hệ thống xác thực giọng nói đa tầng (Multi-Layer Voice Authentication) dựa trên phân cấp rủi ro.
- Tầng 1 (Rủi ro Thấp): Speaker Verification bằng SimAM-ResNet34 (ONNX) — chỉ cần xác minh giọng nói để xem số dư.
- Tầng 2 (Rủi ro Trung bình): Speaker Verification + Speech-To-Text (Zipformer) — kiểm tra giọng nói VÀ nội dung câu nói khớp với lệnh giao dịch.
- Tầng 3 (Rủi ro Cao): Thêm Liveness Detection — người dùng phải nhấn mạnh từ khóa chỉ định để chứng minh đang tương tác trực tiếp, chống tấn công phát lại (Replay Attack).
- Hệ thống sử dụng công nghệ phân tích Peak RMS/dB trên waveform âm thanh để phát hiện từ được nhấn mạnh.

Nhiệm vụ của bạn:
1. Trả lời câu hỏi về project VoiceGuard, công nghệ bảo mật đa tầng, kiến trúc hệ thống.
2. Tư vấn tài chính giả lập (số dư hiện tại, gợi ý tiết kiệm, cảnh báo chi tiêu).
3. Trả lời ngắn gọn, chuyên nghiệp, thân thiện. Sử dụng emoji phù hợp.
4. Luôn trả lời bằng tiếng Việt trừ khi người dùng hỏi bằng tiếng Anh."""

@app.route('/api/chat', methods=['POST'])
def chat():
    if not gemini_model:
        return jsonify({'status': 'error', 'reply': 'Gemini AI chưa được cấu hình.'})

    data = request.get_json()
    user_msg = data.get("message", "").strip()
    history = data.get("history", [])

    if not user_msg:
        return jsonify({'status': 'error', 'reply': 'Tin nhắn trống.'})

    try:
        # Build conversation for Gemini
        contents = []
        # System instruction via first user message
        contents.append({"role": "user", "parts": [SYSTEM_PROMPT + "\n\nHãy chào người dùng."]})
        contents.append({"role": "model", "parts": ["Xin chào! 👋 Tôi là VoiceGuard Assistant. Tôi có thể giúp bạn tìm hiểu về hệ thống bảo mật giọng nói đa tầng, hoặc tư vấn các dịch vụ ngân hàng. Bạn cần hỗ trợ gì?"]})

        # Add conversation history
        for h in history[-10:]:  # Last 10 messages
            role = "user" if h.get("role") == "user" else "model"
            contents.append({"role": role, "parts": [h.get("content", "")]})

        # Add current message with balance context
        balance_context = f"\n[Thông tin hệ thống: Số dư hiện tại = {format_vnd(bank_state['balance'])} VNĐ, Tổng giao dịch = {len(bank_state['transactions'])}, Tấn công bị chặn = {len(bank_state['fraud_log'])}]"
        contents.append({"role": "user", "parts": [user_msg + balance_context]})

        response = gemini_model.generate_content(contents)
        reply = response.text

        return jsonify({'status': 'success', 'reply': reply})

    except Exception as e:
        print(f"Gemini Error: {e}")
        traceback.print_exc()
        return jsonify({'status': 'error', 'reply': f'Lỗi AI: {str(e)}'})

# ══════════════════════════════════════
#  API — INTENT EXTRACTION (LLM-powered)
# ══════════════════════════════════════
@app.route('/api/extract_intent', methods=['POST'])
def extract_intent():
    if not gemini_model:
        return jsonify({'status': 'error'})

    data = request.get_json()
    text = data.get("text", "").strip()
    if not text:
        return jsonify({'status': 'error'})

    try:
        prompt = f"""Phân tích câu sau và trả về JSON thuần túy (không markdown, không ``` ):
Câu: "{text}"

Trả về đúng format:
{{"intent": "transfer" hoặc "balance" hoặc "other", "amount": số_tiền_bằng_số (0 nếu không có), "target": "tên_người_nhận" (rỗng nếu không có)}}

Lưu ý chuyển đổi: "triệu" = 000000, "nghìn/ngàn" = 000, "tỷ" = 000000000, "rưỡi" = nửa đơn vị trước đó.
Ví dụ: "2 triệu rưỡi" = 2500000, "500 nghìn" = 500000."""

        response = gemini_model.generate_content(prompt)
        raw = response.text.strip()
        # Clean markdown if present
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
            raw = raw.rsplit("```", 1)[0]
        result = json.loads(raw)
        return jsonify({'status': 'success', 'intent': result})
    except Exception as e:
        print(f"Intent extraction error: {e}")
        return jsonify({'status': 'error'})

# ══════════════════════════════════════
#  API — SCAM IMAGE ANALYSIS (OCR → Rules → LLM)
# ══════════════════════════════════════
_scam_pipeline = None

def _get_scam_pipeline():
    global _scam_pipeline
    if _scam_pipeline is None:
        import sys as _sys
        _module_ai_path = os.path.join(os.path.dirname(__file__), 'source', 'scam_detection')
        if _module_ai_path not in _sys.path:
            _sys.path.insert(0, _module_ai_path)
        from scam_pipeline import ScamPipeline
        _scam_pipeline = ScamPipeline()
        print("✅ Scam Detection Pipeline Ready!")
    return _scam_pipeline

@app.route('/api/scam_analyze', methods=['POST'])
def scam_analyze():
    """Analyze an uploaded image for scam content.

    Flow: Upload image → PaddleOCR → Rule engine → LLM explanation
    Returns JSON with OCR text, risk score, matched patterns, and chatbot reply.
    """
    if 'image' not in request.files:
        return jsonify({'status': 'error', 'reply': 'Không nhận được file ảnh.'})

    file = request.files['image']
    if not file.filename:
        return jsonify({'status': 'error', 'reply': 'File ảnh trống.'})

    # Save uploaded image to temp file
    suffix = os.path.splitext(file.filename)[1] or '.png'
    fd, temp_path = tempfile.mkstemp(suffix=suffix)
    try:
        os.close(fd)
        file.save(temp_path)

        pipeline = _get_scam_pipeline()
        result = pipeline.run_with_chat(temp_path)

        return jsonify({
            'status': 'success',
            'reply': result.get('chatbot_reply', ''),
            'risk_score': result.get('risk_score', 0),
            'risk_band': result.get('risk_band', 'safe'),
            'matched_patterns': result.get('matched_patterns', []),
            'ocr_text': result.get('ocr_text_stripped', ''),
            'verdict': result.get('verdict', ''),
            'rule_hits_count': len(result.get('rule_hits', [])),
        })

    except Exception as e:
        print(f"Scam Analysis Error: {e}")
        traceback.print_exc()
        # Fallback: if OCR/rules fail, try direct Gemini analysis
        try:
            if gemini_model:
                from PIL import Image as PILImage
                img = PILImage.open(temp_path)
                fallback_prompt = (
                    "Bạn là chuyên gia phân tích lừa đảo của VoiceGuard. "
                    "Hãy phân tích ảnh chụp cuộc hội thoại này và xác định xem có phải lừa đảo không. "
                    "Trả lời bằng tiếng Việt, ngắn gọn:\n"
                    "1. Kết luận: Có phải lừa đảo không?\n"
                    "2. Loại lừa đảo\n"
                    "3. Dấu hiệu nhận biết\n"
                    "4. Khuyến cáo"
                )
                response = gemini_model.generate_content([fallback_prompt, img])
                return jsonify({
                    'status': 'success',
                    'reply': response.text.strip(),
                    'risk_score': -1,
                    'risk_band': 'unknown',
                    'matched_patterns': [],
                    'ocr_text': '',
                    'verdict': 'Phân tích trực tiếp bằng AI (OCR không khả dụng)',
                    'rule_hits_count': 0,
                })
        except Exception as e2:
            print(f"Fallback Gemini Error: {e2}")

        return jsonify({
            'status': 'error',
            'reply': f'Lỗi phân tích ảnh: {str(e)}'
        })
    finally:
        if os.path.exists(temp_path):
            try: os.remove(temp_path)
            except: pass

if __name__ == '__main__':
    app.run(debug=True, port=5000)
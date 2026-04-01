import os
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"
import shutil
import tempfile 
import torchaudio
import random
import difflib
from pydub import AudioSegment
from flask import Flask, render_template, request, jsonify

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
            if self.exists():
                self.unlink()
            shutil.copy2(str(target), str(self))
        except Exception:
            pass
    pathlib.Path.symlink_to = force_symlink_to

# Engine modules
from source.speech_engine import stt_engine 
from source.speaker_verification import SpeakerAuth
from source.emphasis import analyze_emphasis


app = Flask(__name__)
print("🔄 Đang khởi tạo hệ thống...")

spk_auth = SpeakerAuth()
print("✅ Speaker Verification Ready!")

def save_temp_audio(file_storage):
    fd1, raw_path = tempfile.mkstemp(suffix='.webm')  # Save original browser blob
    fd2, wav_path = tempfile.mkstemp(suffix='.wav')   # Export standard wave
    try:
        os.close(fd1)
        os.close(fd2)
        file_storage.save(raw_path) 
        
        # Cứu file webm bị lỗi metadata duration từ trình duyệt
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

# THÔNG TIN PHRASES ĐỂ CHỐNG TẤN CÔNG PHÁT LẠI
# Các từ IN HOA là yêu cầu người dùng phải nhấn mạnh (nói to hơn bình thường)
PHRASES = [
    "Tôi xin xác thực DANH TÍNH",
    "Mở khóa HỆ THỐNG cho tôi vào",
    "Đây là giọng nói của tôi để kiểm TRA",
    "Trời hôm nay rất đẹp tôi muốn ĐĂNG NHẬP",
    "Công nghệ trí tuệ nhân tạo NHẬN DIỆN giọng nói"
]

@app.route('/')
def home():
    return render_template('index.html')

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
    if not spk_auth: return jsonify({'status': 'error', 'text': 'Lỗi hệ thống xác thực'})
    if 'audio' not in request.files:
        return jsonify({'status': 'error', 'text': 'Thiếu âm thanh gửi lên'})
    
    expected_phrase = request.form.get("phrase", "").strip()

    temp_path = None
    try:
        temp_path = save_temp_audio(request.files['audio'])
        
        # BƯỚC 1: XÁC MINH NGƯỜI NÓI (ECAPA-TDNN)
        is_verified, best_user, score = spk_auth.verify(temp_path)
        
        if not is_verified:
            msg = f"Từ chối! Không đúng giọng người đăng nhập. (Độ khớp: {score:.2f})"
            return jsonify({'status': 'error', 'text': msg, 'score': round(float(score) if isinstance(score, float) else 0.0, 2)})

        # BƯỚC 2: STT VÀ KIỂM TRA PHRASE (ZIPFORMER)
        text = stt_engine.transcribe(temp_path)
        if text is None: text = ""
        
        # Calculate similarity using sequence matcher
        import string
        def normalize_text(t):
            t = t.lower()
            t = t.translate(str.maketrans('', '', string.punctuation))
            return t.strip()

        norm_expected = normalize_text(expected_phrase)
        norm_actual = normalize_text(text)
        
        # Levenshtein / Sequence ratio
        similarity = difflib.SequenceMatcher(None, norm_expected, norm_actual).ratio()

        if similarity < 0.6:  # Cần khớp trên 60%
            return jsonify({
                'status': 'error', 
                'text': f'Từ chối! Sai nội dung câu (STT: "{text}")',
                'score': round(float(score) if isinstance(score, float) else 0.0, 2),
                'similarity': similarity
            })

        # BƯỚC 3: KIỂM TRA NHẤN MẠNH ĐÚNG TỪ IN HOA (EMPHASIS DETECTION)
        # 1. Tìm các từ IN HOA trong expected_phrase
        target_emphasized_words = [w.strip(string.punctuation) for w in expected_phrase.split() if w.strip(string.punctuation).isupper()]
        target_norm = set([normalize_text(w) for w in target_emphasized_words])

        # Phân tích file audio tìm từ được nhấn
        emphasis_res = analyze_emphasis(temp_path)
        actual_emphasized_words = emphasis_res['emphasized'] if emphasis_res else []
        actual_norm = set([normalize_text(w) for w in actual_emphasized_words])

        if target_norm:
            # Nếu có yêu cầu nhấn mạnh, người dùng phải nhấn TRÚNG ít nhất 1 từ mục tiêu
            intersect = target_norm.intersection(actual_norm)
            if not intersect:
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
            'similarity': similarity
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"ERROR STT: {e}")
        return jsonify({'status': 'error', 'text': 'Lỗi xử lý âm thanh trong quá trình xác thực'})
    finally:
        if temp_path and os.path.exists(temp_path):
            try: os.remove(temp_path)
            except: pass

if __name__ == '__main__':
    app.run(debug=True, port=5000)
import torch
import os
import glob
import shutil
import unicodedata
import librosa # Dùng thư viện này để xử lý âm thanh mạnh mẽ hơn
import numpy as np
import onnxruntime as ort
import torchaudio.compliance.kaldi as kaldi

def remove_diacritics(text):
    text = unicodedata.normalize('NFD', text)
    text = text.encode('ascii', 'ignore').decode('utf-8')
    return text.lower().replace(" ", "_").strip()

class SpeakerAuth:
    def __init__(self, threshold=0.5):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.normpath(os.path.join(current_dir, "models", "samresnet34", "simam_resnet34.onnx"))
        print(f"📂 Loading ONNX Model: {model_path}")

        # 2. Config load model (ONNX)
        self.session = ort.InferenceSession(model_path, providers=['CPUExecutionProvider'])

        self.threshold = threshold
        self.enrolled_users = {} 
        self.data_dir = os.path.join(current_dir, "..", "registered_voices")
        os.makedirs(self.data_dir, exist_ok=True)
        self.load_all_enrolled()

    def load_all_enrolled(self):
        for file in glob.glob(os.path.join(self.data_dir, "*.wav")):
            username = os.path.basename(file).replace(".wav", "")
            try:
                self.enrolled_users[username] = self._get_embedding(file)
            except Exception as e:
                print(f"Lỗi load {file}: {e}")
        print(f"✅ Loaded {len(self.enrolled_users)} người dùng đã đăng ký.")

    def _get_embedding(self, audio_path):
        try:
            signal_np, fs = librosa.load(audio_path, sr=16000, mono=True)
        except Exception as e:
            # Nếu librosa vẫn lỗi, in ra để debug (thường do thiếu FFmpeg trên Windows)
            print(f"❌ Librosa Load Error: {e}")
            raise e

        signal = torch.from_numpy(signal_np).float() * (1 << 15)
        feat = kaldi.fbank(signal.unsqueeze(0), num_mel_bins=80, 
                           frame_length=25, frame_shift=10, 
                           sample_frequency=16000, window_type='hamming', dither=0.0)
        feat = feat - torch.mean(feat, 0)
        feat = feat.unsqueeze(0) # [1, T, 80]
            
        inputs = {self.session.get_inputs()[0].name: feat.numpy()}
        outs = self.session.run(None, inputs)
        emb = torch.from_numpy(outs[0])
        return emb

    def enroll(self, audio_path, username):
        clean_name = remove_diacritics(username)
        dest_path = os.path.join(self.data_dir, f"{clean_name}.wav")
        shutil.copy2(audio_path, dest_path)
        
        self.enrolled_users[clean_name] = self._get_embedding(dest_path)
        return True, clean_name

    def verify(self, audio_path):
        if not self.enrolled_users:
            return False, "Chưa có ai đăng ký giọng nói!", 0.0

        current_emb = self._get_embedding(audio_path)
        
        best_score = 0
        best_user = None
        for user, emb in self.enrolled_users.items():
            score = torch.nn.CosineSimilarity(dim=-1)(emb, current_emb)
            score = score.item()
            if score > best_score:
                best_score = score
                best_user = user
                
        if best_score > self.threshold:
            return True, best_user, best_score
        return False, None, best_score
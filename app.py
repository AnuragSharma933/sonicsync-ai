import os
import uuid
import time
import shutil
import threading
import logging
import numpy as np
from flask import Flask, render_template, request, send_file, jsonify, Response
from pydub import AudioSegment
from scipy.ndimage import gaussian_filter1d

# --- LOGGING & CONFIG ---
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# CONFIG
UPLOAD_FOLDER = 'uploads'
OUTPUT_FOLDER = 'outputs'
MAX_FILE_AGE = 600  # Delete files older than 10 minutes
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB Limit

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# --- CLEANUP TASK ---
def cleanup_old_files():
    while True:
        try:
            now = time.time()
            for folder in [UPLOAD_FOLDER, OUTPUT_FOLDER]:
                for filename in os.listdir(folder):
                    file_path = os.path.join(folder, filename)
                    if os.path.getmtime(file_path) < now - MAX_FILE_AGE:
                        if os.path.isfile(file_path):
                            os.remove(file_path)
            time.sleep(60) 
        except Exception as e:
            logger.error(f"Cleanup Error: {e}")

cleanup_thread = threading.Thread(target=cleanup_old_files, daemon=True)
cleanup_thread.start()

# --- AUDIO ENGINE ---
class ProAudioMixer:
    def __init__(self, voice_path, beat_path, balance_mode="1"):
        self.voice_path = voice_path
        self.beat_path = beat_path
        
        # LOGIC: Define the "Gap" between Voice and Music
        if balance_mode == "0":   self.target_gap_db = 15.0  # SUBTLE
        elif balance_mode == "2": self.target_gap_db = 6.0   # HIGH ENERGY
        else:                     self.target_gap_db = 10.0  # STANDARD

        self.attack_release_ms = 600
        self.lookahead_ms = 150

    def process(self):
        try:
            voice = AudioSegment.from_file(self.voice_path)
            beat = AudioSegment.from_file(self.beat_path)
        except Exception as e:
            raise ValueError(f"File load error: {e}")

        # 1. Normalize Voice
        voice = voice.normalize(headroom=1.0)
        
        # 2. Adjust Music Start Level
        beat_db = beat.dBFS
        target_beat_db = voice.dBFS - 5.0 
        gain_needed = target_beat_db - beat_db
        beat = beat.apply_gain(gain_needed)

        # 3. Create Intelligent Loop (FLAT VOLUME)
        # This will be the "Unducked" version
        target_len = len(voice) + 4000
        looped_beat = beat
        while len(looped_beat) < target_len:
            looped_beat = looped_beat.append(beat, crossfade=1500)
        looped_beat = looped_beat[:target_len]

        # 4. Analyze Voice
        analysis_rate = 100 
        voice_arr = np.array(voice.get_array_of_samples())
        if voice.channels > 1: voice_arr = voice_arr[::2]

        chunk_size = int(voice.frame_rate / analysis_rate)
        pad_size = chunk_size - (len(voice_arr) % chunk_size)
        if pad_size != chunk_size: voice_arr = np.pad(voice_arr, (0, pad_size))
            
        reshaped = voice_arr.reshape(-1, chunk_size)
        rms = np.sqrt(np.mean(reshaped.astype(np.float64)**2, axis=1))
        
        # 5. Adaptive Threshold
        epsilon = 1e-10
        db_levels = 20 * np.log10(rms + epsilon)
        avg_speech_loudness = np.percentile(db_levels, 75) 
        dynamic_threshold = avg_speech_loudness - 18.0 
        
        # 6. Create Automation
        speech_mask = db_levels > dynamic_threshold
        sigma = analysis_rate * (self.attack_release_ms / 1000)
        ducking_curve = gaussian_filter1d(speech_mask.astype(float), sigma=sigma)
        
        # Lookahead
        shift_amount = int((self.lookahead_ms / 1000) * analysis_rate)
        ducking_curve = np.roll(ducking_curve, -shift_amount)
        ducking_curve[-shift_amount:] = 0

        # Calculate Dip
        volume_automation = (self.target_gap_db * -1) * ducking_curve
        
        # 7. Apply Automation (Create DUCKED version)
        final_music_for_mix = looped_beat
        chunk_len_ms = 100 
        chunks = []
        total_chunks = len(final_music_for_mix) // chunk_len_ms
        
        x_old = np.linspace(0, 1, len(volume_automation))
        x_new = np.linspace(0, 1, total_chunks)
        resampled_curve = np.interp(x_new, x_old, volume_automation)
        
        for i in range(total_chunks):
            start = i * chunk_len_ms
            end = start + chunk_len_ms
            chunk = final_music_for_mix[start:end]
            gain = resampled_curve[i]
            
            # Apply Ducking Gain
            if gain < -0.1: 
                chunk = chunk.apply_gain(gain)
            
            chunks.append(chunk)
            
        # DUCKED MUSIC (Variable Volume) -> For the Mix
        ducked_music = sum(chunks)
        ducked_music = ducked_music.fade_out(2500)
        
        # UNDUCKED MUSIC (Flat Volume) -> For Download
        unducked_music = looped_beat[:len(ducked_music)] # Match Length
        unducked_music = unducked_music.fade_out(2500) # Match Fade
        
        # Safety Length Match
        if len(ducked_music) < len(voice):
            ducked_music += AudioSegment.silent(duration=len(voice)-len(ducked_music))
        else:
            ducked_music = ducked_music[:len(voice) + 1000]
            
        return ducked_music, unducked_music, voice

# --- ROUTES ---

@app.route('/')
def index(): return render_template('index.html')
@app.route('/features')
def features(): return render_template('features.html')
@app.route('/pricing')
def pricing(): return render_template('pricing.html')
@app.route('/how-it-works')
def how_it_works(): return render_template('how_it_works.html')
@app.route('/terms')
def terms(): return render_template('terms.html')
@app.route('/privacy')
def privacy(): return render_template('privacy.html')
@app.route('/contact')
def contact(): return render_template('contact.html')

@app.route('/robots.txt')
def robots(): return Response("User-agent: *\nAllow: /", mimetype="text/plain")

@app.route('/sitemap.xml')
def sitemap():
    xml = """<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://sonicsync.ai/</loc></url></urlset>"""
    return Response(xml, mimetype="application/xml")

@app.route('/mix', methods=['POST'])
def mix_audio():
    if 'voice' not in request.files or 'beat' not in request.files:
        return jsonify({'error': 'Missing files'}), 400
        
    voice_file = request.files['voice']
    beat_file = request.files['beat']
    balance = request.form.get('balance', '1')
    
    if voice_file.filename == '' or beat_file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    session_id = str(uuid.uuid4())
    voice_path = os.path.join(UPLOAD_FOLDER, f"{session_id}_voice.wav")
    beat_path = os.path.join(UPLOAD_FOLDER, f"{session_id}_beat.mp3")
    
    try:
        voice_file.save(voice_path)
        beat_file.save(beat_path)
        
        mixer = ProAudioMixer(voice_path, beat_path, balance_mode=balance)
        
        # Get separate tracks
        ducked_bg, unducked_bg, voice_clean = mixer.process()
        
        bg_name = f"{session_id}_original_backing.mp3"
        mix_name = f"{session_id}_final_mix.mp3"
        
        # 1. Export Original (Flat) Backing Track
        unducked_bg.export(os.path.join(OUTPUT_FOLDER, bg_name), format="mp3", bitrate="320k")
        
        # 2. Export Mix (Using Ducked Backing)
        final_mix = ducked_bg.overlay(voice_clean.normalize())
        final_mix.export(os.path.join(OUTPUT_FOLDER, mix_name), format="mp3", bitrate="320k")
        
        return jsonify({
            'status': 'success',
            'backing_url': f'/download/{bg_name}',
            'mix_url': f'/download/{mix_name}'
        })
        
    except Exception as e:
        logger.error(f"Processing Error: {e}")
        return jsonify({'error': str(e)}), 500
    finally:
        if os.path.exists(voice_path): os.remove(voice_path)
        if os.path.exists(beat_path): os.remove(beat_path)

@app.route('/download/<filename>')
def download_file(filename):
    return send_file(os.path.join(OUTPUT_FOLDER, filename), as_attachment=True)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
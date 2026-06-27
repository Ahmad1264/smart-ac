import os
import datetime
import ssl
import certifi
import threading
import cv2
import time
import json
from flask import Flask, render_template, request, jsonify, Response
from flask_mqtt import Mqtt
import psycopg2
from psycopg2.extras import RealDictCursor
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

# ==========================================
# 1. KONFIGURASI MQTT & FLASK
# ==========================================
app.config['MQTT_BROKER_URL'] = '588b45b14a3644ab9b3d9b8f040f1f8d.s1.eu.hivemq.cloud' 
app.config['MQTT_BROKER_PORT'] = 8883 # <--- DIKEMBALIKAN KE 8883 (Standar TLS Python)
app.config['MQTT_USERNAME'] = 'esp32_sensor' 
app.config['MQTT_PASSWORD'] = 'Esp32gacor' 
app.config['MQTT_TLS_ENABLED'] = True 
app.config['MQTT_CLIENT_ID'] = 'flask_server_anas_gabungan' 
app.config['MQTT_KEEPALIVE'] = 60
app.config['MQTT_REFRESH_TIME'] = 1.0
app.config['MQTT_TLS_CA_CERTS'] = certifi.where()
app.config['MQTT_TLS_VERSION'] = ssl.PROTOCOL_TLSv1_2
app.config['MQTT_TLS_CERT_REQS'] = ssl.CERT_NONE
app.config['JWT_SECRET_KEY'] = 'Super_Secret_Key_IoT_Dashboard_2026' 

jwt = JWTManager(app)
mqtt = Mqtt(app)

# Variabel Global untuk menyimpan gambar kamera dan statusnya
latest_frame = None
camera_active = False 
camera_thread = None

# ==========================================
# 2. STATE IN-MEMORY
# ==========================================
current_state = {
    "suhu": 0.0,
    "kelembaban": 0.0,
    "motion": 0,
    "ac_status": "OFF",
    "broker_status": "DOWN",
    "esp32_status": "OFFLINE"
}

# ==========================================
# 3. DATABASE HELPERS (SUPABASE)
# ==========================================
def get_db_connection():
    db_uri = os.environ.get('DB_URL', 'postgresql://postgres.hzdqesqdjnngzsyigxqm:SmartAc1apip@aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres')
    conn = psycopg2.connect(db_uri)
    return conn

def log_sensor_data():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO sensor_log (suhu, kelembaban, motion, ac_status) VALUES (%s, %s, %s, %s)',
            (current_state['suhu'], current_state['kelembaban'], current_state['motion'], current_state['ac_status'])
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        pass

# ==========================================
# 4. MQTT HANDLERS
# ==========================================
@mqtt.on_connect()
def handle_connect(client, userdata, flags, rc):
    if rc == 0:
        current_state['broker_status'] = "OK"
        print(">>> Terhubung ke HiveMQ Broker! <<<")
        mqtt.subscribe('home/ac/telemetry')
        mqtt.subscribe('home/ac/status')

@mqtt.on_message()
def handle_mqtt_message(client, userdata, message):
    topic = message.topic
    payload = message.payload.decode('utf-8')
    
    if topic == 'home/ac/telemetry':
        try:
            data = json.loads(payload)
            current_state['suhu'] = float(data.get('suhu', current_state['suhu']))
            current_state['kelembaban'] = float(data.get('kelembaban', current_state['kelembaban']))
            current_state['motion'] = int(data.get('motion', current_state['motion']))
            log_sensor_data()
        except Exception as e:
            print("Gagal memproses JSON telemetry:", e)
    elif topic == 'home/ac/status':
        current_state['ac_status'] = payload 

# ==========================================
# 5. REST API ENDPOINTS & WEB ROUTES
# ==========================================
@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    if not username or not password: return jsonify({"status": "gagal", "pesan": "Isi form!"}), 400
    hashed_password = generate_password_hash(password)
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('INSERT INTO users (username, password_hash) VALUES (%s, %s)', (username, hashed_password))
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({"status": "sukses", "pesan": "Registrasi berhasil!"}), 201
    except:
        return jsonify({"status": "gagal", "pesan": "Error database"}), 500

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute('SELECT * FROM users WHERE username = %s', (username,))
        user = cursor.fetchone()
        cursor.close()
        conn.close()
        if user and check_password_hash(user['password_hash'], password):
            access_token = create_access_token(identity=username)
            return jsonify({"status": "sukses", "token": access_token})
        else:
            return jsonify({"status": "gagal", "pesan": "Salah!"}), 401
    except:
        return jsonify({"status": "gagal", "pesan": "Error database"}), 500

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/latest', methods=['GET'])
def get_latest():
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute('SELECT * FROM sensor_log ORDER BY id DESC LIMIT 1')
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        if row:
            data = dict(row)
            data['broker_status'] = current_state['broker_status']
            data['esp32_status'] = current_state['esp32_status']
            data['ac_status'] = current_state['ac_status']
            data['camera_status'] = "ON" if camera_active else "OFF"
            return jsonify(data)
    except:
        pass
    
    current_state['camera_status'] = "ON" if camera_active else "OFF"
    return jsonify(current_state)

@app.route('/api/control', methods=['POST'])
# @jwt_required() <--- GEMBOK INI SAYA MATIKAN DULU AGAR TOMBOL BISA DITEKAN BEBAS
def control_ac():
    data = request.json
    perintah = data.get('perintah') 
    if perintah in ['ON', 'OFF']:
        mqtt.publish('home/ac/control', f'{{"command": "{perintah}"}}')
        current_state['ac_status'] = perintah
        try:
            waktu = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('INSERT INTO ac_events (perintah, waktu_perintah) VALUES (%s, %s)', (perintah, waktu))
            conn.commit()
            cursor.close()
            conn.close()
        except:
            pass
        return jsonify({"status": "sukses", "pesan": f"Perintah {perintah} terkirim"})
    return jsonify({"status": "gagal", "pesan": "Perintah tidak valid"}), 400

# ==========================================
# 6. API KONTROL KAMERA
# ==========================================
@app.route('/api/camera', methods=['POST'])
def control_camera():
    global camera_active, camera_thread
    data = request.json
    action = data.get('action')

    if action == 'ON':
        if not camera_active:
            camera_active = True
            camera_thread = threading.Thread(target=run_face_tracker)
            camera_thread.daemon = True
            camera_thread.start()
        return jsonify({"status": "sukses", "pesan": "Kamera dinyalakan"})
    
    elif action == 'OFF':
        camera_active = False
        return jsonify({"status": "sukses", "pesan": "Kamera dimatikan"})
        
    return jsonify({"status": "gagal", "pesan": "Perintah tidak valid"}), 400

# ==========================================
# 7. VIDEO STREAMING & FACE TRACKER
# ==========================================
def generate_video_frames():
    global latest_frame, camera_active
    while True:
        if not camera_active or latest_frame is None:
            time.sleep(0.1)
            continue
            
        ret, buffer = cv2.imencode('.jpg', latest_frame)
        if not ret:
            continue
            
        frame_bytes = buffer.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

@app.route('/video_feed')
def video_feed():
    return Response(generate_video_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

def run_face_tracker():
    global latest_frame, camera_active
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    cap = cv2.VideoCapture(1)
    print("\n>>> Kamera Manual Menyala! <<<")
    
    status_terakhir = -1 
    waktu_terakhir_lihat_orang = time.time() 
    WAKTU_TUNGGU_MATI = 10

    # LOOP HANYA JALAN KALAU camera_active = True
    while camera_active:
        ret, frame = cap.read()
        if not ret:
            print("Gagal membaca kamera!")
            time.sleep(1)
            continue

        frame = cv2.resize(frame, (640, 480))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        
        boxes = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
        jumlah_orang = len(boxes)

        for (x, y, w, h) in boxes:
            cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
            cv2.circle(frame, (x + w//2, y + h//2), 4, (0, 0, 255), -1)
        
        cv2.putText(frame, f'Status: {jumlah_orang} Orang', (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
        latest_frame = frame.copy()
        waktu_sekarang = time.time()

        if jumlah_orang > 0:
            waktu_terakhir_lihat_orang = waktu_sekarang
            if status_terakhir == 0 or status_terakhir == -1:
                mqtt.publish('home/ac/motion', '1')
                status_terakhir = 1
                
            if current_state['ac_status'] == 'OFF':
                mqtt.publish('home/ac/control', '{"command": "ON"}')
                current_state['ac_status'] = 'ON'
                
        else:
            if status_terakhir == 1 and (waktu_sekarang - waktu_terakhir_lihat_orang) > 3:
                mqtt.publish('home/ac/motion', '0')
                status_terakhir = 0
                
            if (waktu_sekarang - waktu_terakhir_lihat_orang) >= WAKTU_TUNGGU_MATI:
                if current_state['ac_status'] == 'ON':
                    mqtt.publish('home/ac/control', '{"command": "OFF"}')
                    current_state['ac_status'] = 'OFF'

    cap.release()
    latest_frame = None
    print("\n>>> Kamera Manual Dimatikan! <<<")

# ==========================================
# 8. MAIN EXECUTION
# ==========================================
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, use_reloader=False)
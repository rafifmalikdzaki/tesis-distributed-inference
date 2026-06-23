#!/usr/bin/env python3
import os
import sys
import hashlib
import xgboost as xgb
import numpy as np
import csv
import io
from datetime import datetime

# CONFIGURATION
MODEL_PATH = "models/xgboost_cic.json"
FEATURE_NAMES = ["src_ip", "dst_ip", "src_port", "dst_port", "proto"]

def normalize_val(val):
    if isinstance(val, str):
        try:
            return float(val)
        except ValueError:
            h = hashlib.md5(val.encode()).hexdigest()
            return float(int(h[:8], 16))
    return float(val) if val is not None else 0.0

def main():
    # 1. Load Model
    if not os.path.exists(MODEL_PATH):
        # Try parent dir if running from sec-testbed
        MODEL_PATH_ALT = "../" + MODEL_PATH
        if os.path.exists(MODEL_PATH_ALT):
            model_file = MODEL_PATH_ALT
        else:
            print(f"ERROR: Model not found at {MODEL_PATH}")
            return
    else:
        model_file = MODEL_PATH

    model = xgb.XGBClassifier()
    model.load_model(model_file)
    
    print(f"--- MQTT-IoT Real-time IDS POC (Listening on stdin) ---")
    print(f"✓ Model loaded: {model_file}")
    print(f"--- WAITING FOR TRAFFIC ---")

    header = None
    try:
        # Read from stdin line by line
        for line in sys.stdin:
            line = line.strip()
            if not line: continue
            
            # Handle Header (RustiFlow CSV output)
            if "Flow ID" in line or "src_ip" in line.lower():
                header = line.split(',')
                continue
            if not header: continue

            # Parse CSV
            try:
                f = io.StringIO(line)
                reader = csv.DictReader(f, fieldnames=header)
                record = next(reader)
                
                # Extract features (Flexible naming)
                norm_record = {k.lower().replace(" ", "_"): v for k, v in record.items()}
                features = [normalize_val(norm_record.get(fname, 0.0)) for fname in FEATURE_NAMES]
                
                # Predict
                X = np.array([features])
                pred = model.predict(X)[0]
                proba = model.predict_proba(X)[0]
                conf = float(np.max(proba))
                
                # Print result
                now = datetime.now().strftime("%H:%M:%S")
                if int(pred) == 1:
                    print(f"[{now}] \033[91m[ALERT] ATTACK\033[0m | Conf: {conf:.4f} | {norm_record.get('src_ip')}:{norm_record.get('src_port')} -> {norm_record.get('dst_ip')}:{norm_record.get('dst_port')}")
                else:
                    print(f"[{now}] \033[92m[PASS] Benign\033[0m  | Conf: {conf:.4f}")
                    
            except Exception:
                continue
    except KeyboardInterrupt:
        print("\nStopping IDS...")

if __name__ == "__main__":
    main()

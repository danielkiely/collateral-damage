import csv
import subprocess
import tempfile
import time
import os
from datetime import datetime

TOR_PATH = "/usr/sbin/tor"  # path to tor binary
BRIDGES_FILE = "external-data/webtunnel/bridges-webtunnel"
BOOTSTRAP_TIMEOUT = 60  # seconds

def test_bridge(bridgeline):
    with tempfile.TemporaryDirectory() as tempdir:
        torrc_path = os.path.join(tempdir, "torrc")
        log_path = os.path.join(tempdir, "tor.log")

        with open(torrc_path, "w") as f:
            f.write(f"""
UseBridges 1
ClientTransportPlugin webtunnel exec {os.getcwd()}/transports/webtunnel/main/client/client
Log notice file {log_path}
DataDirectory {os.path.join(tempdir, "data")}
Bridge {bridgeline}
""")

        # Launch tor with custom torrc
        proc = subprocess.Popen(
            [TOR_PATH, "-f", torrc_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        # Wait for bootstrap or timeout
        success = False
        start_time = time.time()
        while time.time() - start_time < BOOTSTRAP_TIMEOUT:
            time.sleep(2)
            try:
                with open(log_path) as logf:
                    log = logf.read()
                    if "Bootstrapped 100%" in log:
                        success = True
                        break
            except FileNotFoundError:
                pass

        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

        return success

def main():
    csv_filename = "bridge_test_results.csv"
    
    # Create CSV file with headers if it doesn't exist
    file_exists = os.path.exists(csv_filename)
    
    with open(csv_filename, "a", newline='') as csvfile:
        writer = csv.writer(csvfile)
        
        # Write headers if file is new
        if not file_exists:
            writer.writerow(["result", "timestamp", "bridgeline"])
            csvfile.flush()
        
        with open(BRIDGES_FILE) as f:
            for bridgeline in f:
                if not bridgeline:
                    continue
                bridgeline = bridgeline.strip()
                print(f"Testing bridge: {bridgeline}")
                
                timestamp = datetime.now().isoformat()
                
                if test_bridge(bridgeline):
                    print(f"✅ Success: {bridgeline}")
                    writer.writerow(["Success", timestamp, bridgeline])
                else:
                    print(f"❌ Failed: {bridgeline}")
                    writer.writerow(["Failed", timestamp, bridgeline])
                
                csvfile.flush()  # Flush after every write

if __name__ == "__main__":
    main()

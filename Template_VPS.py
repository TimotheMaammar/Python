import paramiko

# =========================
# Configuration
# =========================
IP = "CHANGE ME"
PORT = 22
USERNAME = "CHANGE ME"
PASSWORD = "CHANGE ME"

COMMAND = "whoami ; id ; pwd ; ls"

# =========================
# Connexion SSH
# =========================
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

try:
    client.connect(
        hostname=IP,
        port=PORT,
        username=USERNAME,
        password=PASSWORD,
        timeout=15
    )

    print(f"[+] Connected to {IP}:{PORT}")

    stdin, stdout, stderr = client.exec_command(COMMAND)

    print("\n--- STDOUT ---")
    print(stdout.read().decode())

    print("--- STDERR ---")
    print(stderr.read().decode())

except Exception as e:
    print(f"[-] ERROR: {type(e).__name__}: {e}")

finally:
    client.close()

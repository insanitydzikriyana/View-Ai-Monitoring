"""SSH helper untuk tim AI — password diambil dari env SSH_PASSWORD, bukan hardcode."""
import os
import paramiko


def execute_muse_ssh(command: str):
    host = os.getenv("SSH_HOST", "127.0.0.1")
    port = 22
    username = os.getenv("SSH_USER", "insan")
    password = os.getenv("SSH_PASSWORD", "")

    if not password:
        return "SSH_PASSWORD belum di-set di environment."

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    try:
        ssh.connect(host, port=port, username=username, password=password, timeout=10)
        stdin, stdout, stderr = ssh.exec_command(command, timeout=30)
        output = stdout.read().decode('utf-8', errors='replace')
        error = stderr.read().decode('utf-8', errors='replace')
        ssh.close()

        if error.strip():
            return f"Error SSH: {error.strip()[:500]}"
        return output.strip() if output.strip() else "Perintah berhasil dieksekusi tanpa output."
    except Exception as e:
        return f"Gagal terhubung ke SSH server: {str(e)[:200]}"

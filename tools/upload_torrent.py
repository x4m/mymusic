"""Submit .torrent files to a remote qBittorrent Web API through SSH."""

import argparse
import inspect
from pathlib import Path
import shlex
import subprocess
import sys


def submit():
    """Run on the SSH host. Only the torrent metadata travels over stdin."""
    import http.client
    from pathlib import Path
    import secrets
    import sys
    import urllib.parse

    host, port, login_path = sys.argv[1:]
    form = "application/x-www-form-urlencoded"

    def post(path, body, content_type, session=None):
        headers = {"Host": host, "Referer": f"http://{host}/", "Content-Type": content_type}
        if session:
            headers["Cookie"] = session
        conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=30)
        try:
            conn.request("POST", "/api/v2/" + path, body, headers)
            response = conn.getresponse()
            result = response.read().strip()
            if not 200 <= response.status < 300 or result == b"Fails.":
                raise SystemExit(f"qBittorrent rejected {path} (HTTP {response.status})")
            return response.getheader("Set-Cookie")
        finally:
            conn.close()

    username, password = Path(login_path).read_text(encoding="utf-8").splitlines()
    credentials = urllib.parse.urlencode(dict(username=username, password=password))
    cookie = post("auth/login", credentials, form)
    if not cookie:
        raise SystemExit("qBittorrent did not confirm the login")
    session = cookie.split(";", 1)[0]
    try:
        boundary = secrets.token_hex(24)
        data = (f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="torrents"; filename="upload.torrent"\r\n'
                "Content-Type: application/x-bittorrent\r\n\r\n").encode()
        data += sys.stdin.buffer.read() + f"\r\n--{boundary}--\r\n".encode()
        post("torrents/add", data, "multipart/form-data; boundary=" + boundary, session)
        print("qBittorrent accepted the upload request.")
    finally:
        post("auth/logout", b"", form, session)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True, help="SSH alias or user@host")
    parser.add_argument("--ssh-port", type=int, help="default from SSH config")
    parser.add_argument("--web-host", required=True, help="hostname served by the Web UI")
    parser.add_argument("--web-port", required=True, type=int, help="loopback HTTP port on the SSH host")
    parser.add_argument("--login-file", required=True, help="remote two-line username and password file")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    if not args.files and sys.stdin.isatty():
        args.files = [Path(name) for name in shlex.split(input("Drop .torrent files here and press Enter: "))]
    if not args.files:
        parser.error("select at least one .torrent file")
    for path in args.files:
        if not path.is_file() or path.suffix.lower() != ".torrent" or not 0 < path.stat().st_size <= 32 * 1024**2:
            parser.error("expected a nonempty .torrent file up to 32 MiB")

    ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes"]
    if args.ssh_port is not None:
        ssh.extend(["-p", str(args.ssh_port)])
    program = inspect.getsource(submit) + "\nsubmit()\n"
    remote = shlex.join(["python3", "-I", "-c", program, args.web_host, str(args.web_port), args.login_file])
    for path in args.files:
        with path.open("rb") as stream:
            result = subprocess.run([*ssh, "--", args.ssh_host, remote], stdin=stream)
        if result.returncode:
            raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()

"""Start the existing demo before opening its browser page."""
import argparse
import os
import threading
import webbrowser
from pathlib import Path
from http.server import ThreadingHTTPServer

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    import server
    port = 8766
    try:
        httpd = ThreadingHTTPServer(('127.0.0.1', port), server.H)
    except OSError as exc:
        print(f'Cannot bind to port {port}: {exc}', flush=True)
        print('If the previous DOME server is still running, use its browser window or stop it first.', flush=True)
        raise SystemExit(1)
    url = f'http://127.0.0.1:{port}/'
    print(f'DOME server ready: {url}', flush=True)
    print('Keep this window open while playing. Press Ctrl+C to stop.', flush=True)
    if not args.no_browser:
        def open_page():
            try:
                if not webbrowser.open(url):
                    print(f'Open this URL manually: {url}', flush=True)
            except Exception as exc:
                print(f'Browser could not open: {exc}. Open {url} manually.', flush=True)
        threading.Thread(target=open_page, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('Server stopped.', flush=True)
    finally:
        httpd.server_close()

if __name__ == '__main__':
    main()

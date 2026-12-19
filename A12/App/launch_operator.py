"""Open the training operator screen, in rules-only default mode."""
import webbrowser
from http.server import ThreadingHTTPServer
from server import UI, address

if __name__ == "__main__":
    with ThreadingHTTPServer((address,0),UI) as app:
        url="http://%s:%s/triage-ai" % app.server_address
        print(url,flush=True)
        webbrowser.open(url)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
